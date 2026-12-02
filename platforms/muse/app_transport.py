"""Muse标准HTTP传输；真实客户端标识、显式代理与零自动重试。"""
from types import SimpleNamespace
import ssl

import requests

USER_AGENT = "SnowAutoRegister-Muse/2.0 (Python protocol client)"
TRANSPORTS = {"requests", "httpx_h2"}


def validate_transport(name, proxy_url=None):
    if not isinstance(name, str) or name not in TRANSPORTS:
        raise ValueError("未知Muse传输方式")
    if name == "httpx_h2":
        if proxy_url is not None:
            from urllib.parse import urlsplit
            if urlsplit(proxy_url).scheme not in {"http", "https"}:
                raise ValueError("Muse HTTP/2模式目前支持HTTP/HTTPS代理；未回落直连")
        try:
            import httpx  # noqa: F401
            import h2  # noqa: F401
        except ImportError:
            raise ValueError("HTTP/2依赖缺失，请安装httpx[http2]；未回落其他传输") from None
    return name


def _header(headers, name):
    return next((v for k, v in (headers or {}).items() if k.lower() == name.lower()), None)


def user_agent_evidence(request, supplied_headers, session_headers, adapter):
    """Values stay in encrypted evidence; callers publish only the safe projection."""
    explicit = _header(supplied_headers, "user-agent")
    default = _header(session_headers, "user-agent")
    available = request is not None and getattr(request, "headers", None) is not None
    actual = _header(request.headers, "user-agent") if available else None
    if explicit is not None:
        source, expected = "explicit", explicit
    elif default is not None:
        if adapter == "requests":
            library_default = requests.utils.default_user_agent()
        else:
            import httpx
            library_default = "python-httpx/" + httpx.__version__
        source = "library_default" if default == library_default else "session_default"
        expected = default
    else:
        source, expected = "absent", None
    return {"source": source, "adapter": adapter, "available": available,
            "actual_user_agent": actual,
            "matches_configured": actual == expected if available else None}


class RequestsTransport:
    name = "requests"

    def __init__(self, proxies, session=None):
        self.last_user_agent_evidence = None
        self.last_request_headers = None
        self.session = session if session is not None else requests.Session()
        self.session.trust_env = False
        self.session.proxies = dict(proxies)
        if isinstance(self.session, requests.Session):
            self.session.mount("https://", requests.adapters.HTTPAdapter(max_retries=0))

    def _send(self, method, url, **kwargs):
        self.last_request_headers = None
        self.last_user_agent_evidence = user_agent_evidence(
            None, kwargs.get("headers"), getattr(self.session, "headers", {}), self.name)
        try:
            response = getattr(self.session, method.lower())(url, **kwargs)
        except requests.RequestException as exc:
            self.last_request_headers = (dict(exc.request.headers) if getattr(exc, "request", None) is not None else None)
            self.last_user_agent_evidence = user_agent_evidence(
                getattr(exc, "request", None), kwargs.get("headers"),
                getattr(self.session, "headers", {}), self.name)
            raise
        self.last_user_agent_evidence = user_agent_evidence(
            getattr(response, "request", None), kwargs.get("headers"),
            getattr(self.session, "headers", {}), self.name)
        self.last_request_headers = dict(getattr(getattr(response, "request", None), "headers", {}) or {})
        return response

    def post(self, url, **kwargs):
        return self._send("POST", url, **kwargs)

    def get(self, url, **kwargs):
        return self._send("GET", url, **kwargs)

    def close(self):
        self.session.close()


class _HttpxResponse:
    def __init__(self, response):
        self._response = response
        self.status_code = response.status_code
        self.headers = response.headers
        request = response.request
        self.request = SimpleNamespace(method=request.method, url=str(request.url),
                                       headers=dict(request.headers), body=request.content)
        self.raw = SimpleNamespace(version={"HTTP/1.0": 10, "HTTP/1.1": 11, "HTTP/2": 20}.get(response.http_version))

    def connection_evidence(self):
        result = {"available": False, "http_version": self._response.http_version}
        stream = self._response.extensions.get("network_stream")
        if stream is None:
            return result
        try:
            sock = stream.get_extra_info("ssl_object")
            peer = stream.get_extra_info("server_addr")
            if peer:
                result["socket_peer"] = list(peer)
            result["available"] = True
            if sock:
                result.update(tls_version=sock.version(), alpn=sock.selected_alpn_protocol(),
                              tls_cipher=sock.cipher()[0] if sock.cipher() else None)
        except Exception:
            result["diagnostic_failed"] = True
        return result

    @property
    def content(self):
        import httpx
        try:
            return self._response.read()
        except httpx.HTTPError as exc:
            raise requests.ConnectionError("Muse响应读取失败") from exc

    def json(self):
        self.content
        return self._response.json()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self._response.close()


class HttpxH2Transport:
    """标准HTTP/2协商，服务端可协商HTTP/1.1；不更换代理或重试。"""
    name = "httpx_h2"

    def __init__(self, proxies, *, ssl_context=None):
        self.last_user_agent_evidence = None
        self.last_request_headers = None
        validate_transport(self.name)
        import httpx
        from urllib.parse import urlsplit
        proxy = proxies.get("https")
        if urlsplit(proxy).scheme not in {"http", "https"}:
            raise ValueError("Muse HTTP/2模式目前支持HTTP/HTTPS代理；未回落直连")
        if ssl_context is not None and (not isinstance(ssl_context, ssl.SSLContext) or
                ssl_context.verify_mode != ssl.CERT_REQUIRED or not ssl_context.check_hostname):
            raise ValueError("传输必须校验证书及主机名")
        self._proxies = dict(proxies)
        transport = httpx.HTTPTransport(proxy=proxy, http2=True, retries=0,
                                        verify=ssl_context or True, trust_env=False)
        self.session = httpx.Client(transport=transport, trust_env=False, follow_redirects=False,
                                    timeout=httpx.Timeout(30, connect=10))

    def _send(self, method, url, **kwargs):
        import httpx
        self.last_user_agent_evidence = None
        self.last_request_headers = None
        if kwargs.pop("proxies", None) != self._proxies:
            raise ValueError("Muse代理快照发生变化，未发送请求")
        if kwargs.pop("allow_redirects", False):
            raise ValueError("Muse禁止自动重定向")
        kwargs.pop("stream", None)
        kwargs.pop("timeout", None)  # 统一使用Client的10秒连接/30秒读写期限。
        try:
            request = self.session.build_request(method, url, **kwargs)
            self.last_user_agent_evidence = user_agent_evidence(
                request, kwargs.get("headers"), self.session.headers, self.name)
            self.last_request_headers = dict(request.headers)
            response = self.session.send(request, stream=True, follow_redirects=False)
            self.last_user_agent_evidence = user_agent_evidence(
                response.request, kwargs.get("headers"), self.session.headers, self.name)
            self.last_request_headers = dict(response.request.headers)
            return _HttpxResponse(response)
        except httpx.HTTPError as exc:
            try:
                failed_request = exc.request
            except RuntimeError:
                failed_request = None
            if failed_request is not None:
                self.last_user_agent_evidence = user_agent_evidence(
                    failed_request, kwargs.get("headers"), self.session.headers, self.name)
                self.last_request_headers = dict(failed_request.headers)
            raise requests.ConnectionError("Muse标准HTTP传输失败") from exc

    def post(self, url, **kwargs):
        return self._send("POST", url, **kwargs)

    def get(self, url, **kwargs):
        return self._send("GET", url, **kwargs)

    def close(self):
        self.session.close()


def create_transport(name, proxies, session=None):
    validate_transport(name)
    if name == "requests":
        return RequestsTransport(proxies, session)
    if session is not None:
        raise ValueError("HTTP/2传输不接受requests会话")
    return HttpxH2Transport(proxies)
