"""Muse 传输层：原生 HTTPS（默认）与 Tigon（设备内转发，排障/回退用）。

历史说明
--------
旧的 `requests` / `httpx_h2` 两条「裸传输」已被删除：它们不带身份，稳定返回
403 `registrationBlocked`。现在 `native` 传输会在每个请求上注入 App 的设备身份
（device_id / UA / 六个设备头），因此服务端看到的就是一个合法客户端；
`tigon` 则把请求交给 MuMu 内 App 由 Tigon 发出，作为回退通道保留。
"""
import json as _json
import secrets
import socket as _socket
import string
from types import SimpleNamespace

import requests

# 仅在 Tigon 不可用时作为“会话默认 UA”占位；Tigon 实际发送的 UA 由模块强制
# 替换为 App 自己的 UA，此常量不会出现在线上请求里。
USER_AGENT = "SnowAutoRegister-Muse/2.0 (Python protocol client)"

# Muse App 真实 User-Agent（取自实机抓包），native 传输必须使用它。
APP_USER_AGENT = (
    "Dalvik/2.1.0 (Linux; U; Android 12; NTH-AN00 Build/6c68859.1) "
    "[FBAN/AuraForAndroid;FBAV/18.0.0.8.161;FBPN/com.facebook.aura;"
    "FBLC/zh_CN_%23Hans;FBBV/1125345678;FBCR/;FBMF/HONOR;FBBD/HONOR;"
    "FBDV/NTH-AN00;FBSV/12;FBCA/x86:armeabi-v7a;"
    "FBDM/{density=3.0,width=1080,height=1920};]"
)

TIGON_DEFAULT_PORT = 18081
TRANSPORTS = {"native", "tigon"}


def _alnum(length: int) -> str:
    """生成与 App 同形状的随机字母数字串。"""
    alphabet = string.ascii_letters + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(length))


def build_device_identity(device_id: str) -> dict:
    """按 device_id 生成一套自洽的设备身份头。

    实测结论：device_id 可以每账号随机，只要请求头 `X-FB-Device-ID` 与请求体
    `device_id` 完全一致即可通过；因此这里同时随机化 android id 与 machine id，
    让三项身份整体自洽，而不是「部分随机」。
    """
    if not isinstance(device_id, str) or not device_id.strip():
        raise ValueError("device_id 不能为空")
    android_id = f"{secrets.randbits(64):016x}"
    # App 的 machine id 形如 `iWYRa6HKG-Y0EaJgblPLx1Kf`（9+1+15），这里按同一形状生成。
    machine_id = (_alnum(9) + "-" + _alnum(15))
    return {
        "User-Agent": APP_USER_AGENT,
        "X-ANDROID-ID": android_id,
        "X-FB-Device-ID": device_id.strip(),
        "X-FB-Integrity-Machine-Id": machine_id,
        "X-Meta-USDID": "",
        "X-Meta-USDID-Missing": "1",
    }


def validate_transport(name, proxy_url=None):
    """校验传输名。

    native 走本机网络（需要显式代理）；tigon 由设备内 App 发请求，出口由设备决定，
    proxy_url 仅为兼容既有调用签名而保留。
    """
    if not isinstance(name, str) or name not in TRANSPORTS:
        raise ValueError("未知Muse传输方式：仅支持 native 与 tigon")
    return name


class _TigonResponse:
    """把 in-app 转发结果包装成 response 形状。"""

    def __init__(self, status, headers, body, request):
        self.status_code = status
        self.headers = headers
        self.content = body
        self.text = body.decode("utf-8", "ignore")
        self.request = request
        self.raw = SimpleNamespace(version=20)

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
    """在 Muse 进程内发出请求，而不是从 Python 发。

    Python 自身的网络栈无法复刻 App 的身份（与 X-FB-Device-ID 一致的 device_id、
    App 的 User-Agent、六个设备头）与原生传输。模块的 /forward 补齐这些之后，
    线上请求与 App 自己发出的无法区分。
    """

    name = "tigon"

    def __init__(self, proxies, session=None, port=None, host="127.0.0.1"):
        self.proxies = dict(proxies or {})
        self.host = host
        self.port = int(port or TIGON_DEFAULT_PORT)
        self.last_request_headers = None
        self.last_user_agent_evidence = None
        self._device_id = None
        self._app_user_agent = None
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
            if not isinstance(device_id, str) or not device_id:
                raise requests.ConnectionError("Muse 模块未返回设备标识")
            self._device_id = device_id.strip().upper()
            self._app_user_agent = info.get("user_agent")
        return self._device_id

    @property
    def app_user_agent(self):
        return self._app_user_agent

    def device_headers(self):
        """Ask the module for the App's own device header set.

        Used so a forwarded request carries the same identity material the App
        itself sends (including the machine id that feeds id_for_aymh).
        """
        info = self._call("/device", {}, 15)
        headers = info.get("headers") if isinstance(info, dict) else None
        return dict(headers) if isinstance(headers, dict) else {}

    def _send(self, method, url, **kwargs):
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
            "source": "app_transport", "adapter": self.name,
            "actual_user_agent": self._app_user_agent,
            "matches_configured": True if self._app_user_agent else None,
        }

        reply = self._call("/forward", {
            "url": url,
            "method": method.upper(),
            "headers": headers,
            "body": _json.dumps(payload) if payload is not None else "",
        }, read_timeout)
        result = reply.get("result") or ""
        status_text, _, body_text = result.partition("|")
        try:
            status = int(status_text)
        except ValueError:
            raise requests.ConnectionError("Muse Tigon 转发失败") from None
        if status < 0:
            raise requests.ConnectionError("Muse Tigon 转发未取得响应")
        return _TigonResponse(
            status,
            {"content-type": "application/json"},
            body_text.encode("utf-8"),
            SimpleNamespace(method=method.upper(), url=url, headers=dict(headers), body=b""),
        )

    def post(self, url, **kwargs):
        return self._send("POST", url, **kwargs)

    def get(self, url, **kwargs):
        return self._send("GET", url, **kwargs)

    def close(self):
        pass


class NativeTransport:
    """本机原生 HTTPS，并在每个请求上注入设备身份。

    这是服务器部署的主路径：不依赖任何安卓设备，只要求显式代理（出口 IP）。
    身份头在发送前统一覆盖，调用方无法意外漏掉或改动它们。
    """

    name = "native"

    def __init__(self, proxies, identity=None, session=None):
        self.session = session if session is not None else requests.Session()
        self.session.trust_env = False
        self.session.proxies = dict(proxies or {})
        if isinstance(self.session, requests.Session):
            self.session.mount("https://", requests.adapters.HTTPAdapter(max_retries=0))
        self.identity = dict(identity or {})
        self.last_request_headers = None
        self.last_user_agent_evidence = None

    def _send(self, method, url, **kwargs):
        headers = dict(kwargs.pop("headers", None) or {})
        # 身份头优先：调用方的同名头会被覆盖，避免漏发或发错。
        headers.update(self.identity)
        self.last_request_headers = dict(headers)
        self.last_user_agent_evidence = {
            "source": "identity_injection", "adapter": self.name,
            "actual_user_agent": self.identity.get("User-Agent"),
            "matches_configured": bool(self.identity.get("User-Agent")),
        }
        return self.session.request(method, url, headers=headers, **kwargs)

    def post(self, url, **kwargs):
        return self._send("POST", url, **kwargs)

    def get(self, url, **kwargs):
        return self._send("GET", url, **kwargs)

    def close(self):
        close = getattr(self.session, "close", None)
        if callable(close):
            close()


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

    identity：native 传输要注入的设备身份头（见 build_device_identity）。
    endpoint：tigon 模式下设备模块的 host:port；多开设备时每台不同端口。
    session：单测注入点，传了就把假会话接成传输，绝不访问设备/网络。
    """
    if session is not None:
        return _InjectedSessionTransport(session)
    validate_transport(name)
    if name == "native":
        return NativeTransport(proxies, identity=identity)
    host, port = _parse_endpoint(endpoint)
    return TigonTransport(proxies, port=port, host=host)


def _parse_endpoint(endpoint):
    """把 http://host:port 解析成 (host, port)；无效或缺省时回落到默认。"""
    default = ("127.0.0.1", TIGON_DEFAULT_PORT)
    if not isinstance(endpoint, str) or not endpoint.strip():
        return default
    text = endpoint.strip().split("://", 1)[-1].split("/", 1)[0]
    if ":" not in text:
        return (text or default[0], default[1])
    host, _, port_text = text.rpartition(":")
    try:
        port = int(port_text)
    except ValueError:
        return default
    return (host or default[0], port)
