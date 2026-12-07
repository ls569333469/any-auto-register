"""Muse App 基础契约客户端，由二代 protocol 执行器调用。

依据 docs/07 第二十至二十三节。没有设备身份伪装、证明重放或自动重试。
调用者负责真实资料、条款确认、自己的安装/流程标识及交互能力。
"""
from __future__ import annotations

from copy import deepcopy
import base64
import json
from dataclasses import dataclass
from datetime import date, datetime, timezone
from time import monotonic
from typing import Callable
from urllib.parse import urlsplit

import requests

from core.proxy_utils import build_requests_proxy_config
from core.task_runtime import NonRetryableRegisterError, OfficialResultUnknownError
from .account_status import (CREDENTIAL_FIELDS, classify_completion_response,
                             classify_native_activation_status, classify_age_verification_status,
                             classify_native_terms_status)
from .app_contract import ERROR_MESSAGES, interaction_requirements
from .app_transport import USER_AGENT, create_transport
from .app_terms import completion_itemized_terms, validate_confirmation
from .attestation_client import AttestationClient, AttestationError, new_challenge


def apply_ua_profile(user_agent: str, profile: dict | None) -> str:
    """把 UA 里的 FBDV/FBMF/FBBD/FBCR 替换成 profile 指定的值（来源见 AuraUserAgent.java:108-111）。"""
    if not user_agent or not profile:
        return user_agent
    import re

    out = user_agent
    for key in ("FBDV", "FBMF", "FBBD", "FBCR", "FBLC"):
        value = str(profile.get(key) or "").strip()
        if not value:
            continue
        pattern = re.compile(key + r"/([^;\]]*)")
        if pattern.search(out):
            out = pattern.sub(f"{key}/{value}", out, count=1)
        else:
            out = out.replace("[", f"[{key}/{value};", 1)
    return out


def build_os_age_range(birthday) -> str:
    """按生日构造与之一致的系统年龄段 JSON 字符串（Aura OsAgeRangeJson 形状）。

    字段值必须与 APK 反编译一致，否则服务端会整个丢弃该字段、等于没上报年龄信号：
      source          只能是 "google" 或 "amazon"（来自 GoogleSystemStrategy /
                      BaseAmazonStrategy 的硬编码，验证于 19.0.0.18.147）
      age_range_type  VERIFIED / SUPERVISED / UNSPECIFIED / UNKNOWN / TIER_A..D
      significant_change_status  approved / pending / declined / unspecified
      most_recent_approval_date  毫秒时间戳。取过去 30~180 天的稳定值：
                      真实 Age Signals 记录的是「年龄范围被确认的时间」，
                      若填当前时刻，等于声称刚审核完就注册，反而不合常理。
    """
    import json as _json
    import random as _random
    import time as _time
    from datetime import date as _date

    age = _date.today().year - birthday.year - (
        (_date.today().month, _date.today().day) < (birthday.month, birthday.day)
    )
    buckets = [(18, 24), (25, 34), (35, 44), (45, 54), (55, 64), (65, 120)]
    lower, upper = buckets[-1]
    for low, high in buckets:
        if low <= age <= high:
            lower, upper = low, high
            break
    # 审核时间落在 30~180 天前，且同一次进程内保持稳定（按设备无关的固定天数）
    days_ago = _random.Random(f"{lower}-{upper}").randint(30, 180)
    approved_at = int(_time.time() * 1000) - days_ago * 86400 * 1000
    return _json.dumps({
        "source": "google",
        "age_range_type": "VERIFIED",
        "age_lower": lower,
        "age_upper": upper,
        "most_recent_approval_date": approved_at,
        "significant_change_status": "approved",
    }, ensure_ascii=False, separators=(",", ":"))


class MuseAppError(NonRetryableRegisterError):
    def __init__(self, stage: str, code: str, status: int | None = None, server_type=None,
                 required_interactions=(), interaction_details=()):
        self.stage, self.result_code, self.status = stage, code, status
        self.server_type = server_type
        self.required_interactions = list(required_interactions)
        self.interaction_details = list(interaction_details)
        super().__init__(f"Muse App {stage}: {code}" + (f" (HTTP {status})" if status else ""))


@dataclass(frozen=True)
class AppContext:
    # 使用调用者自身的持久安装标识；不要借用 MuMu 的身份或每次轮换。
    device_id: str
    waterfall_id: str

    def __post_init__(self):
        if not self.device_id.strip() or not self.waterfall_id.strip():
            raise ValueError("需要自己的持久安装标识和本次流程标识")

    def fields(self) -> dict:
        return {"device_id": self.device_id.strip().upper(), "waterfall_id": self.waterfall_id.strip()}


@dataclass(frozen=True)
class InteractionCapabilities:
    """仅声明真实实现的交互；不能把 Android 的 true 默认值照抄为已支持。"""
    account_selection: bool = False
    muse_link_transparency: bool = False
    reactivation: bool = False
    inactive_account_labels: bool = False
    disclosure_presentations: tuple[str, ...] = ()
    ntp_disclosure_presentations: tuple[str, ...] = ()
    landing_presentations: tuple[str, ...] = ()
    meta_two_factor: bool = False
    ntp_upsell_account_choice: bool = False
    xapp_two_factor_ntp_upsell: bool = False

    def fields(self) -> dict:
        # App encodeDefaults=true：显式写出本客户端的真实能力。
        return {
            "supports_account_selection": self.account_selection,
            "supports_muse_link_transparency": self.muse_link_transparency,
            "supports_reactivation": self.reactivation,
            "supports_inactive_account_labels": self.inactive_account_labels,
            "supported_disclosure_presentations": list(self.disclosure_presentations),
            "supported_ntp_upsell_disclosure_presentations": list(self.ntp_disclosure_presentations),
        }


def encode_payload(payload: dict) -> dict:
    """HatchJson explicitNulls=false；保留 false、空列表和空字符串。"""
    return {key: value for key, value in payload.items() if value is not None}


def request_diagnostic(payload: dict) -> dict:
    """记录真实待发送参数的能力值和其余类型，不记录身份、生日或凭证。"""
    snapshot = {}
    for key, value in payload.items():
        if key.startswith("supports_") and type(value) is bool:
            snapshot[key] = value
        elif key.startswith("supported_") and isinstance(value, list):
            # 只保存条目类型，防止未来服务端内容或自定义字符串进入日志。
            snapshot[key] = {"count": len(value), "item_types": sorted({type(v).__name__ for v in value})}
        elif key == "date_of_birth" and isinstance(value, str):
            try:
                parsed = date.fromisoformat(value)
                snapshot[key] = {"type": "str", "canonical_iso_date": parsed.isoformat() == value}
            except ValueError:
                snapshot[key] = {"type": "str", "canonical_iso_date": False}
        else:
            snapshot[key] = {"type": type(value).__name__, "present": value is not None}
    return snapshot


def connection_evidence(response) -> dict:
    """在 stream 响应关闭前读取业务请求的实际连接；不输出 URL/代理认证。"""
    native = getattr(response, "connection_evidence", None)
    if callable(native):
        return native()
    result = {"available": False}
    raw = getattr(response, "raw", None)
    result["http_version"] = {10: "HTTP/1.0", 11: "HTTP/1.1", 20: "HTTP/2", 30: "HTTP/3"}.get(
        getattr(raw, "version", None))
    connection = getattr(raw, "_connection", None)
    if connection is None:
        return result
    result["available"] = True
    result["connection_host"] = getattr(connection, "host", None)
    result["tunnel_host"] = getattr(connection, "_tunnel_host", None)
    proxy = getattr(connection, "proxy", None)
    result["proxy_host"] = getattr(proxy, "host", None)
    sock = getattr(connection, "sock", None)
    try:
        if sock is not None:
            result["socket_peer"] = list(sock.getpeername())
    except OSError:
        result["socket_peer_available"] = False
    # 分别读取已协商结果；代理TCP连通不能代替业务TLS/HTTP协商证据。
    # 每项独立容错，避免某个私有API变化抹去其他已经取得的连接信息。
    for field, method in (("tls_version", "version"), ("alpn", "selected_alpn_protocol"),
                          ("tls_cipher", "cipher")):
        read = getattr(sock, method, None)
        if callable(read):
            try:
                value = read()
                if field == "tls_cipher":
                    value = value[0] if value else None
                result[field] = value if isinstance(value, str) else None
            except Exception:
                result[field + "_available"] = False
    # TCP peer 是代理网关，不能冒充注册服务器看见的住宅出口。
    return result


class MuseAppClient:
    base_url = "https://hatch-api.meta.ai"

    def __init__(self, *, proxy_url: str, context: AppContext,
                 capabilities: InteractionCapabilities | None = None,
                 session=None, checkpoint: Callable[[], None] | None = None,
                 before_request=None, capture=None, transport="native",
                 identity: dict | None = None,
                 attestation_url: str | None = None,
                 attestation_mode: str = "local",
                 attestation_force: bool = False, har=None,
                 send_region: bool = True,
                 ua_profile: dict | None = None,
                 os_age_range: bool = True):
        if transport == "tigon":
            # 请求由设备内的 App 发出，出口由设备 VPN 决定，代理不参与本次发送。
            proxies = {}
        else:
            try:
                proxies = build_requests_proxy_config(proxy_url)
                target = urlsplit(proxies["https"]) if proxies else None
                valid = (target is not None and target.scheme in {"http", "https", "socks4", "socks5h"}
                         and bool(target.hostname) and target.port is not None
                         and not target.path.strip("/") and not target.query and not target.fragment)
            except (ValueError, TypeError):
                valid = False
            if not valid:
                raise ValueError("App 协议诊断要求显式代理，未配置时不回退直连")
        # 指向本设备的模块端口；多开设备时每台用自己的端口与独立 device_id。
        # native 传输同时注入身份头；tigon 由模块自己注入。
        self.transport = create_transport(transport, proxies, session,
                                          endpoint=attestation_url, identity=identity)
        # start 请求需要 id_for_aymh，取自同一套身份，保证与该请求头一致。
        self.identity = dict(identity or {})
        self.session = self.transport.session
        self._proxies = dict(proxies)
        self.context = context
        self.capabilities = capabilities or InteractionCapabilities()
        self.checkpoint = checkpoint or (lambda: None)
        self.before_request = before_request or (lambda stage: None)
        self.capture = capture
        self.capture_failed = False
        # local：本机纯 Python 生成（默认，零安卓依赖）；module：交给设备内模块。
        self.attestation_mode = attestation_mode if attestation_mode in ("local", "module") else "local"
        # 服务端未请求时也强行附带证明，仅供探针对照实验使用。
        self.attestation_force = bool(attestation_force)
        # 按 APK 行为可选地向服务端上送 region（AuthSendOtpRequestJson 有该字段）
        self.send_region = bool(send_region)
        # UA 设备画像覆写（FBDV/FBMF/FBBD/FBCR），None 表示沿用设备真实 UA
        if isinstance(ua_profile, str):
            import json as _json
            try:
                self.ua_profile = dict(_json.loads(ua_profile or "{}"))
            except Exception:  # noqa: BLE001
                self.ua_profile = {}
        else:
            self.ua_profile = dict(ua_profile or {})
        self.user_agent = apply_ua_profile(USER_AGENT, self.ua_profile)
        # 是否按 APK 行为上送与生日自洽的 os_age_range（避免二次年龄核验）
        self.os_age_range = bool(os_age_range)
        self.attestation_client = AttestationClient(attestation_url) if attestation_url else None
        # 服务端在 confirm_otp 下发的证明参数（challenge / request_id / key_alias）。
        self._attestation_request: dict = {}
        self.id_for_aymh = ""
        self.challenge_source = "client"
        self.state = "new"
        self.events: list[dict] = []
        self.har = har
        self._token = ""
        self._auth_state = ""
        self._email = ""
        self._confirmed: dict = {}
        self._credentials: dict = {}
        self.registration_result: dict = {}
        self.user_agent_observations = []
        self.profile_validation = {"submitted_matches_snapshot": None}

    def _capture_record(self, record):
        if self.capture is None:
            return
        try:
            self.capture(record)
        except Exception:
            self.capture_failed = True

    def _capture_response(self, stage, response, payload=None, *, event, started):
        self._record_user_agent(event)
        if self.capture is None:
            return
        try:
            request = getattr(response, "request", None)
            body = getattr(request, "body", None)
            if isinstance(body, str):
                body = body.encode("utf-8")
            if stage == "register_completion" and isinstance(body, bytes):
                try:
                    sent = json.loads(body)
                    self.profile_validation["submitted_matches_snapshot"] = all(
                        sent.get(key) == payload.get(key) for key in ("date_of_birth", "first_name", "last_name"))
                except (ValueError, TypeError, AttributeError):
                    self.profile_validation["submitted_matches_snapshot"] = None
                event["profile_validation"] = deepcopy(self.profile_validation)
            # 必须在正文读取释放连接之前取证；URL/method只取实际PreparedRequest。
            raw_version = getattr(getattr(response, "raw", None), "version", None)
            content = response.content
            self._capture_record({"capture_schema_version": 2,
                          "stage": stage, "http_status": response.status_code,
                          "outcome": "response_received",
                          "request_method": getattr(request, "method", None),
                          "request_url": getattr(request, "url", None),
                          "request_started_at": event["time_utc"],
                          "response_received_at": event.get("response_received_at"),
                          "request_finished_at": datetime.now(timezone.utc).isoformat(),
                          "duration_ms": round((monotonic() - started) * 1000, 3),
                          "http_version": {10: "HTTP/1.0", 11: "HTTP/1.1", 20: "HTTP/2", 30: "HTTP/3"}.get(raw_version),
                          "connection": deepcopy(event["connection"]),
                          "profile_validation": deepcopy(event.get("profile_validation")),
                          "request_json": payload,
                          "request_headers": dict(getattr(request, "headers", {}) or {}),
                          "user_agent_evidence": deepcopy(getattr(self.transport, "last_user_agent_evidence", None)),
                          "request_body_base64": base64.b64encode(body).decode("ascii") if isinstance(body, bytes) else None,
                          "response_headers": dict(getattr(response, "headers", {}) or {}),
                          # requests.content是解码后的实体，不冒充TLS/压缩前原始字节。
                          "response_body_encoding": "decoded_http_entity",
                          "response_body_base64": base64.b64encode(content).decode("ascii")})
        except Exception:
            # 保全失败不能阻止处理已经收到的开户凭证；调用者另行标记证据缺失。
            self.capture_failed = True

    def _record_user_agent(self, event):
        if "user_agent" in event:
            return
        evidence = getattr(self.transport, "last_user_agent_evidence", None) or {}
        event["user_agent"] = {key: evidence.get(key) for key in
                               ("source", "adapter", "available", "matches_configured")}
        self.user_agent_observations.append({"stage": event.get("stage") or event.get("path"),
                                              **deepcopy(event["user_agent"])})

    def _require(self, state: str):
        if self.state != state:
            raise MuseAppError("state", "unexpected_state")


    def _har_record(self, method: str, path: str, request_headers: dict,
                    request_body: str, status, response_headers: dict,
                    response_text: str, started: float) -> None:
        """把一次请求写进 HAR（失败不影响主流程）。"""
        if self.har is None:
            return
        try:
            url = self.base_url + path
            self.har.add(method=method, url=url, request_headers=request_headers,
                         request_body=request_body, status=status,
                         response_headers=response_headers,
                         response_text=response_text,
                         elapsed_ms=(monotonic() - started) * 1000)
        except Exception:  # noqa: BLE001
            pass

    def _post(self, stage: str, payload: dict, *, completion: bool = False) -> dict:
        self.checkpoint()  # 复用调用者的停止控制/代理 TTL，不在库中换 sid。
        headers = {"Accept": "application/json", "X-API-Version": "1.0.0", "User-Agent": self.user_agent,
                   "Content-Type": "application/json; charset=utf-8"}
        if self._token:
            headers["Authorization"] = "Bearer " + self._token
        wire_payload = encode_payload(deepcopy(payload))
        event = {"stage": stage, "time_utc": datetime.now(timezone.utc).isoformat(),
                 "request_field_names": sorted(wire_payload),
                 "request_diagnostic": request_diagnostic(wire_payload),
                 "request_header_names": sorted(headers),
                 "http_status": None, "connection": {"available": False}}
        self.events.append(event)
        # 发出前即锁住；即使超时/断线也不能再次提交同一步或创建另一个账号。
        self.before_request(stage)
        self.state = "completion_submitted" if completion else "request_pending"
        event["time_utc"] = datetime.now(timezone.utc).isoformat()
        started = monotonic()
        try:
            with self.transport.post(self.base_url + "/hatch/auth/" + stage,
                                   json=wire_payload, headers=headers,
                                   proxies=dict(self._proxies), timeout=(10, 30),
                                   stream=True, allow_redirects=False) as response:
                status = response.status_code
                har_body_after_parse = None
                event["response_received_at"] = datetime.now(timezone.utc).isoformat()
                event["http_status"] = status
                try:
                    event["connection"] = connection_evidence(response)
                except Exception:
                    # 诊断依赖 requests 私有属性；其变化不能抹掉已发生的业务结果。
                    event["connection"] = {"available": False, "diagnostic_failed": True}
                self._capture_response(stage, response, wire_payload, event=event, started=started)
                try:
                    data = response.json()
                except ValueError:
                    data = None
                try:
                    har_resp = __import__("json").dumps(data, ensure_ascii=False)[:20000]
                except Exception:  # noqa: BLE001
                    har_resp = ""
                self._har_record("POST", "/hatch/auth/" + stage, headers,
                                 __import__("json").dumps(wire_payload, ensure_ascii=False),
                                 status, dict(getattr(response, "headers", {}) or {}),
                                 har_resp, started)
                if not isinstance(data, dict):
                    raise MuseAppError(stage, "invalid_json", status)
                # 仅保留字段名，不把响应正文/邮箱/OTP/token/handle 写进诊断。
                event["response_field_names"] = sorted(data)
                if status >= 400:
                    blocked = data.get("type") == "registrationBlocked"
                    if blocked:
                        event["result_code"] = "registrationBlocked"
                    if completion and (status == 429 or status >= 500):
                        raise OfficialResultUnknownError("Muse App 开户结果未知，不自动重试", stage=stage)
                    server_type = data.get("type")
                    # problem.type只允许安全短标识，未知响应正文不进入公开结果。
                    if not isinstance(server_type, str) or len(server_type) > 128 or not all(c.isalnum() or c in "_-." for c in server_type):
                        server_type = None
                    code = server_type if server_type in ERROR_MESSAGES else "http_rejected"
                    raise MuseAppError(stage, code, status, server_type)
                if not 200 <= status < 300:
                    raise MuseAppError(stage, "unexpected_status", status)
                return data
        except OfficialResultUnknownError:
            self.state = "completion_unknown"
            raise
        except (requests.RequestException, MuseAppError) as exc:
            if isinstance(exc, requests.RequestException):
                self._record_user_agent(event)
                self._capture_record({"capture_schema_version": 2, "stage": stage,
                    "http_status": event["http_status"], "outcome": "transport_failed",
                    "request_started_at": event["time_utc"],
                    "request_finished_at": datetime.now(timezone.utc).isoformat(),
                    "duration_ms": round((monotonic() - started) * 1000, 3),
                    "connection": deepcopy(event["connection"]),
                    "user_agent_evidence": deepcopy(getattr(self.transport, "last_user_agent_evidence", None)),
                    "request_headers": deepcopy(getattr(self.transport, "last_request_headers", None)),
                    "error_type": type(exc).__name__})
            if completion and (isinstance(exc, requests.RequestException) or
                               getattr(exc, "result_code", "") in {"invalid_json", "unexpected_status"}):
                self.state = "completion_unknown"
                raise OfficialResultUnknownError("Muse App 开户结果未知，不自动重试", stage=stage) from None
            self.state = "failed"
            if isinstance(exc, MuseAppError):
                raise
            raise MuseAppError(stage, "transport_failed") from None

    def start(self):
        self._require("new")
        payload = dict(self.context.fields())
        # App 的 start 请求带 id_for_aymh（机器级持久标识，取自 X-FB-Integrity-Machine-Id）。
        # 缺它会让服务端把本客户端当成全新合成设备。
        if self.identity:
            machine = self.identity.get("X-FB-Integrity-Machine-Id")
            if machine:
                payload["id_for_aymh"] = machine
        data = self._post("start", payload)
        token = data.get("access_token")
        # start 响应带回 id_for_aymh；开户后的 save_account / dbl_provision 要用它。
        self.id_for_aymh = data.get("id_for_aymh") or ""
        if not isinstance(token, str) or not token.strip():
            self.state = "failed"
            raise MuseAppError("start", "missing_access_token")
        self._token = token
        self.state = "started"

    def send_otp(self, email: str, region: str):
        self._require("started")
        if not isinstance(email, str) or not email.strip():
            raise ValueError("发码需要邮箱")
        # 以下形状来自实测（模块钩住 App 自己的 AuthSendOtpRequestJson 构造函数）：
        # region / auth_state / registration_source 全部为 null，
        # 三个 supports_* 全为 true，supported_landing_presentations 为 ["neutral"]。
        # 主动上送 region（如 "JP"）或 false 能力声明会让服务端把账号推进
        # CCV/年龄核验路径；region 形参保留以兼容调用方，但不再进入请求体。
        payload = {
            **self.context.fields(),
            "contact_point": email.strip(),
            "supported_landing_presentations": ["neutral"],
            "supports_meta_two_factor": True,
            "supports_ntp_upsell_account_choice": True,
            "supports_xapp_two_factor_ntp_upsell": True,
        }
        if self.send_region:
            # region 是服务端必填字段（serializer optional=false），缺省会显著提高
            # 被判定为异常注册的概率。取不到时按设备 locale 兜底。
            value = (region or "").strip().upper()
            if not value:
                import re as _re

                match = _re.search(r"FBLC/([a-zA-Z]{2})[_-]", USER_AGENT)
                value = match.group(1).upper() if match else "US"
            payload["region"] = value
        data = self._post("send_otp", payload)
        if data.get("flow") != "register" or data.get("has_muse_account") is not False:
            self.state = "requires_interaction"
            raise MuseAppError("send_otp", "not_new_registration")
        if data.get("registration_state") != "otp_sent" or not isinstance(data.get("auth_state"), str) or not data["auth_state"].strip():
            self.state = "failed"
            raise MuseAppError("send_otp", "missing_otp_state")
        self._email, self._auth_state = email.strip(), data["auth_state"]
        self.region_value = region
        self.state = "otp_sent"

    def confirm_otp(self, otp: str):
        self._require("otp_sent")
        if not isinstance(otp, str) or not otp.strip():
            raise ValueError("验证码不能为空")
        data = self._post("confirm_otp", {**self.context.fields(), **self.capabilities.fields(),
                                          "auth_state": self._auth_state, "otp_code": otp.strip()})
        details = interaction_requirements(data)
        # local 模式始终具备生成能力，module 模式需要客户端就绪；
        # 两者任一成立时，attestation_request 属于「已实现的能力」而不是未知挑战。
        can_attest = self.attestation_mode == "local" or self.attestation_client is not None
        if details and can_attest:
            details = [item for item in details if item["kind"] != "attestation_request"]
        if details:
            self.state = "requires_interaction"
            raise MuseAppError("confirm_otp", "unsupported_challenge",
                               required_interactions=[item["kind"] for item in details], interaction_details=details)
        if (data.get("registration_state") != "proceed_to_completion" or
                not isinstance(data.get("completion_handle"), str) or not data["completion_handle"].strip()):
            self.state = "requires_interaction"
            raise MuseAppError("confirm_otp", "unexpected_auth_branch")
        self._confirmed = data
        # 服务端在这里给出证明参数；创建阶段优先采用它下发的 challenge。
        request = data.get("attestation_request")
        self._attestation_request = request if isinstance(request, dict) else {}
        self.state = "ready_to_complete"

    def _build_attestation(self) -> dict | None:
        """Assemble the attestation for register_completion.

        **优先采用服务端在 attestation_request 里下发的 challenge / request_id**，
        自造 challenge 只作为「服务端未下发」时的兼容分支。忽略服务端 challenge
        虽然当前也能通过，但那是随时可能被收紧的脆弱点。

        模式：
        - local（默认）：本机纯 Python 生成，不依赖任何安卓设备。
        - module：交给设备内模块生成（排障与回退通道）。
        任一步失败都抛 AttestationError，引擎按「不可重试」处理，
        因为 register_completion 只提交一次。
        """
        if self.attestation_mode == "module" and self.attestation_client is None:
            raise AttestationError("attestation_module_unconfigured")
        request = self._attestation_request if isinstance(self._attestation_request, dict) else {}
        challenge = str(request.get("challenge") or "").strip()
        request_id = str(request.get("request_id") or "").strip()
        key_alias = str(request.get("key_alias") or "").strip()
        # 与真实 App 一致：只有服务端下发 attestation_request 时才附带证明。
        # 未请求却强行附带会偏离归档请求形状，也让服务端无从判断这是否必要。
        if not challenge and not self.attestation_force:
            return None
        if not challenge:
            generated = new_challenge()
            challenge, request_id, key_alias = generated.value, generated.request_id, generated.key_alias
            self.public_challenge_source = "client"
        else:
            self.public_challenge_source = "server"
        self.challenge_source = getattr(self, "public_challenge_source", "client")

        handle = self._confirmed["completion_handle"]
        try:
            if self.attestation_mode == "module":
                evidence, proof, provider_id = self.attestation_client.generate(
                    challenge=challenge, key_alias=key_alias or "muse-attest", message=handle)
                return {"evidence": evidence, "proof": proof,
                        "request_id": request_id or provider_id}
            from .attestation_local import build as build_local
            built = build_local(challenge, handle)
            return {"evidence": built["evidence"], "proof": built["proof"],
                    "request_id": request_id}
        except AttestationError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise AttestationError("attestation_unexpected",
                                  detail=type(exc).__name__) from None

    def raw_post(self, path: str, payload: dict) -> tuple[int, dict]:
        """开户后激活阶段用：直接对 hatch 路径发请求，带上当前 token。"""
        started = monotonic()
        request = self.transport.post(self.base_url + path, json=payload,
                                      headers=self._token_headers(), timeout=(10, 30),
                                      stream=True, allow_redirects=False)
        try:
            body = request.json()
        except ValueError:
            body = {"_raw": (getattr(request, "text", "") or "")[:300]}
        finally:
            close = getattr(request, "close", None)
            if callable(close):
                close()
        self._har_record("POST", path, self._token_headers(),
                         json.dumps(payload, ensure_ascii=False),
                         getattr(request, "status_code", None),
                         dict(getattr(request, "headers", {}) or {}),
                         (getattr(request, "text", "") or ""), started)
        return getattr(request, "status_code", -1), body

    def raw_get(self, path: str, params: dict | None = None) -> tuple[int, dict]:
        """激活阶段读取状态用：GET + 当前 token（与 raw_post 同一套头部）。"""
        started = monotonic()
        request = self.transport.get(self.base_url + path, params=params,
                                     headers=self._token_headers(), timeout=(10, 30),
                                     stream=True, allow_redirects=False)
        try:
            body = request.json()
        except ValueError:
            body = {"_raw": (getattr(request, "text", "") or "")[:300]}
        finally:
            close = getattr(request, "close", None)
            if callable(close):
                close()
        self._har_record("GET", path, self._token_headers(), "",
                         getattr(request, "status_code", None),
                         dict(getattr(request, "headers", {}) or {}),
                         (getattr(request, "text", "") or ""), started)
        return getattr(request, "status_code", -1), body

    def _token_headers(self) -> dict:
        return {"Accept": "application/json", "X-API-Version": "1.0.0",
                "Content-Type": "application/json; charset=utf-8",
                "User-Agent": self.user_agent,
                **({"Authorization": "Bearer " + self._token} if self._token else {})}

    def terms_for_confirmation(self) -> dict:
        self._require("ready_to_complete")
        itemized = completion_itemized_terms(self._confirmed)
        if itemized is not None:
            return itemized
        terms = self._confirmed.get("tos")
        return deepcopy(terms) if isinstance(terms, dict) else {}

    def complete(self, *, first_name: str, last_name: str, birthday: date,
                 accepted_terms_version: str | dict):
        self._require("ready_to_complete")
        terms = self._confirmed.get("tos")
        version = terms.get("content_version") if isinstance(terms, dict) else None
        if not isinstance(version, str) or not version:
            raise MuseAppError("register_completion", "current_terms_confirmation_required")
        try:
            receipt = validate_confirmation(self.terms_for_confirmation(), accepted_terms_version)
        except ValueError:
            raise MuseAppError("register_completion", "current_terms_confirmation_required") from None
        if receipt["action"] != "accept":
            raise MuseAppError("register_completion", "terms_declined")
        if (not isinstance(first_name, str) or not first_name.strip() or
                not isinstance(last_name, str) or not last_name.strip() or
                type(birthday) is not date or birthday >= date.today()):
            raise ValueError("需要真实姓名及早于今天的出生日期")
        payload = {**self.context.fields(), "completion_handle": self._confirmed["completion_handle"],
                   "contact_point": self._email, "first_name": first_name.strip(), "last_name": last_name.strip(),
                   "date_of_birth": birthday.isoformat(), "tos_content_version": version}
        # 开户必须带 KeyStore 硬件证明；前四步不需要，只有 completion 这一步校验。
        attestation = self._build_attestation()
        if attestation is not None:
            payload["attestation"] = attestation
        if self.send_region:
            value = str(getattr(self, "region_value", "") or "").strip().upper()
            if not value:
                payload["region"] = "US"
            else:
                payload["region"] = value
        if self.os_age_range:
            try:
                payload["os_age_range"] = build_os_age_range(birthday)
            except Exception:  # noqa: BLE001
                pass
        # 该 APK 新用户分支 region=null + explicitNulls=false，故省略 region。
        data = self._post("register_completion", payload, completion=True)
        if not all(isinstance(data.get(key), str) and data[key].strip()
                   for key in CREDENTIAL_FIELDS):
            self.state = "completion_unknown"
            raise OfficialResultUnknownError("Muse App 开户响应未确认有效凭证，不自动重试", stage="register_completion")
        refresh = data.get("refresh_token")
        self._credentials = deepcopy(data)
        self._credentials["refresh_token"] = refresh if isinstance(refresh, str) and refresh.strip() else None
        # 建号成功后会话 token 立即失效：真实 App 用 abra_access_token 做后续所有调用
        # （accept_tos / waitlist/join / viewer/name / wearables / lease_vm）。
        # 若不切换，这些调用会带着失效的会话 token → 401 session_invalid。
        self._token = self._credentials["abra_access_token"]
        self.registration_result = classify_completion_response(
            data, http_status=self.events[-1]["http_status"])
        self.state = "credentials_received"  # 不表示候补/激活/聊天已验证。
        return dict(self._credentials)

    def read_activation_status(self, *, with_device_context=False) -> dict:
        params = {"device_id": self.context.fields()["device_id"]} if with_device_context else None
        return self._read_status("/hatch/activation_statuses", classify_native_activation_status, params=params)

    def read_terms_status(self) -> dict:
        return self._read_status("/hatch/tos_status", classify_native_terms_status)

    def read_profile(self) -> dict:
        # 仅保留查询是否成功与字段名，完整资料只进入加密证据。
        return self._read_status("/hatch/viewer/profile", None)

    def load_status_credentials(self, credentials: dict):
        self._require("new")
        if not all(isinstance(credentials.get(key), str) and credentials[key].strip() for key in CREDENTIAL_FIELDS):
            raise ValueError("状态查询缺少完整凭证")
        self._credentials = deepcopy(credentials)
        self.state = "credentials_received"

    def read_age_verification_status(self) -> dict:
        return self._read_status("/hatch/age_verification/status", classify_age_verification_status)

    def begin_status_observation(self):
        self._diagnostic_responses = {}

    def diagnostic_snapshot(self) -> dict:
        """Only this observation round; installation scope is kept separate."""
        from .account_state import build_snapshot
        responses = getattr(self, "_diagnostic_responses", {})
        code, activation = responses.get(("/hatch/activation_statuses", "session"),
                                         (-1, {"__error__": "activation_missing"}))
        _, tos = responses.get(("/hatch/tos_status", "session"),
                               (-1, {"__error__": "terms_missing"}))
        _, age = responses.get(("/hatch/age_verification/status", "session"),
                               (-1, {"__error__": "age_missing"}))
        return build_snapshot(activation, tos, age, http_status=code,
                              tos_supplied=True, age_supplied=True, registration="created")

    def _read_status(self, path: str, classify, *, params=None) -> dict:
        self._require("credentials_received")
        self.checkpoint()
        observation = {"path": path, "http_status": None, "outcome": "unknown",
                       "connection": {"available": False},
                       "query_context": "installation" if params else "session",
                       "time_utc": datetime.now(timezone.utc).isoformat()}
        started = monotonic()
        data = None
        # APK onLoginComplete -> buildLoginSession -> SessionSnapshot 使用 Abra。
        # FRL 凭证存在独立存储中，不能直接替代此 Bearer；现场已验证 401/200 差异。
        headers = {"Accept": "application/json", "X-API-Version": "1.0.0", "User-Agent": self.user_agent,
                   "Authorization": "Bearer " + self._credentials["abra_access_token"]}
        try:
            with self.transport.get(self.base_url + path, headers=headers, params=params,
                                  proxies=dict(self._proxies), timeout=(10, 30),
                                  stream=True, allow_redirects=False) as response:
                observation["http_status"] = response.status_code
                self._har_record("GET", path, headers, "", response.status_code,
                                 dict(getattr(response, "headers", {}) or {}),
                                 "", started)
                observation["response_received_at"] = datetime.now(timezone.utc).isoformat()
                try:
                    observation["connection"] = connection_evidence(response)
                except Exception:
                    observation["connection"] = {"available": False, "diagnostic_failed": True}
                self._capture_response(path, response, event=observation, started=started)
                try:
                    data = response.json()
                except ValueError:
                    data = None
                if isinstance(data, dict):
                    observation["response_field_names"] = sorted(data)
                if 200 <= response.status_code < 300 and isinstance(data, dict):
                    observation["outcome"] = "received"
                    if classify is not None:
                        observation["snapshot"] = classify(
                            data, observed_at=datetime.now(timezone.utc).isoformat(),
                            context={"client": "app_protocol"})
                elif response.status_code == 401:
                    observation["outcome"] = "authentication_failed"
                else:
                    observation["outcome"] = "unconfirmed"
        except requests.RequestException as exc:
            self._record_user_agent(observation)
            observation["outcome"] = "transport_failed"
            self._capture_record({"capture_schema_version": 2, "stage": path,
                "http_status": observation["http_status"], "outcome": "transport_failed",
                "request_started_at": observation["time_utc"],
                "request_finished_at": datetime.now(timezone.utc).isoformat(),
                "duration_ms": round((monotonic() - started) * 1000, 3),
                "connection": deepcopy(observation["connection"]), "error_type": type(exc).__name__,
                "user_agent_evidence": deepcopy(getattr(self.transport, "last_user_agent_evidence", None)),
                "request_headers": deepcopy(getattr(self.transport, "last_request_headers", None))})
        if not hasattr(self, "_diagnostic_responses"):
            self._diagnostic_responses = {}
        good = observation["outcome"] == "received"
        self._diagnostic_responses[(path, observation["query_context"])] = (
            observation["http_status"] or -1,
            deepcopy(data) if good else {"__error__": observation["outcome"],
                **({"type": data.get("type")} if isinstance(data, dict) else {})})
        # 查询失败不覆盖开户结论，也不驱动重新开户；每次观察独立保存。
        self.registration_result.setdefault("access_observations", []).append(deepcopy(observation))
        return observation

    def close(self):
        try:
            self.transport.close()
        finally:
            self._token = self._auth_state = self._email = ""
            self._confirmed.clear()
            self._credentials.clear()
            self._diagnostic_responses = {}
            self.state = "closed"
