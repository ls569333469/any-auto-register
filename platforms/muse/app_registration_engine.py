"""二代单账号 App 协议入口。每次尝试只提交一次，不回退浏览器。"""
from platforms.muse.module_endpoint import module_base_url as _module_endpoint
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
from .registration_engine import validate_profile
from .app_contract import public_error_message
from .app_transport import USER_AGENT, build_device_identity, validate_transport
from .app_terms import validate_confirmation


def _int_option(value, default: int) -> int:
    """把配置里可能是字符串的整数选项安全转成 int（批量测试参数用）。"""
    try:
        parsed = int(str(value).strip())
    except (TypeError, ValueError):
        return default
    return parsed


def protocol_enabled():
    return config_store.get("muse_app_protocol_enabled", False) in (True, "true", "1")



def probe_device_exit(timeout: int = 30) -> dict:
    """通过设备内模块探测**App 实际出网**的 IP 与国家。

    为什么需要它：tigon 模式下 App 自己发请求，走的是设备网络栈
    （可能挂着 VPN/代理），与我们代码里用的 Shifter HTTP 代理完全是两条链路。
    之前用 shifter 探测来定 region，导致「设备走美国、region 却报 JP」的自相矛盾。

    返回 {"ip","country","checked_at","source"}，失败返回 {}。
    """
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
        self.platform._muse_result = deepcopy(self.public)
        self.journal.save(self.public)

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
        observations = [{"phase": "before_registration", "outcome": "observed",
                         **{key: initial.get(key) for key in ("ip", "country", "checked_at", "source")}}]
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
            ip = str(ipaddress.ip_address(check.get("ip") or ""))
            country = str(check.get("country") or "").strip().upper()
            if not re.fullmatch(r"[A-Z]{2}", country):
                final.update(outcome="failed", reason="invalid_probe_result")
                return
            final.update(outcome="observed", ip=ip, country=country,
                         checked_at=check.get("checked_at") or final["checked_at"], source="same_proxy_final_probe")
            initial_ip = str(ipaddress.ip_address(initial.get("ip") or ""))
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
            observations = deepcopy(client.registration_result.get("access_observations", []))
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
        return deepcopy(client.registration_result.get("access_observations", []))

    FIRST_NAMES = ("Aiden", "Caleb", "Dylan", "Ethan", "Grace", "Hazel", "Iris", "Jonah",
                   "Kira", "Leo", "Maya", "Nora", "Owen", "Piper", "Quinn", "Rhea",
                   "Silas", "Tara", "Uma", "Vera", "Wyatt", "Xenia", "Yara", "Zane")
    LAST_NAMES = ("Adams", "Bennett", "Carter", "Dalton", "Ellis", "Foster", "Garcia",
                  "Hayes", "Ingram", "Jensen", "Keller", "Lawson", "Mercer", "Nolan",
                  "Osborne", "Parker", "Quinlan", "Reeves", "Sutton", "Turner", "Vance",
                  "Whitaker", "Yates", "Zimmer")

    def _auto_profile(self) -> bool:
        """是否每账号自动生成姓名与生日（默认开启）。

        显式设置 muse_auto_profile=0 时改用任务里填写的固定资料。
        """
        value = self.extra.get("muse_auto_profile", True)
        if isinstance(value, str):
            return value.strip().lower() in ("1", "true", "yes", "on")
        return bool(value)

    def _generate_profile(self):
        """生成一套满足「满 18 岁、年份 2000 以前」的随机资料。

        规则来自实测约束：生日必须有效、必须成年、年份早于 2000。
        """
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
        """开户后激活：只做「影响账号状态」的必要步骤。

        真实 App 在 register_completion 之后还会调用 /hatch/accept_tos、
        /hatch/waitlist/join、/hatch/viewer/name 等；其中
        - accept_tos 决定 is_tos_accepted / 激活能否完成（必要）
        - viewer/name 只是助手命名引导（可选，默认不做）
        - waitlist/join 与放量排队有关（可选，默认不做）
        每一步的原始结果都记录下来，便于以后按证据调整顺序。
        """
        record: dict = {"steps": []}
        try:
            terms = (client.read_terms_status() or {}).get("snapshot") or {}
        except (TaskInterruption, ProxySessionExpiredError):
            raise
        except Exception:  # noqa: BLE001
            terms = {}
        version = (terms.get("disclosure_version")
                   or (client.registration_result.get("tos") or {}).get("content_version") or "")
        if not version:
            # read_terms_status 的快照可能没有 disclosure_version（实测导致整条激活被跳过），
            # 这里直接 GET /hatch/tos_status 取一次，拿到 HATCH_ROW_v0 之类的版本号。
            try:
                probe_status, probe_body = client.raw_get("/hatch/tos_status")
                if isinstance(probe_body, dict):
                    version = probe_body.get("disclosure_version") or ""
                    record["tos_probe"] = {"status": probe_status, "version": version,
                                           "accepted": probe_body.get("has_accepted_tos")}
            except (TaskInterruption, ProxySessionExpiredError):
                raise
            except Exception:  # noqa: BLE001
                pass
        if not version:
            record["skipped"] = "no_disclosure_version"
            return record

        # AcceptTosRequestJson 只有两个必填字段：disclosure_version + disclosure_text。
        # disclosure_text 必须原样回传 /hatch/tos_status 返回的正文（客户端不做任何加工）。
        text = terms.get("disclosure_text") or ""
        if not text:
            try:
                _, probe = client.raw_get("/hatch/tos_status")
                if isinstance(probe, dict):
                    text = probe.get("disclosure_text") or ""
                    record.setdefault("tos_probe", {})["text_length"] = len(text)
            except (TaskInterruption, ProxySessionExpiredError):
                raise
            except Exception:  # noqa: BLE001
                pass

        accepted = False
        candidates = []
        if text:
            candidates.append({"disclosure_version": version, "disclosure_text": text})
        candidates.extend([
            {"disclosure_version": version},
            {"disclosure_version": version, "disclosure_entity": ""},
        ])
        for payload in candidates:
            status, body = client.raw_post("/hatch/accept_tos", payload)
            record["steps"].append({"step": "accept_tos",
                                    "payload_fields": sorted(payload),
                                    "payload_values": {k: (str(v)[:40] if k != "disclosure_text" else f"len={len(str(v))}")
                                                       for k, v in payload.items()},
                                    "status": status,
                                    "body": json.dumps(body, ensure_ascii=False)[:300]})
            if 200 <= status < 300:
                accepted = True
                record["used_fields"] = sorted(payload)
                break
        record["accepted"] = accepted

        # 复核：真正决定 DISCLOSURE_ToS 的是 tos_status.has_accepted_tos，不是接口 200。
        try:
            _, reread = client.raw_get("/hatch/tos_status")
            if isinstance(reread, dict):
                record["after_accept"] = {"has_accepted_tos": reread.get("has_accepted_tos"),
                                          "disclosure_version": reread.get("disclosure_version")}
        except (TaskInterruption, ProxySessionExpiredError):
            raise
        except Exception:  # noqa: BLE001
            pass

        # 接受条款后，App 还会加入候补队列（设备级），否则激活不会推进。
        if accepted:
            status, body = client.raw_post("/hatch/waitlist/join", {})
            record["steps"].append({"step": "waitlist_join", "status": status,
                                    "body": json.dumps(body, ensure_ascii=False)[:200]})

        # 真实 App 在开户后立即执行的两步，参数形如
        # {"frl_access_token": ..., "aymh_device_id": <start 响应的 id_for_aymh>}。
        frl = (credentials or {}).get("frl_access_token") or ""
        aymh = getattr(client, "id_for_aymh", "") or ""
        if frl and aymh:
            for step in ("save_account", "dbl_provision"):
                status, body = client.raw_post("/hatch/auth/" + step,
                                               {"frl_access_token": frl,
                                                "aymh_device_id": aymh})
                record["steps"].append({"step": step, "status": status,
                                        "body": json.dumps(body, ensure_ascii=False)[:200]})

        if self._want_name():
            # 实测形状必须是 {first_name, last_name}：其它形状返回 400 JSON Schema 错误，
            # 而 {first_name, last_name} 返回 204。这里保持与真机一致的两字段。
            for payload in ({"first_name": first, "last_name": last},
                            {"first_name": first, "last_name": "Sato"}):
                status, body = client.raw_post("/hatch/viewer/name", payload)
                record["steps"].append({"step": "viewer_name", "payload_fields": sorted(payload),
                                        "status": status,
                                        "server": (body.get("type") or body.get("detail") or "")[:80]
                                        if isinstance(body, dict) else str(body)[:80]})
                if 200 <= status < 300:
                    break

        # 回读必须分两个作用域：实测 abra token 与 start 会话 token 看到的
        # waitlist / hatch 并不一致（会话作用域才带 installation 级 waitlist）。
        keys = ("terms", "activation", "vm", "hatch_access")
        try:
            activation = (client.read_activation_status() or {}).get("snapshot") or {}
            record["after_abra"] = {k: activation.get(k) for k in keys}
        except (TaskInterruption, ProxySessionExpiredError):
            raise
        except Exception:  # noqa: BLE001
            record["after_abra"] = {}
        try:
            query = {"device_id": client.context.fields().get("device_id")}
            status, body = client.raw_get("/hatch/activation_statuses", params=query)
            record["after_session"] = {
                "status": status,
                "waitlist_status": body.get("waitlist_status") if isinstance(body, dict) else None,
                "is_tos_accepted": body.get("is_tos_accepted") if isinstance(body, dict) else None,
                "has_hatch_access": body.get("has_hatch_access") if isinstance(body, dict) else None,
                "has_provisioned_vm": body.get("has_provisioned_vm") if isinstance(body, dict) else None,
                "has_completed_activation": body.get("has_completed_activation")
                if isinstance(body, dict) else None,
            }
            # 全字段快照：判定真正依赖的 12 个字段分散在 26 个键里，必须整包留下
            if isinstance(body, dict):
                self.public["activation_snapshot"] = body
        except (TaskInterruption, ProxySessionExpiredError):
            raise
        except Exception:  # noqa: BLE001
            record["after_session"] = {}
        # 条款二次补偿：实测 accept_tos 是否记账受年龄/CCV 状态前置控制。
        # 建号瞬间若处于 AGE_VERIFICATION 分支，accept 会「200 success 但不落库」；
        # 收尾阶段状态往往已推进，此时再试一次即可记账（实测 5/5 由 false → true）。
        try:
            _, tos_now = client.raw_get("/hatch/tos_status")
            if isinstance(tos_now, dict) and tos_now.get("has_accepted_tos") is False:
                text_now = tos_now.get("disclosure_text") or ""
                version_now = tos_now.get("disclosure_version") or ""
                if text_now and version_now:
                    status, body = client.raw_post("/hatch/accept_tos",
                                                   {"disclosure_version": version_now,
                                                    "disclosure_text": text_now})
                    _, tos_after = client.raw_get("/hatch/tos_status")
                    record["tos_reconcile"] = {
                        "status": status,
                        "body": json.dumps(body, ensure_ascii=False)[:120],
                        "accepted_after": (tos_after or {}).get("has_accepted_tos"),
                    }
                    if isinstance(tos_after, dict):
                        record["after_accept"] = {
                            "has_accepted_tos": tos_after.get("has_accepted_tos"),
                            "disclosure_version": tos_after.get("disclosure_version"),
                        }
        except (TaskInterruption, ProxySessionExpiredError):
            raise
        except Exception:  # noqa: BLE001
            record["tos_reconcile"] = {"error": "exception"}

        # 穿戴关联：实测 POST /hatch/wearables/link（空 body）→ 201，
        # 随后 activation_statuses.hatch_wearables_linked 由 false 变 true（5/5）。
        # 不做这步，客户端状态机会停在 WEARABLES_LINKING。
        try:
            status, body = client.raw_post("/hatch/wearables/link", {})
            record["wearables_linked"] = {"status": status,
                                          "body": json.dumps(body, ensure_ascii=False)[:120]}
        except (TaskInterruption, ProxySessionExpiredError):
            raise
        except Exception:  # noqa: BLE001
            record["wearables_linked"] = {"error": "exception"}

        # VM 交付：实测 POST /hatch/lease_vm {"hatchling_vm_type": 0} → 200 并下发
        # vm_list（vm_ws_url / vm_name / vm_auth_token）；type=2 会返回"没有访问权限"。
        try:
            status, body = client.raw_post("/hatch/lease_vm", {"hatchling_vm_type": 0})
            vms = body.get("vm_list") if isinstance(body, dict) else None
            first_vm = vms[0] if isinstance(vms, list) and vms else {}
            record["lease_vm"] = {
                "status": status,
                "vm_count": len(vms) if isinstance(vms, list) else 0,
                "vm_ws_url": (first_vm.get("vm_ws_url") or "")[:80],
                "vm_name": first_vm.get("vm_name") or "",
                "token_head": (first_vm.get("vm_auth_token") or "")[:16],
                "error": (body.get("error_title") if isinstance(body, dict) else "") or "",
            }
            if first_vm:
                self.public["vm"] = {"vm_ws_url": first_vm.get("vm_ws_url", ""),
                                     "vm_name": first_vm.get("vm_name", "")}
        except (TaskInterruption, ProxySessionExpiredError):
            raise
        except Exception:  # noqa: BLE001
            record["lease_vm"] = {"error": "exception"}

        record["after"] = record.get("after_abra") or {}
        return record

    def _want_activation(self) -> bool:
        """仅在显式开启时执行远端变更；缺省保持只读收尾。"""
        value = self.extra.get("muse_activate", False)
        if isinstance(value, str):
            return value.strip().lower() in ("1", "true", "yes", "on")
        return bool(value)

    def _want_name(self) -> bool:
        value = self.extra.get("muse_set_assistant_name", False)
        if isinstance(value, str):
            return value.strip().lower() in ("1", "true", "yes", "on")
        return bool(value)

    def _auto_terms(self) -> bool:
        """是否自动确认条款。

        默认开启（自动注册）；显式设置 muse_auto_terms=0 可回到人工确认。
        """
        value = self.extra.get("muse_auto_terms", True)
        if isinstance(value, str):
            return value.strip().lower() in ("1", "true", "yes", "on")
        return bool(value)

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
        """决定 attestation 来源。

        local  = 本机纯 Python 生成（零安卓依赖，服务器部署主路径）
        module = 交给设备内模块生成（tigon 排障时用）

        默认 local：tigon 已经由设备内 App 发出请求，证明本身不需要再从设备取。
        """
        mode = str(self.extra.get("muse_attest_mode") or "").strip().lower()
        if mode in ("local", "module"):
            return mode
        return "local"

    def _tigon_headers(self, device_id, user_agent):
        """取回 App 自己的设备头，使 start 的 id_for_aymh 与 App 一致。

        模块的 /device 会返回 App 真实注入的六个头；取不到时退化为空字典，
        请求照常发出（转发层仍会再注入一次）。
        """
        from .app_transport import TigonTransport
        url = (self.extra.get("muse_attest_provider_url")
               or _module_endpoint())
        host, _, port_text = url.rpartition(":")
        host = host.replace("http://", "").replace("https://", "") or "127.0.0.1"
        try:
            port = int(port_text)
        except ValueError:
            port = 18081
        headers = dict(TigonTransport({}, port=port, host=host).device_headers() or {})
        headers["User-Agent"] = user_agent or headers.get("User-Agent") or USER_AGENT
        headers["X-FB-Device-ID"] = headers.get("X-FB-Device-ID") or device_id
        return headers

    def _tigon_identity(self):
        """Ask the in-app module for the identity the App itself uses.

        The registration body carries device_id and the app also sends
        X-FB-Device-ID. When they disagree the server refuses account creation
        outright, so tigon transport must reuse the app's value rather than a
        locally generated one. The app's User-Agent comes back with it and is
        reported in client_context instead of the synthetic Python one.
        """
        from .app_transport import TigonTransport
        url = (self.extra.get("muse_attest_provider_url")
               or _module_endpoint())
        host, _, port_text = url.rpartition(":")
        host = host.replace("http://", "").replace("https://", "") or "127.0.0.1"
        try:
            port = int(port_text)
        except ValueError:
            port = 18081
        probe = TigonTransport({}, port=port, host=host)
        try:
            device_id = probe.device_identity()
        except Exception as exc:
            raise NonRetryableRegisterError(
                "Muse Tigon 模块未就绪，无法取得 App 设备标识") from exc
        self.public.update(muse_device_source="app")
        return device_id, probe.app_user_agent

    def run(self, email=None):
        module_override = str(self.extra.get("muse_module_url") or "").strip()
        if module_override:
            # 任务级设备绑定：本线程内所有模块调用都走这台设备，
            # 从而一个后端进程可同时驱动多台设备（互不干扰）。
            from platforms.muse.module_endpoint import use_module

            with use_module(module_override):
                return self._run_inner(email)
        return self._run_inner(email)

    def _run_inner(self, email=None):
        if not protocol_enabled():
            raise NonRetryableRegisterError("Muse App 协议开关未开启")
        if not self.task_id:
            raise NonRetryableRegisterError("App 协议需要二代任务上下文")
        auto_profile_used = False
        if self._auto_profile():
            # 每个账号一套独立姓名与生日：同名同生日连跑是最明显的自动化特征。
            first, last, birthday = self._generate_profile()
            auto_profile_used = True
        else:
            first, last, birthday = validate_profile(self.extra)
            auto_profile_used = False
        transport = validate_transport(self.extra.get("muse_transport", "tigon"), self.platform.config.proxy)
        if not self.platform.config.proxy and transport != "tigon":
            raise NonRetryableRegisterError("App 协议需要显式代理，未配置时不申请邮箱或回退直连")
        exit_evidence = getattr(self.platform, "_registration_exit", None)
        if transport == "tigon" and not self.extra.get("muse_skip_device_exit_probe"):
            # tigon 由设备内 App 发请求，必须用设备真实出口判定 region，
            # 否则 region 与实际 IP 国家不一致会被判异常。
            # 单测环境通过 muse_skip_device_exit_probe 跳过（否则会连真实设备）。
            device_exit = probe_device_exit()
            if device_exit:
                exit_evidence = device_exit
        region = registration_region(exit_evidence)
        storage_preflight()
        # tigon 依赖设备内模块。必须在领取邮箱之前就确认模块可达，
        # 否则模块离线会白白消耗一个邮箱，报错还落在开户阶段难以定位。
        tigon_identity = None
        if transport == "tigon":
            # tigon 是硬性要求：模块掉线时自动拉起 MuMu / App / forward，
            # 而不是直接失败——否则每次掉线都要人工恢复。
            from .tigon_bootstrap import ensure_ready

            try:
                bootstrap = ensure_ready(log=self.log)
                self.public["tigon_bootstrap"] = bootstrap.get("actions")
            except Exception as exc:  # noqa: BLE001
                raise NonRetryableRegisterError(
                    f"Muse Tigon 模块不可用：{exc}") from None
            try:
                tigon_identity = self._tigon_identity()
            except NonRetryableRegisterError:
                raise NonRetryableRegisterError(
                    "Muse Tigon 模块未就绪：MuMu 已拉起但模块仍无响应，"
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
                       "task_id": self.task_id, "attempt_id": self.journal.id,
                       "device_id": self.journal.device_id, "waterfall_id": self.journal.waterfall_id,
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
        if transport == "native":
            identity = build_device_identity(device_id)
        # 回报必须如实：native 用注入的 App UA；tigon 用模块回报的真实 UA。
        native = transport == "tigon"
        effective_user_agent = (identity or {}).get("User-Agent") if identity else (
            app_user_agent if native and app_user_agent else USER_AGENT)
        self.public["client_context"] = {
            "runtime": "python_in_app_forwarder" if native else "python",
            "transport": transport,
            "attestation_mode": attest_mode,
            "user_agent": effective_user_agent,
            "installation_scope": "device_app" if native else "local_client",
            "native_tigon": native,
            "android_device_signals": True,
            "identity_injected": identity is not None,
            "supported_interactions": ["otp", "terms", "attestation_request"],
        }
        self.public["client_context"]["proxy_policy"] = "pinned_for_flow"
        self.public.update(send_otp_region=region, registration_exit=deepcopy(exit_evidence))
        # HAR 记录：每一步请求落盘，便于与 MuMu 手工操作逐参数对比
        har_recorder = None
        try:
            from .har import HarRecorder
            har_dir = self.extra.get("muse_har_dir") or str(
                __import__("pathlib").Path(__file__).resolve().parents[2] / "outputs" / "har")
            override = {}
            if transport == "tigon":
                try:
                    import requests as _rq

                    from platforms.muse.module_endpoint import module_base_url as _module_url

                    # 必须用当前线程绑定的设备地址（批次可指定），
                    # 否则多设备并行时所有任务都会读同一台设备的身份。
                    dev = _rq.get(f"{_module_url()}/device", timeout=8,
                                  proxies={"http": None, "https": None}).json()
                    override = dict(dev.get("headers") or {})
                    if dev.get("user_agent"):
                        override["User-Agent"] = dev["user_agent"]
                        override["X-FB-Device-ID"] = dev.get("device_id", "")
                except Exception:  # noqa: BLE001
                    override = {}
            har_recorder = HarRecorder(har_dir, f"{self.journal.waterfall_id}-{address}",
                                       override_headers=override)
        except Exception:  # noqa: BLE001
            har_recorder = None
        client = MuseAppClient(proxy_url=self.platform.config.proxy,
                               context=AppContext(device_id, self.journal.waterfall_id),
                               checkpoint=self.checkpoint, before_request=self.journal.before_request,
                               capture=self.journal.capture, transport=transport,
                               identity=identity, attestation_mode=attest_mode,
                               # 这个值同时也是 tigon 转发（/forward）的目标地址。
                               # 之前只在 attest_mode=="module" 时才填，导致：
                               #   /device 走批次绑定的模块（如 18082）取身份，
                               #   /forward 却因 endpoint=None 回退默认 18081 发请求，
                               # 身份与链路不是同一台设备 → 服务端 registrationBlocked。
                               # 现在无论 attest_mode 如何，都用当前绑定的模块地址。
                               attestation_url=(self.extra.get("muse_attest_provider_url")
                                                or _module_url()),
                               har=har_recorder,
                               send_region=bool(self.extra.get("muse_send_region", True)),
                               ua_profile=self.extra.get("muse_ua_profile"),
                               os_age_range=bool(self.extra.get("muse_os_age_range", True)))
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
            client.confirm_otp(code)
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
            # 如实记录证明的 challenge 由谁产生：server 表示用了下发值，client 表示自造。
            self.public["attestation_challenge_source"] = getattr(client, "challenge_source", None)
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
            self.platform._muse_result = deepcopy(self.public)
            account = Account(platform="muse", email=address, password="",
                user_id=credentials["abra_user_id"], region=region,
                status=AccountStatus.REGISTERED,
                extra={"muse_result": deepcopy(self.public), "muse_attempt_id": self.journal.id})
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
            account.extra["muse_result"] = deepcopy(self.public)
            self.log("Muse App 已确认开户；准入与年龄状态请查看独立结果")
            return account
        except Exception as exc:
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
                account.extra["muse_result"] = deepcopy(self.public)
                self.platform._muse_result = deepcopy(self.public)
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
            self.platform._muse_result = deepcopy(self.public)
            try:
                self.journal.save(self.public)
            except Exception:
                self.log("Muse 本地结果保存失败；提交锁仍保留，请勿重开")
            if unknown and not isinstance(exc, OfficialResultUnknownError):
                raise OfficialResultUnknownError("开户结果未知，请核对原尝试，不自动重试", stage=stage, email=address) from None
            raise
        finally:
            client.close()
