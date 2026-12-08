"""Muse 模块转发适配器。旧模块只返回状态码和文本，不提供最终网络观测。

准备值、设备快照和 native 最终发送值分别记录；转发方式本身不能证明
协商出的 HTTP/TLS 版本、实际 UA 或与官方 App 完整流程等价。
"""
import json as _json
import secrets
import socket as _socket
import string
from types import SimpleNamespace

import requests

# Python 准备值；旧模块未提供最终发送头，不能据此推断线上 UA。
USER_AGENT = "SnowAutoRegister-Muse/2.0 (Python protocol client)"

# 历史兼容常量；不作为本轮 App/网络身份的证据，不用于生产传输。
APP_USER_AGENT = (
    "Dalvik/2.1.0 (Linux; U; Android 12; NTH-AN00 Build/6c68859.1) "
    "[FBAN/AuraForAndroid;FBAV/18.0.0.8.161;FBPN/com.facebook.aura;"
    "FBLC/zh_CN_%23Hans;FBBV/1125345678;FBCR/;FBMF/HONOR;FBBD/HONOR;"
    "FBDV/NTH-AN00;FBSV/12;FBCA/x86:armeabi-v7a;"
    "FBDM/{density=3.0,width=1080,height=1920};]"
)

TIGON_DEFAULT_PORT = 18081

# 只允许 tigon：设备内 App 发请求，设备身份由模块从 App 真实读取。
# native（本机直连 + 自行伪造设备头）已移除 —— 伪造的身份与设备真实值不一致，
# 反而是可识别的异常信号。
TRANSPORTS = {"tigon"}


def validate_transport(name, proxy_url=None):
    """校验传输名。

    只支持 tigon：由设备内 App 发请求，出口与设备身份都由真实环境决定。
    proxy_url 仅为兼容既有调用签名而保留。
    """
    if not isinstance(name, str) or name not in TRANSPORTS:
        raise ValueError(
            f"不支持的Muse传输方式 {name!r}：只允许 tigon（设备内 App 转发）"
        )
    return name


class _TigonResponse:
    """把 in-app 转发结果包装成 response 形状。"""

    def __init__(self, status, headers, body, request):
        self.status_code = status
        self.headers = headers
        self.content = body
        self.text = body.decode("utf-8", "ignore")
        self.request = request
        self.raw = SimpleNamespace(version=None)
        self.observation_source = "legacy_module_envelope"
        self.body_encoding = "module_returned_text_utf8"

    def json(self):
        return _json.loads(self.text)

    def connection_evidence(self):
        # 连接发生在设备内，Python 侧看不到 socket，不能伪造证据。
        return {"available": False, "transport": "tigon_in_app"}

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False

    def close(self):
        pass


class TigonTransport:
    """将客户端准备值交给模块 /forward；最终头和协议需独立观测。"""

    name = "tigon"

    def __init__(self, proxies, session=None, port=None, host="127.0.0.1"):
        self.proxies = dict(proxies or {})
        self.host = host
        self.port = int(port or TIGON_DEFAULT_PORT)
        self.last_request_headers = None
        self.last_user_agent_evidence = None
        self._device_id = None
        self._app_user_agent = None
        self._device_snapshot = None
        self.session = SimpleNamespace(headers={}, close=lambda: None)

    def _call(self, path, payload, timeout):
        body = _json.dumps(payload).encode("utf-8")
        head = (f"POST {path} HTTP/1.1\r\nHost: {self.host}\r\nConnection: close\r\n"
                f"Content-Type: application/json\r\nContent-Length: {len(body)}\r\n\r\n")
        try:
            sock = _socket.create_connection((self.host, self.port), timeout=timeout)
        except OSError as exc:
            raise requests.ConnectionError("Muse attestation 模块不可达") from exc
        try:
            sock.sendall(head.encode("utf-8") + body)
            data = b""
            while True:
                chunk = sock.recv(8192)
                if not chunk:
                    break
                data += chunk
        finally:
            sock.close()
        _, _, raw = data.partition(b"\r\n\r\n")
        try:
            return _json.loads(raw.decode("utf-8", "ignore"))
        except ValueError:
            raise requests.ConnectionError("Muse attestation 模块响应非法") from None

    def device_identity(self):
        """取 App 自己使用的 device_id 与 User-Agent（只取一次）。"""
        if self._device_id is None:
            info = self._call("/device", {}, 15)
            device_id = info.get("device_id")
            if not isinstance(device_id, str) or not device_id.strip():
                raise requests.ConnectionError("Muse 模块未返回设备标识")
            self._device_id = device_id.strip().upper()
            self._app_user_agent = info.get("user_agent")
            self._device_snapshot = info
        return self._device_id

    @property
    def app_user_agent(self):
        return self._app_user_agent

    def device_headers(self):
        """Ask the module for the App's own device header set.

        Used so a forwarded request carries the same identity material the App
        itself sends (including the machine id that feeds id_for_aymh).
        """
        if self._device_snapshot is None:
            self.device_identity()
        info = self._device_snapshot
        headers = info.get("headers") if isinstance(info, dict) else None
        return dict(headers) if isinstance(headers, dict) else {}

    def _send(self, method, url, **kwargs):
        from .runtime_binding import check_active_binding
        check_active_binding()
        headers = dict(kwargs.get("headers") or {})
        payload = kwargs.get("json")
        # 状态查询类调用用 params 传参；丢弃它会直接导致访问核验失败。
        params = kwargs.get("params")
        if params:
            from urllib.parse import urlencode
            sep = "&" if "?" in url else "?"
            url = url + sep + urlencode(params)
        timeout = kwargs.get("timeout") or (10, 30)
        read_timeout = float(timeout) if isinstance(timeout, (int, float)) else float(timeout[1])
        self.last_request_headers = dict(headers)
        self.last_user_agent_evidence = {
            "source": "client_prepared", "adapter": self.name,
            "available": False, "reason": "legacy_module_no_native_observation",
            "prepared_user_agent": next((v for k, v in headers.items() if k.lower() == "user-agent"), None),
            "device_snapshot_user_agent": self._app_user_agent,
            "actual_user_agent": None, "matches_configured": None,
        }
        body_text_prepared = _json.dumps(payload) if payload is not None else ""
        reply = self._call("/forward", {
            "url": url,
            "method": method.upper(),
            "headers": headers,
            "body": body_text_prepared,
        }, read_timeout)
        result = reply.get("result") if isinstance(reply, dict) else None
        if not isinstance(result, str) or "|" not in result:
            raise requests.ConnectionError("Muse Tigon 转发响应非法")
        status_text, _, body_text = result.partition("|")
        try:
            status = int(status_text)
        except ValueError:
            raise requests.ConnectionError("Muse Tigon 转发失败") from None
        if status < 100 or status > 599:
            raise requests.ConnectionError("Muse Tigon 转发未取得响应")
        return _TigonResponse(
            status,
            {},
            body_text.encode("utf-8"),
            SimpleNamespace(method=method.upper(), url=url, headers=dict(headers),
                            body=body_text_prepared.encode("utf-8"),
                            observation_source="client_prepared"),
        )

    def post(self, url, **kwargs):
        return self._send("POST", url, **kwargs)

    def get(self, url, **kwargs):
        return self._send("GET", url, **kwargs)

    def close(self):
        pass


class _InjectedSessionTransport:
    """单测专用：把 requests 形状的假会话接成传输接口。

    只有 `create_transport(..., session=...)` 传入对象时才会构造，生产调用永远
    不传 session。它的唯一目的是让既有单测不必访问设备。
    """

    name = "test_injected"

    def __init__(self, session):
        self.session = session
        self.last_request_headers = None
        self.last_user_agent_evidence = None

    def post(self, url, **kwargs):
        return self.session.post(url, **kwargs)

    def get(self, url, **kwargs):
        return self.session.get(url, **kwargs)

    def close(self):
        close = getattr(self.session, "close", None)
        if callable(close):
            close()


def create_transport(name, proxies, session=None, endpoint=None, identity=None):
    """返回传输实例。

    只支持 tigon。identity 参数保留以兼容既有调用签名，但不再使用 ——
    设备身份由模块从 App 真实读取，不是本地构造。
    endpoint：设备模块的HTTP根端点；多开设备时每台不同端口。
    session：单测注入点，传了就把假会话接成传输，绝不访问设备/网络。
    """
    if session is not None:
        return _InjectedSessionTransport(session)
    validate_transport(name)
    host, port = _parse_endpoint(endpoint)
    return TigonTransport(proxies, port=port, host=host)


def _parse_endpoint(endpoint):
    """使用统一端点解析；缺省取当前冻结上下文，非法配置直接报错。"""
    from .module_endpoint import parse_module_endpoint, module_base_url
    return parse_module_endpoint(module_base_url() if endpoint is None else endpoint)
