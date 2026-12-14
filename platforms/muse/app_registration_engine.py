"""二代单账号 App 协议入口。每次尝试只提交一次，不回退浏览器。"""
from platforms.muse.module_endpoint import module_base_url as _module_endpoint
from platforms.muse.registration_options import parse_bool, requested_region
from copy import deepcopy
import ipaddress
import json
import re
import time
from datetime import datetime, timezone
from uuid import uuid4

from core.base_mailbox import resolve_mailbox_account
from core.base_platform import Account, AccountStatus
from core.config_store import config_store
from core.task_runtime import (LocalPostSuccessError, NonRetryableRegisterError,
                               OfficialResultUnknownError, check_proxy_deadline,
                               TaskInterruption, StopTaskRequested, SkipCurrentAttemptRequested,
                               ProxySessionExpiredError)
from . import app_interaction
from .app_protocol import AppContext, MuseAppClient, MuseAppError
from .app_storage import AppJournal, storage_preflight
from .app_result import normalize_result, aggregate_access
from .evidence_redaction import public_projection
from .registration_options import validate_profile
from .app_contract import public_error_message
from .app_transport import USER_AGENT, validate_transport
from .app_terms import validate_confirmation


def _int_option(value, default: int) -> int:
    """把配置里可能是字符串的整数选项安全转成 int（批量测试参数用）。"""
    try:
        parsed = int(str(value).strip())
    except (TypeError, ValueError):
        return default
    return parsed


def _valid_ip(value):
    """把值解析为规范 IP 字符串；缺失或非法一律返回 None，不抛异常。

    出口观测里「非空但不是 IP」的字符串（例如 'not-an-ip'）不能算已观测，
    也不能让它在后续比较里抛 ValueError 而覆盖已经成功的观测。
    """
    try:
        return str(ipaddress.ip_address(str(value or "").strip()))
    except ValueError:
        return None


#: 两次出口观测可比的前提：初始侧必须来自公共代理探测（与末尾侧同一条链路）。
_COMPARABLE_EXIT_SOURCES = ("shifter_attempt_probe", "manual_proxy_probe")


def protocol_enabled():
    return config_store.get("muse_app_protocol_enabled", False) in (True, "true", "1")



def probe_device_exit(timeout: int = 30) -> dict:
    """通过设备内模块探测**App 实际出网**的 IP 与国家。

    为什么需要它：tigon 模式下 App 自己发请求，走的是设备网络栈
    （可能挂着 VPN/代理），与我们代码里用的 Shifter HTTP 代理完全是两条链路。
    之前用 shifter 探测来定 region，导致「设备走美国、region 却报 JP」的自相矛盾。

    返回 {"ip","country","checked_at","source"}，失败返回 {}。
    """
    from .runtime_binding import check_active_binding
    check_active_binding()
    import json as _json
    from datetime import datetime as _dt, timezone as _tz

    import requests as _rq

    from platforms.muse.module_endpoint import module_base_url as _module_url

    try:
        resp = _rq.post(
            f"{_module_url()}/forward",
            json={"url": "https://ipinfo.io/json", "method": "GET",
                  "headers": {"Accept": "application/json"}, "body": ""},
            timeout=timeout, proxies={"http": None, "https": None},
        )
        text = str(resp.json().get("result", ""))
        if "|" not in text:
            return {}
        data = _json.loads(text.split("|", 1)[1])
        country = str(data.get("country") or "").strip().upper()
        ip = str(data.get("ip") or "").strip()
        if not ip:
            return {}
        return {"ip": ip, "country": country,
                "checked_at": _dt.now(_tz.utc).isoformat(),
                "source": "device_module_probe"}
    except Exception:  # noqa: BLE001
        return {}


def registration_region(observed_exit):
    evidence = observed_exit if isinstance(observed_exit, dict) else {}
    country = str(evidence.get("country") or "").strip().upper()
    try:
        ipaddress.ip_address(evidence.get("ip") or "")
    except ValueError:
        raise NonRetryableRegisterError("本轮出口未探测到有效IP，未发码") from None
    if not re.fullmatch(r"[A-Z]{2}", country):
        raise NonRetryableRegisterError("本轮出口未探测到国家代码，未发码；不会默认填JP")
    return country


class MuseAppRegistrationEngine:
    def __init__(self, platform):
        self.platform = platform
        self.extra = deepcopy(platform.config.extra)
        self.log = getattr(platform, "_log_fn", lambda _: None)
        self.task_id = getattr(platform, "_task_id", "")
        self.journal = None
        self.public = {}

    def checkpoint(self):
        from .runtime_binding import current_binding
        from .node_control import check_permission
        from .node_guard import NodeControlBlocked
        binding = current_binding()
        if binding is not None:
            try:
                check_permission(binding.node_key)
            except NodeControlBlocked as exc:
                raise StopTaskRequested('节点自动操作已撤销：' + exc.state) from None
        check_proxy_deadline(self.platform)
        control = getattr(self.platform, "_task_control", None)
        if control:
            control.checkpoint(attempt_id=getattr(self.platform, "_task_attempt_token", None))

    def publish(self, stage, **fields):
        self.public.update(stage=stage, **fields)
        if getattr(self, "client", None) is not None:
            self.public["user_agent_observations"] = deepcopy(self.client.user_agent_observations)
        self.public = normalize_result(self.public)
        self.platform._last_failure_stage = stage
        self.journal.save(self.public)
        self.platform._muse_result = public_projection(self.public)

    def finalize_mailbox(self, account, status):
        setter = getattr(getattr(self.platform, "mailbox", None), "set_account_status", None)
        if account is not None and callable(setter):
            setter(account, status)

    def release_unsubmitted_mailbox(self, account, *, specified):
        if specified:
            return
        try:
            self.finalize_mailbox(account, "available")
        except Exception:
            self.log("Muse未提交邮箱回收失败，已保留原始处理结果")

    def wait_for_status(self, seconds=3):
        """仅等待一次准入复查；可停止，且不会延长本轮代理期限。"""
        until = time.monotonic() + seconds
        while True:
            self.checkpoint()
            remaining = until - time.monotonic()
            if remaining <= 0:
                return
            time.sleep(min(0.2, remaining))

    def observe_final_exit(self, *, interrupted=False):
        """经公共任务注入的原代理观察；任何取证失败均不能覆盖开户结果。"""
        initial = self.public.get("registration_exit") or {}
        # 口径对齐：必须是合法 IP 才算已观测。非空但非法的字符串不能冒充实测。
        initial_ip = _valid_ip(initial.get("ip"))
        before = {"phase": "before_registration",
                  "outcome": "observed" if initial_ip else "not_executed",
                  **{key: initial.get(key) for key in ("ip", "country", "checked_at", "source")}}
        if initial_ip is None:
            raw = str(initial.get("ip") or "").strip()
            before["reason"] = "before_probe_unavailable" if not raw else "before_invalid_ip"
        observations = [before]
        final = {"phase": "after_registration", "outcome": "not_executed",
                 "checked_at": datetime.now(timezone.utc).isoformat()}
        self.public.update(exit_observations=observations, exit_consistency="unknown")
        observations.append(final)
        if interrupted:
            final["reason"] = "task_interrupted_or_proxy_expired"
            return
        observer = getattr(self.platform, "_registration_exit_observer", None)
        if not callable(observer):
            final["reason"] = "observer_unavailable"
            return
        try:
            self.checkpoint()
            deadline = getattr(self.platform, "_proxy_deadline", None)
            clock = getattr(self.platform, "_ttl_clock", time.monotonic)
            budget = getattr(self.platform, "_registration_exit_probe_budget", 16)
            if deadline is not None and float(deadline) - float(clock()) <= float(budget):
                final["reason"] = "insufficient_proxy_lifetime"
                return
            check = observer()
            # 只投影公共观测字段，不暴露代理认证、供应商原文或异常文本。
            if not isinstance(check, dict) or check.get("ok") is not True:
                final.update(outcome="failed", reason="probe_failed")
                return
            ip = _valid_ip(check.get("ip"))
            country = str(check.get("country") or "").strip().upper()
            if ip is None or not re.fullmatch(r"[A-Z]{2}", country):
                final.update(outcome="failed", reason="invalid_probe_result")
                return
            final.update(outcome="observed", ip=ip, country=country,
                         checked_at=check.get("checked_at") or final["checked_at"], source="same_proxy_final_probe")
            # 一致性只在「初始侧也是合法 IP，且来源是同一类公共代理」时判定。
            # 初始缺失/非法、来源不同、来源未知，一律 unknown —— 不可比的数据不得声称一致。
            initial_source = str(initial.get("source") or "")
            if initial_ip is None:
                self.public["exit_consistency"] = "unknown"
                final["reason"] = "before_observation_missing"
            elif initial_source == "device_module_probe":
                self.public["exit_consistency"] = "unknown"
                final["reason"] = "incomparable_device_vs_proxy_source"
            elif initial_source not in _COMPARABLE_EXIT_SOURCES:
                self.public["exit_consistency"] = "unknown"
                final["reason"] = "incomparable_unknown_source"
            else:
                self.public["exit_consistency"] = ("same_at_observed_times" if ip == initial_ip and
                    country == str(initial.get("country") or "").upper() else "changed")
        except (TaskInterruption, ProxySessionExpiredError):
            final["reason"] = "task_interrupted_or_proxy_expired"
        except Exception:
            final.update(outcome="failed", reason="probe_failed")

    def observe_access(self, client):
        client.begin_status_observation()
        def observe(stage, path, read):
            self.publish(stage)
            try:
                observation = read()
            except (TaskInterruption, ProxySessionExpiredError):
                raise
            except Exception:
                observation = {"path": path, "outcome": "query_failed"}
                client.registration_result.setdefault("access_observations", []).append(observation)
            observations = client.diagnostic_observations()
            self.public["access_observations"] = observations
            self.public["access"] = aggregate_access(observations)
            self.publish(stage)
            return observation

        observe("activation_status", "/hatch/activation_statuses", client.read_activation_status)
        observe("age_verification_status", "/hatch/age_verification/status", client.read_age_verification_status)
        device_observation = observe("activation_status_device", "/hatch/activation_statuses",
            lambda: client.read_activation_status(with_device_context=True))
        observe("terms_status", "/hatch/tos_status", client.read_terms_status)
        observe("profile_status", "/hatch/viewer/profile", client.read_profile)
        # null只代表本次未确认候补。仅对成功但未知的状态再读一次，不重试开户。
        if (device_observation.get("outcome") == "received" and
                device_observation.get("snapshot", {}).get("waitlist") == "unknown"):
            self.publish("awaiting_status_recheck")
            self.wait_for_status()
            observe("activation_status_recheck", "/hatch/activation_statuses",
                lambda: client.read_activation_status(with_device_context=True))
        return client.diagnostic_observations()

    FIRST_NAMES = ("Aiden", "Caleb", "Dylan", "Ethan", "Grace", "Hazel", "Iris", "Jonah",
                   "Kira", "Leo", "Maya", "Nora", "Owen", "Piper", "Quinn", "Rhea",
                   "Silas", "Tara", "Uma", "Vera", "Wyatt", "Xenia", "Yara", "Zane")
    LAST_NAMES = ("Adams", "Bennett", "Carter", "Dalton", "Ellis", "Foster", "Garcia",
                  "Hayes", "Ingram", "Jensen", "Keller", "Lawson", "Mercer", "Nolan",
                  "Osborne", "Parker", "Quinlan", "Reeves", "Sutton", "Turner", "Vance",
                  "Whitaker", "Yates", "Zimmer")

    def _sync_attestation_evidence(self, client) -> None:
        """把本次证明的取证同步到公开结果；成功与失败路径都必须调用。"""
        source = getattr(client, "challenge_source", None)
        if source:
            self.public["attestation_challenge_source"] = source
        level = getattr(client, "attestation_level", None)
        if level:
            self.public["attestation_level"] = level
        sent = getattr(client, "attestation_sent", None)
        if sent is not None:
            self.public["attestation_sent"] = bool(sent)
        length = getattr(client, "attestation_evidence_length", 0)
        if length:
            self.public["attestation_evidence_length"] = int(length)
        request_id = getattr(client, "attestation_request_id", "")
        if request_id:
            self.public["attestation_request_id"] = request_id
        diagnostic = getattr(client, "confirm_otp_diagnostic", None)
        if diagnostic:
            self.public["confirm_otp_diagnostic"] = diagnostic

    def _tigon_bootstrap(self) -> dict:
        """按 docs/62 §2.4 预热 tigon（冷启默认关闭）。

        docs/62 后半段自己记录「冷启后仍持续 403」，且冷启会让 App 反复重启，
        因此默认只做健康检查（模块健康即返回），冷启需显式 muse_tigon_cold_start=1。

        ensure_ready() 在模块健康时会直接返回 module_already_healthy 而不冷启，
        因此要在「需要重建连接池」时先终止 App 进程，让它真正走冷启分支。
        """
        from .tigon_bootstrap import ensure_ready
        force = parse_bool(self.extra.get("muse_tigon_cold_start", False),
                           name="muse_tigon_cold_start")
        actions = []
        if force:
            from .tigon_bootstrap import _adb, APP_PACKAGE
            try:
                _adb("shell", f"am force-stop {APP_PACKAGE}", timeout=60)
                actions.append("force_stop_app")
                self.log("Tigon 预热：已终止 App，准备冷启重建连接池")
            except Exception as exc:  # noqa: BLE001
                actions.append(f"force_stop_failed: {type(exc).__name__}")
        result = ensure_ready(log=self.log)
        actions.extend(result.get("actions") or [])
        result["actions"] = actions
        self.log(f"Tigon 预热完成：{actions}")
        return result

    def _minimal_headers(self) -> bool:
        """只发真实 App 的三个请求头（默认开）。设 0 回到旧的多头行为。"""
        return parse_bool(self.extra.get("muse_minimal_headers", True),
                          name="muse_minimal_headers")

    def _attest_force(self) -> bool:
        """服务端没要证明时也附带证明（默认开）。

        docs/67 §4.2 实测：手动 UI 每次 register_completion 都带 attestation，
        而我们此前只在服务端下发 attestation_request 时才带，因此存在差异。
        docs/69 §零 的 V7 正是这一项，此前从未验证。设 muse_attest_force=0 可关闭。
        """
        return parse_bool(self.extra.get("muse_attest_force", True), name="muse_attest_force")

    def _completion_delay(self) -> float:
        """register_completion 前的等待秒数（默认 12）。

        docs/69 §零 V8：手动 UI 在 confirm_otp 与 register_completion 之间隔 11–19 秒，
        我们实测只有 2 秒，这是验证矩阵里唯一还没排除的差异项。默认值取手动区间的
        低端 12 秒；设 muse_completion_delay_seconds=0 可关闭。
        """
        raw = self.extra.get("muse_completion_delay_seconds", 12)
        try:
            return max(0.0, float(raw or 0))
        except (TypeError, ValueError):
            return 0.0

    def _debug_raw(self) -> bool:
        """排障开关：把 Muse 请求/响应原文写本地文件。默认关。"""
        return parse_bool(self.extra.get("muse_debug_raw_capture", True), name="muse_debug_raw_capture")

    def _attest_software(self) -> bool:
        """软件证明开关（默认开）。按 local/module 生成并在证据标注级别；设 0 回到阻断策略。"""
        return parse_bool(self.extra.get("muse_attest_software", True), name="muse_attest_software")

    def _auto_profile(self) -> bool:
        """只解析历史选项；生产入口拒绝自动资料，要求明确输入。"""
        return parse_bool(self.extra.get("muse_auto_profile", False), name="muse_auto_profile")

    def _generate_profile(self):
        """历史辅助函数，生产注册入口不调用；不能将年份范围当APK规则。"""
        import secrets
        from datetime import date as _date
        first = secrets.choice(self.FIRST_NAMES)
        last = secrets.choice(self.LAST_NAMES)
        # 出生年份可配置（默认 1988–1999）；批量测试时可用来观察年龄段影响
        year_min = _int_option(self.extra.get("muse_birth_year_min"), 1988)
        year_max = _int_option(self.extra.get("muse_birth_year_max"), 1999)
        if year_min > year_max:
            year_min, year_max = year_max, year_min
        year_max = min(year_max, _date.today().year - 18)   # 必须成年
        year_min = min(year_min, year_max)
        year = secrets.randbelow(max(1, year_max - year_min + 1)) + year_min
        month = secrets.randbelow(12) + 1
        day = secrets.randbelow(28) + 1           # 1–28，避开大小月边界
        birthday = _date(year, month, day)
        return first, last, birthday

    def _activate(self, client, first: str, credentials: dict | None = None, last: str = "") -> dict:
        """显式激活任务复用P72动作契约；不回退姓名或无条件执行POST。"""
        if not self._want_activation():
            return {'steps': [], 'error': 'action_confirmation_required'}
        from .action_contract import execute_plan
        allowed = ['waitlist_join', 'wearables_link', 'lease_vm']
        if self._auto_terms():
            allowed.append('accept_tos')
        if self._want_name():
            allowed.append('viewer_name')
        def observe():
            client.begin_status_observation()
            client.read_activation_status()
            client.read_terms_status()
            client.read_age_verification_status()
            return client.diagnostic_snapshot()
        return execute_plan(self.journal.id, observe=observe,
            read_terms=lambda: client.raw_get('/hatch/tos_status'), sender=client.raw_post,
            allowed_actions=allowed, profile={'first_name': first, 'last_name': last},
            authorization_source='task_activation_options')

    def _want_activation(self) -> bool:
        """是否执行激活链（默认开）。开着才会走到 lease_vm 拿到 VM。

        动作契约仍会逐动作校验状态：需要年龄核验时一律拒绝，不会越权写入；
        显式设 muse_activate=0 可回到只读收尾。
        """
        return parse_bool(self.extra.get("muse_activate", True), name="muse_activate")

    def _want_name(self) -> bool:
        return parse_bool(self.extra.get("muse_set_assistant_name", False), name="muse_set_assistant_name")

    def _auto_terms(self) -> bool:
        """是否自动确认条款。

        默认开启（自动注册）；显式设置 muse_auto_terms=0 可回到人工确认。
        """
        return parse_bool(self.extra.get("muse_auto_terms", True), name="muse_auto_terms")

    def _auto_terms_value(self, terms: dict, confirmation_id):
        """构造与人工确认等价的接受值。

        普通条款只要版本字符串；逐项同意屏需要版本、动作、摘要与全部必选项都一致，
        否则 validate_confirmation 会拒绝——自动确认不降低任何校验强度。
        """
        version = terms.get("content_version")
        if terms.get("presentation") != "itemized_consent_screen":
            return version
        items = terms.get("consent_items") or []
        return json.dumps({
            "version": version,
            "action": "accept",
            "confirmation_id": confirmation_id,
            "digest": terms.get("confirmation_digest"),
            "accepted_items": [True] * len(items),
        })

    def _attest_mode(self, transport) -> str:
        """兼容读取历史配置；local/module均未证明接入官方attestor。"""
        mode = str(self.extra.get("muse_attest_mode") or "").strip().lower()
        if mode in ("local", "module"):
            return mode
        return "local"

    def _tigon_headers(self, device_id, user_agent):
        """从同端点读取模块设备头快照；不宣称六个头均实际在线发送。"""
        if getattr(self, '_runtime_binding', None) is not None:
            return dict(self._runtime_binding.headers)
        from .app_transport import TigonTransport
        from .module_endpoint import parse_module_endpoint
        host, port = parse_module_endpoint(_module_endpoint())
        headers = dict(TigonTransport({}, port=port, host=host).device_headers() or {})
        headers["User-Agent"] = user_agent or headers.get("User-Agent") or USER_AGENT
        headers["X-FB-Device-ID"] = headers.get("X-FB-Device-ID") or device_id
        return headers

    def _tigon_identity(self):
        """读取同端点的安装ID与UA快照，不据此推断拒绝原因或最终请求头。"""
        if getattr(self, '_runtime_binding', None) is not None:
            return self._runtime_binding.installation_id, self._runtime_binding.user_agent
        from .app_transport import TigonTransport
        from .module_endpoint import parse_module_endpoint
        host, port = parse_module_endpoint(_module_endpoint())
        probe = TigonTransport({}, port=port, host=host)
        try:
            device_id = probe.device_identity()
        except Exception as exc:
            raise NonRetryableRegisterError(
                "Muse Tigon 模块未就绪，无法取得 App 设备标识") from exc
        self.public.update(muse_device_source="app")
        return device_id, probe.app_user_agent

    def _binding_context(self):
        from .runtime_binding import locked_binding
        return locked_binding(_module_endpoint())

    def run(self, email=None):
        from .module_endpoint import resolve_task_endpoint, use_module
        try:
            endpoint = resolve_task_endpoint(self.extra)
        except ValueError as exc:
            raise NonRetryableRegisterError(str(exc)) from None
        # 包括全局默认也整轮冻结；配置中途变化不影响/device、/forward、/attest。
        with use_module(endpoint):
            return self._run_inner(email)

    def _run_inner(self, email=None):
        if not protocol_enabled():
            raise NonRetryableRegisterError("Muse App 协议开关未开启")
        if not self.task_id:
            raise NonRetryableRegisterError("App 协议需要二代任务上下文")
        try:
            from .registration_options import execution_origin
            self._execution_origin = execution_origin(self.extra)
            region = requested_region(self.extra)
            if self._auto_profile():
                raise ValueError("Muse注册需要明确提供姓名和生日，不能自动生成资料")
            skip_exit_probe = parse_bool(self.extra.get("muse_skip_device_exit_probe", False),
                                         name="muse_skip_device_exit_probe")
            # 所有可能触发后续操作的开关在领取邮箱前校验。
            self._want_activation(); self._want_name(); self._auto_terms()
        except ValueError as exc:
            raise NonRetryableRegisterError(str(exc)) from None
        first, last, birthday = validate_profile(self.extra)
        transport = validate_transport(self.extra.get("muse_transport", "tigon"), self.platform.config.proxy)
        if not self.platform.config.proxy and transport != "tigon":
            raise NonRetryableRegisterError("App 协议需要显式代理，未配置时不申请邮箱或回退直连")
        storage_preflight()
        from contextlib import ExitStack
        with ExitStack() as scope:
            try:
                self._runtime_binding = scope.enter_context(self._binding_context())
            except Exception as exc:
                raise NonRetryableRegisterError('Muse设备绑定未通过，未领取邮箱或发码：' +
                    (str(exc) if isinstance(exc, ValueError) else type(exc).__name__)) from None
            return self._run_bound(email, region, first, last, birthday, transport, skip_exit_probe)

    def _run_bound(self, email, region, first, last, birthday, transport, skip_exit_probe):
        # 节点锁贯穿OTP等待、注册及后续读取；异常退出由OS锁作用域释放。
        auto_profile_used = False
        exit_evidence = getattr(self.platform, "_registration_exit", None)
        if transport == "tigon" and not skip_exit_probe:
            # 设备出口仅用于网络证据，不作为用户资料地区或OTP提示。
            # 单测环境通过 muse_skip_device_exit_probe 跳过（否则会连真实设备）。
            device_exit = probe_device_exit()
            if device_exit:
                exit_evidence = device_exit
        registration_region(exit_evidence)  # 只验证网络证据，不返回注册资料
        # tigon 依赖设备内模块。必须在领取邮箱之前就确认模块可达，
        # 否则模块离线会白白消耗一个邮箱，报错还落在开户阶段难以定位。
        tigon_identity = None
        if transport == "tigon":
            # 只读绑定已经确认实例/进程/模块；不再调用固定默认实例的冷启恢复器。
            try:
                tigon_identity = self._tigon_identity()
            except NonRetryableRegisterError:
                raise NonRetryableRegisterError(
                    "Muse Tigon 模块未就绪，未启动或重连设备；"
                    "请检查 LSPatch 模块是否生效（logcat 关键字 LSPTEST）") from None
        self.checkpoint()
        manual = self.extra.get("muse_otp_mode", "auto") == "manual"
        if manual:
            if not email or "@" not in email:
                raise NonRetryableRegisterError("人工接码模式需要指定邮箱")
            address, mailbox_account, before_ids = email.strip().lower(), None, set()
        else:
            mailbox = self.platform.mailbox
            mailbox_account = resolve_mailbox_account(mailbox, email)
            address = mailbox_account.email.strip().lower()
            self.platform._last_attempt_email = address
            # 使用公共邮箱契约，不依赖供应商私有方法或供应商类型。
            try:
                before_ids = mailbox.get_registration_message_ids(mailbox_account)
            except Exception:
                self.release_unsubmitted_mailbox(mailbox_account, specified=bool(email))
                raise
        self.platform._last_attempt_email = address
        try:
            self.journal = AppJournal(task_id=self.task_id, email=address)
        except Exception:
            self.release_unsubmitted_mailbox(mailbox_account, specified=bool(email))
            raise
        self.public = {"schema_version": 2, "executor": "app_protocol", "email": address,
                       "execution_mode": "module_forwarded", "diagnostics": {"schema_version": 1},
                       "task_id": self.task_id, "attempt_id": self.journal.id,
                       "device_id": self.journal.device_id, "waterfall_id": self.journal.waterfall_id,
                       "journal_installation_id": self.journal.device_id,
                       "installation_id": self._runtime_binding.installation_id,
                       "runtime_binding": self._runtime_binding.public(),
                       "runtime_binding_private": self._runtime_binding.private(),
                       "execution_origin": self._execution_origin,
                       "registration": "in_progress", "credentials": "not_received",
                       "execution": "running", "persistence": "not_applicable",
                       "result_code": "pending", "access_observations": []}
        today = datetime.now().date()
        self.public["profile_source"] = "auto" if auto_profile_used else "task"
        self.public["profile_validation"] = {"source": "auto_profile" if auto_profile_used else "task_snapshot",
                                            "birthdate_format": "iso_date",
            "age_years": today.year - birthday.year - ((today.month, today.day) < (birthday.month, birthday.day)),
            "submitted_matches_snapshot": None}
        # tigon 传输由设备内的 App 发请求，device_id 必须用 App 自己的值；
        # native 传输由本机发请求，device_id 由本账号自己持有（请求头与请求体必须一致）。
        device_id = self.journal.device_id
        app_user_agent = None
        identity = None
        if transport == "tigon":
            device_id, app_user_agent = tigon_identity
            # 上报必须与真实请求一致：解析出 App 的 device_id 后立即回填。
            self.public["device_id"] = device_id
            # 同时取回 App 的设备头，让 start 的 id_for_aymh 与 App 完全相同。
            identity = self._tigon_headers(device_id, app_user_agent)
        attest_mode = self._attest_mode(transport)
        # 设备身份只能来自 tigon 模块的真实读取；本地伪造的 native 路径已移除。
        native = transport == "tigon"
        effective_user_agent = (identity or {}).get("User-Agent") if identity else (
            app_user_agent if native and app_user_agent else USER_AGENT)
        self.public["client_context"] = {
            "runtime": "python_in_app_forwarder" if native else "python",
            "transport": transport,
            "attestation_mode": attest_mode,
            "attestation_available": False,
            "attestation_provenance": "local_template" if attest_mode == "local" else "module_self_built_keystore",
            "user_agent": effective_user_agent,
            "user_agent_source": "device_snapshot" if app_user_agent else "client_prepared",
            "installation_scope": "device_app" if native else "local_client",
            "native_tigon": native,
            "android_device_signals": None,
            "identity_injected": identity is not None,
            "supported_interactions": ["otp", "terms"],
        }
        self.public["client_context"]["proxy_policy"] = "pinned_for_flow"
        self.public.update(send_otp_region=region, registration_exit=deepcopy(exit_evidence),
                           region_sources={"send_otp": "task" if region else "omitted",
                                           "register_completion": "omitted_app_email_branch",
                                           "network_country": "exit_observation"})
        # HAR 记录：每一步请求落盘，便于与 MuMu 手工操作逐参数对比
        har_recorder = None
        try:
            from .har import HarRecorder
            har_dir = self.extra.get("muse_har_dir") or str(
                __import__("pathlib").Path(__file__).resolve().parents[2] / "outputs" / "har")
            # 只复用本轮已读取的设备快照；不额外读取全局默认节点，
            # 不覆盖HAR中的client_prepared头。
            override = dict(identity or {})
            har_recorder = HarRecorder(har_dir, f"{self.journal.waterfall_id}-{address}",
                                       override_headers=override, evidence_sink=self.journal.capture)
        except Exception:  # noqa: BLE001
            har_recorder = None
        # ── tigon 预热（docs/62 §2.4）──────────────────────────────
        # 连接池老化会让 start 签发的 token 与后续请求不属于同一连接，
        # 文档实测表现为 send_otp/后续步骤被拒。ensure_ready() 在模块健康时
        # 直接返回、不做冷启，所以要真正重建连接池必须由我们先终止 App。
        try:
            bootstrap = self._tigon_bootstrap()
            self.public["tigon_bootstrap"] = bootstrap.get("actions")
        except Exception as exc:  # noqa: BLE001
            self.public["tigon_bootstrap"] = [f"failed: {type(exc).__name__}"]
            self.public["tigon_bootstrap_error"] = str(exc)[:300]
            raise NonRetryableRegisterError(
                f"tigon 预热失败：{type(exc).__name__}: {exc}"
            ) from exc
        client = MuseAppClient(proxy_url=self.platform.config.proxy,
                               context=AppContext(device_id, self.journal.waterfall_id),
                               checkpoint=self.checkpoint, before_request=self.journal.before_request,
                               capture=self.journal.capture, transport=transport,
                               identity=identity, attestation_mode=attest_mode,
                                    attest_software=self._attest_software(),
                                    attestation_force=self._attest_force(),
                                    completion_delay=self._completion_delay(),
                                    debug_raw=self._debug_raw(),
                                    minimal_headers=self._minimal_headers(),
                               # 这个值同时也是 tigon 转发（/forward）的目标地址。
                               # 之前只在 attest_mode=="module" 时才填，导致：
                               #   /device 走批次绑定的模块（如 18082）取身份，
                               #   /forward 却因 endpoint=None 回退默认 18081 发请求，
                               # 身份与链路可能不是同一台设备；是否导致服务端拒绝尚未证实。
                               # 现在无论 attest_mode 如何，都用当前绑定的模块地址。
                               attestation_url=_module_endpoint(),
                               har=har_recorder,
                               send_region=region is not None,
                               ua_profile=self.extra.get("muse_ua_profile"))
        self.log(f"Muse 传输={transport} attestation={attest_mode} device_id={device_id}")
        if transport == "tigon":
            self.log(f"Muse Tigon 传输：device_id 使用 App 实际值 {device_id}")
        self.client = client
        account = None
        try:
            self.publish("start")
            client.start()
            self.publish("send_otp")
            client.send_otp(address, region)
            self.publish("awaiting_otp", execution="waiting_input" if manual else "running")
            self.log(f"Muse App 等待验证码：{address}，流程 {self.journal.waterfall_id}")
            if manual:
                code = app_interaction.wait(self.task_id, self.journal.id,
                    {"kind": "otp", "email": address}, self.checkpoint,
                    self.platform.get_mailbox_otp_timeout(default=180))
            else:
                code = self.platform.mailbox.wait_for_code(mailbox_account,
                    timeout=self.platform.get_mailbox_otp_timeout(), before_ids=before_ids,
                    code_pattern=r"(?<!\d)(\d{6})(?!\d)")
            self.publish("confirm_otp", execution="running")
            try:
                client.confirm_otp(code)
            finally:
                # 即使抛 unsupported_challenge，也要把 challenge 形状留在证据里。
                diagnostic = getattr(client, "confirm_otp_diagnostic", None)
                if diagnostic:
                    self.public["confirm_otp_diagnostic"] = diagnostic
            code = ""
            terms = client.terms_for_confirmation()
            version = terms.get("content_version")
            if not isinstance(version, str) or not version:
                raise NonRetryableRegisterError("服务端未返回可确认的条款版本")
            confirmation_id = str(uuid4()) if terms.get("presentation") == "itemized_consent_screen" else None
            if self._auto_terms():
                # 自动注册：按服务端下发的当前版本与必选项构造接受值，代替人工点击。
                # 仍然走同一套 validate_confirmation 与证据落盘，不是绕过校验。
                self.publish("awaiting_terms", execution="running")
                accepted = self._auto_terms_value(terms, confirmation_id)
                self.public["terms_source"] = "auto"
            else:
                self.publish("awaiting_terms", execution="waiting_input")
                accepted = app_interaction.wait(self.task_id, self.journal.id,
                    {"kind": "terms", "version": version, "terms": terms,
                     **({"confirmation_id": confirmation_id} if confirmation_id else {})}, self.checkpoint, 300)
                self.public["terms_source"] = "manual"
            receipt = validate_confirmation(terms, accepted, confirmation_id)
            # Fail closed: durable consent evidence must exist before the one-shot completion request.
            try:
                self.journal.capture({"stage": "terms_confirmation", "terms": terms, "confirmation": receipt,
                                      "time_utc": datetime.now(timezone.utc).isoformat()})
            except Exception:
                client.capture_failed = True
                raise MuseAppError("awaiting_terms", "terms_evidence_unavailable") from None
            self.public["terms_confirmation"] = {"status": "accepted" if receipt["action"] == "accept" else "declined",
                "presentation": terms.get("presentation", "standard"),
                "item_count": len(receipt["accepted_items"]),
                "accepted_count": sum(receipt["accepted_items"])}
            if receipt["action"] == "decline":
                raise MuseAppError("awaiting_terms", "terms_declined")
            self.checkpoint()
            self.publish("register_completion", execution="running")
            credentials = client.complete(first_name=first, last_name=last, birthday=birthday,
                                          accepted_terms_version=accepted)
            self.public["profile_validation"].update(client.profile_validation)
            # 建号成功后才落盘完整资料（失败场景不写，避免敏感参数残留到结果里）
            birth_iso = birthday.isoformat() if hasattr(birthday, "isoformat") else str(birthday)
            self.public["muse_profile"] = {"first_name": first, "last_name": last,
                                           "birthdate": birth_iso}
            self.public["muse_first_name"] = first
            self.public["muse_last_name"] = last
            self.public["muse_birthdate"] = birth_iso
            self._sync_attestation_evidence(client)
            # 持久化建号身份：save_account / dbl_provision 必须用「注册时那套」设备身份
            # 加上 start 响应下发的 id_for_aymh，否则服务端返回 500 saveFailed。
            self.public["device_identity"] = deepcopy(identity) if identity else None
            self.public["id_for_aymh"] = getattr(client, "id_for_aymh", "") or ""
            self.public.update(client.registration_result)
            self.public.update(stage="credentials_received", result_code="created",
                               persistence="pending", http_status=next((event.get("http_status") for event in
                                   reversed(client.events) if event.get("stage") == "register_completion"), None),
                               abra_user_id=credentials["abra_user_id"],
                               frl_account_id=credentials["frl_account_id"],
                               server_account_id=credentials.get("account_id", ""))
            self.platform._muse_result = public_projection(self.public)
            account = Account(platform="muse", email=address, password="",
                user_id=credentials["abra_user_id"], region=region or "",
                status=AccountStatus.REGISTERED,
                extra={"muse_result": public_projection(self.public), "muse_attempt_id": self.journal.id})
            # 先保全凭证，随后才能做任何只读查询；账号公共字段从不存 token/cipher。
            self.journal.save(self.public, credentials=credentials)
            self.public["credentials"] = "stored"
            self.publish("credentials_received")
            self.finalize_mailbox(mailbox_account, "used")
            # The executor default is read-only; an explicit activation option
            # must not bypass stop/skip/expiry or the durable credential save.
            if self._want_activation():
                # Preserve credentials/account result before optional remote operations.
                self.publish("activation_status")
                self.public["activation"] = self._activate(client, first, credentials, last)
                self.publish("activated")
            observations = self.observe_access(client)
            self.public["access_observations"] = observations
            self.public["evidence_storage"] = "incomplete" if client.capture_failed else "saved"
            access = aggregate_access(observations)
            # 注册收尾就把「真实结束状态」写进去，字段名与前端读取的一致
            # （MuseAccounts.tsx 读 access.activation_state / activation_label）。
            from platforms.muse import account_state as _st
            snapshot = client.diagnostic_snapshot()
            self.public["activation_snapshot"] = snapshot["activation"]
            self.public["diagnostic_snapshot"] = snapshot
            access = {**snapshot["access"], "waitlist_device": access.get("waitlist_device", "unknown")}
            decision = _st.from_public(self.public)
            self.public["activation_verdict"] = decision
            final_state = decision["state"]
            _meta = _st.meta(final_state)
            access["activation_state"] = final_state
            access["activation_label"] = _meta.label
            access["reason"] = _meta.reason
            access["next_action"] = _meta.action
            access["repair"] = _meta.repair
            access["repair_steps"] = _st.plan(final_state)
            access["terminal"] = _st.is_terminal(final_state)
            access["checked_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
            self.public["access"] = access
            from .status_observation import apply_observations
            apply_observations(self.public, observations)
            # 三种服务端判定必须分开：年龄核验 / 候补 / 正常可用。
            if access["age_verification"] == "required":
                account.status = AccountStatus.AGE_VERIFICATION_REQUIRED
            elif access["waitlist"] == "joined":
                account.status = AccountStatus.WAITLISTED
            self.observe_final_exit()
            # result_code 必须反映真实结束状态，不能所有情况都叫 created
            if final_state == "FULLY_ACTIVATED":
                _code = "created_with_vm"
            elif final_state == "AGE_VERIFICATION":
                _code = "created_age_verification_required"
            elif final_state in ("DISCLOSURE_ToS", "WEARABLES_LINKING", "VM_PROVISIONING", "NAME_REQUIRED"):
                _code = "created_pending_activation"
            elif access["waitlist"] == "joined":
                _code = "created_waitlisted"
            else:
                _code = "created"
            self.publish("finished", execution="completed", result_code=_code,
                         activation_state=final_state,
                         activation_label=_meta.label)
            account.extra["muse_result"] = public_projection(self.public)
            self.log("Muse App 已确认开户；准入与年龄状态请查看独立结果")
            return account
        except Exception as exc:
            # 失败路径同样记录证明取证，否则 403 时无从判断是否发过证明。
            self._sync_attestation_evidence(client)
            self.public["user_agent_observations"] = deepcopy(client.user_agent_observations)
            self.public["profile_validation"].update(client.profile_validation)
            if "exit_observations" not in self.public and any(
                    event.get("stage") == "register_completion" for event in client.events):
                self.observe_final_exit(interrupted=isinstance(exc, (TaskInterruption, ProxySessionExpiredError)))
            if not any(event.get("stage") == "send_otp" for event in client.events):
                self.release_unsubmitted_mailbox(mailbox_account, specified=bool(email))
            execution = ("stopped" if isinstance(exc, StopTaskRequested) else
                         "skipped" if isinstance(exc, SkipCurrentAttemptRequested) else "failed")
            if account is not None:
                self.public.update(execution=execution, result_code="post_creation_interrupted" if
                    isinstance(exc, (TaskInterruption, ProxySessionExpiredError)) else "local_post_success",
                    persistence="recovery_only", access_observations=deepcopy(
                        client.registration_result.get("access_observations", [])))
                self.public["evidence_storage"] = "incomplete" if client.capture_failed else "saved"
                self.public["error"] = {"stage": self.public.get("stage"),
                    "http_status": getattr(exc, "status", None), "server_type": getattr(exc, "server_type", None),
                    "message": type(exc).__name__}
                self.public["access"] = aggregate_access(self.public["access_observations"])
                self.public = normalize_result(self.public)
                account.extra["muse_result"] = public_projection(self.public)
                self.platform._muse_result = public_projection(self.public)
                try:
                    self.journal.save(self.public)
                except Exception:
                    self.log("Muse已开户，结果收尾保存失败；原提交锁保留")
                # 原始响应若已保全，持久账号失败后可从 attempt 恢复，无需再开户。
                raise LocalPostSuccessError("Muse 已开户，本地保存未完成，请恢复原结果", account=account,
                                            stage="app_result_persist", detail={"execution": execution}) from None
            unknown = client.state in ("completion_submitted", "completion_unknown") or isinstance(exc, OfficialResultUnknownError)
            stage = getattr(exc, "stage", "") or self.public.get("stage", "unknown")
            status = getattr(exc, "status", None) or next((event.get("http_status") for event in
                reversed(client.events) if event.get("stage") == stage), None)
            self.public.update(registration="unknown" if unknown else "rejected" if
                               stage == "register_completion" and status is not None and status >= 400 else "in_progress",
                               execution=execution,
                               stage=stage, result_code=getattr(exc, "result_code", "") or type(exc).__name__,
                               http_status=status,
                               error={"stage": stage, "http_status": status,
                                      "server_type": getattr(exc, "server_type", None),
                                      "message": public_error_message(getattr(exc, "server_type", None),
                                          unknown=unknown, requirements=getattr(exc, "required_interactions", ()),
                                          result_code=getattr(exc, "result_code", None))},
                               evidence_storage="incomplete" if client.capture_failed else "saved")
            if getattr(exc, "required_interactions", None):
                self.public["required_interactions"] = list(exc.required_interactions)
                self.public["interaction_requirements"] = deepcopy(getattr(exc, "interaction_details", []))
            self.public = normalize_result(self.public)
            self.platform._muse_result = public_projection(self.public)
            try:
                self.journal.save(self.public)
            except Exception:
                self.log("Muse 本地结果保存失败；提交锁仍保留，请勿重开")
            if unknown and not isinstance(exc, OfficialResultUnknownError):
                raise OfficialResultUnknownError("开户结果未知，请核对原尝试，不自动重试", stage=stage, email=address) from None
            raise
        finally:
            client.close()
