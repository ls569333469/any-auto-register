"""Muse 本地批量自动注册：参数全可自定义的调度核心。

参数分两层：
1) 批次层（本模块自己的调度参数）：数量、并发、间隔、超时、重试、失败上限、冷却、启动延迟、代理
2) 引擎层（每个账号的注册行为）：传输、attestation、OTP 模式、自动资料、出生年份范围、
   自动条款、自动激活、助手命名、attestation 服务地址
两层参数都会通过 `PARAM_SCHEMA` 暴露给前端，前端据此动态渲染表单。

提交仍走既有 `POST /api/tasks/register`（该接口每次只接受 1 单），
批量的“多单”由本模块的 worker 循环发起，不改公共任务层语义。
"""
from __future__ import annotations
from platforms.muse.module_endpoint import module_base_url, use_module

import csv
import json
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import requests
from sqlmodel import Session, SQLModel, Field, select

from core import db
from core.config_store import config_store
from core.db import MuseAttempt
from platforms.muse import app_storage

PROJECT = Path(__file__).resolve().parents[2]
OUTPUT_DIR = PROJECT / "outputs"
API = "http://127.0.0.1:8000"
BASE = "https://hatch-api.meta.ai"

BATCH_FIELDS = [
    "seq", "time", "task_id", "task_status", "email", "name", "age_years",
    "device_id", "age_state", "age_methods", "tos_accepted", "waitlist",
    "hatch", "vm", "completed_assistant", "note",
]



# 关闭自动资料时的兜底姓名池（与引擎同一风格：西文名 + 日本姓）
_FALLBACK_FIRST = ("Aiden", "Caleb", "Dylan", "Ethan", "Grace", "Hazel", "Iris",
                   "Jonah", "Kira", "Leo", "Maya", "Nora", "Owen", "Quinn",
                   "Ruby", "Silas", "Tara", "Wyatt")
_FALLBACK_LAST = ("Sato", "Tanaka", "Suzuki", "Kobayashi", "Nakamura",
                  "Yamamoto", "Ito", "Watanabe", "Hayashi", "Mori")

def _no_proxy() -> dict:
    return {"http": None, "https": None}


class MuseBatch(SQLModel, table=True):
    """批量注册计划与进度（参数整体存 JSON，便于持续加参数）。"""

    __tablename__ = "muse_batches"

    id: int | None = Field(default=None, primary_key=True)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    state: str = "pending"
    params_json: str = "{}"
    submitted: int = 0
    completed: int = 0
    success: int = 0
    gated: int = 0
    failed: int = 0
    stop_requested: bool = False
    last_error: str = ""
    csv_path: str = ""


DEFAULT_PARAMS = {
    # ---- 批次层 ----
    "count": 3,
    "concurrency": 1,
    "interval_seconds": 60,
    "timeout_seconds": 600,
    "retry_times": 0,
    "max_failures": 200,
    "stop_on_age_gate": False,
    "require_open_window": False,
    "window_probe_interval_seconds": 30,   # 窗口关闭时多久探一次
    "max_gate_retries": 15,                # 连续命中多少次才判定整批失败（docs/57：超过 15 易诱发升级）
    # 建号阶段被拒（registrationBlocked）= 风控升级信号，必须立即停
    "stop_on_registration_blocked": True,
    "blocked_cooldown_seconds": 3600,
    "muse_module_url": "",                # 该批次使用的 App 模块地址（空=全局默认）                # 连续命中多少次才判定整批失败
    "cooldown_after_gate_seconds": 120,
    "start_delay_seconds": 0,
    "proxy": "",
    "muse_send_region": 1,
    # ---- 引擎层 ----
    "transport": "tigon",
    "attest_mode": "local",
    # 留空 = 运行时按「线程绑定的设备地址」决定；填死会破坏多设备并行
    "attest_provider_url": "",
    "otp_mode": "auto",
    "auto_profile": True,
    "birth_year_min": 1988,
    "birth_year_max": 1999,
    "auto_terms": True,
    "activate": True,
    "set_assistant_name": True,
}

# 前端渲染用：分组 + 类型 + 默认值 + 取值范围 + 说明

# 运行预设：一键套用参数组合（用户仍可覆盖任意单项）
PRESETS = {
    "fast": {
        "label": "极速（吞吐优先，命中核验概率上升）",
        "values": {
            "interval_seconds": 60,
            "concurrency": 2,
            "stop_on_age_gate": False,
            "max_failures": 20,
        },
    },
    "balanced": {
        "label": "均衡（默认）",
        "values": {
            "interval_seconds": 60,
            "concurrency": 1,
            "stop_on_age_gate": False,
            "max_failures": 200,
        },
    },
    "safe": {
        "label": "稳妥（docs/16 实测最稳区间）",
        "values": {
            "interval_seconds": 60,
            "concurrency": 1,
            "stop_on_age_gate": False,
            "max_failures": 6,
        },
    },
}

PARAM_SCHEMA = [
    # 批次
    {"key": "count", "group": "批次", "label": "注册数量", "type": "int",
     "min": 1, "max": 200, "help": "本批次要成功的数量"},
    {"key": "concurrency", "group": "批次", "label": "并发数", "type": "int",
     "min": 1, "max": 8, "help": "Muse App 单实例建议 1；>1 会争抢 tigon 连接"},
    {"key": "interval_seconds", "group": "节奏", "label": "提交间隔（秒）", "type": "int",
     "min": 60, "max": 86400,
     "help": "任意两次提交的最小间隔，下限 60 秒（禁止 0）；docs/16 实测 600 秒最稳"},
    {"key": "timeout_seconds", "group": "节奏", "label": "单任务超时（秒）", "type": "int",
     "min": 120, "max": 3600, "help": "等待单任务结束的上限"},
    {"key": "start_delay_seconds", "group": "节奏", "label": "批次启动延迟（秒）", "type": "int",
     "min": 0, "max": 3600, "help": "创建后等待多久再提交第一单"},
    {"key": "retry_times", "group": "节奏", "label": "任务内重试次数", "type": "int",
     "min": 0, "max": 5, "help": "Muse App 首版建议 0"},
    {"key": "max_failures", "group": "节奏", "label": "连续失败上限", "type": "int",
     "min": 1, "max": 100, "help": "连续失败达到即停批"},
    {"key": "muse_module_url", "group": "设备", "label": "模块地址（留空用全局）",
     "type": "str", "help": "例如 http://127.0.0.1:18082；不同批次填不同地址即可多设备并行"},
    {"key": "stop_on_age_gate", "group": "策略", "label": "命中年龄核验即停", "type": "bool",
     "help": "对齐 docs/16 §16.4，命中就停批"},
    {"key": "cooldown_after_gate_seconds", "group": "策略", "label": "命中后冷却（秒）", "type": "int",
     "min": 0, "max": 86400, "help": "命中核验后空置多久再允许下一批"},
    {"key": "proxy", "group": "网络", "label": "代理（留空=用全局）", "type": "str",
     "help": "留空则使用配置里的 Shifter 代理"},
    # 引擎
    {"key": "transport", "group": "引擎", "label": "传输", "type": "enum",
     "options": ["tigon", "native"],
     "help": "tigon=设备内 App 发送（推荐）；native=本机发送，需显式代理、不依赖设备"},
    {"key": "attest_mode", "group": "引擎", "label": "Attestation", "type": "enum",
     "options": ["local", "module"], "help": "local=本机生成软件链；module=设备内服务"},
    {"key": "attest_provider_url", "group": "引擎", "label": "Attestation 服务地址", "type": "str",
     "help": "module 模式下使用，默认 127.0.0.1:18081"},
    {"key": "otp_mode", "group": "引擎", "label": "验证码方式", "type": "enum",
     "options": ["auto", "manual"], "help": "auto=自动从邮箱取码"},
    {"key": "auto_profile", "group": "资料", "label": "自动生成姓名/生日", "type": "bool",
     "help": "关闭后使用任务里填写的资料"},
    {"key": "birth_year_min", "group": "资料", "label": "出生年份下限", "type": "int",
     "min": 1900, "max": 2007, "help": "系统会强制成年"},
    {"key": "birth_year_max", "group": "资料", "label": "出生年份上限", "type": "int",
     "min": 1900, "max": 2007, "help": "默认 1999"},
    {"key": "auto_terms", "group": "资料", "label": "自动接受条款", "type": "bool",
     "help": "开户时的条款确认"},
    {"key": "activate", "group": "激活", "label": "注册后自动激活", "type": "bool",
     "help": "accept_tos → waitlist → save_account → dbl_provision"},
    {"key": "set_assistant_name", "group": "激活", "label": "设置助手名字", "type": "bool",
     "help": "调用 /hatch/viewer/name（形状 first_name+last_name）"},
]


def preset_meta() -> list[dict]:
    """给前端：预设按钮。"""
    return [{"key": key, "label": value["label"], "values": value["values"]}
            for key, value in PRESETS.items()]


def param_meta() -> list[dict]:
    """给前端：schema + 默认值合并输出。"""
    merged = []
    for item in PARAM_SCHEMA:
        entry = dict(item)
        entry["default"] = DEFAULT_PARAMS.get(item["key"])
        merged.append(entry)
    return merged


def _merge_params(raw: dict | None) -> dict:
    params = dict(DEFAULT_PARAMS)
    preset = str((raw or {}).get("preset") or "").strip().lower()
    if preset in PRESETS:
        params.update(PRESETS[preset]["values"])
    params.update(raw or {})
    for key in ("count", "concurrency", "interval_seconds", "timeout_seconds",
                "retry_times", "max_failures", "cooldown_after_gate_seconds",
                "start_delay_seconds", "birth_year_min", "birth_year_max"):
        try:
            params[key] = int(params[key])
        except (TypeError, ValueError):
            params[key] = DEFAULT_PARAMS[key]
    params["count"] = max(1, params["count"])
    params["concurrency"] = max(1, min(8, params["concurrency"]))
    params["interval_seconds"] = max(60, params["interval_seconds"])  # 硬下限：禁止 0 秒连打
    params["timeout_seconds"] = max(120, params["timeout_seconds"])
    for key in ("stop_on_age_gate", "auto_profile", "auto_terms", "activate",
                "set_assistant_name"):
        value = params[key]
        if isinstance(value, str):
            params[key] = value.strip().lower() in ("1", "true", "yes", "on")
        else:
            params[key] = bool(value)
    return params


def _task_payload(params: dict) -> dict:
    proxy = params.get("proxy") or config_store.get_all().get("shifter_proxy_url", "")
    extra = {
        "muse_transport": params["transport"],
        "muse_attest_mode": params["attest_mode"],
        "muse_attest_provider_url": params["attest_provider_url"],
        "muse_otp_mode": params["otp_mode"],
        # 是否按 APK 行为把 region 上送进 send_otp / register_completion
        "muse_send_region": params.get("muse_send_region", 0),
        "muse_ua_profile": params.get("muse_ua_profile"),
        "muse_auto_profile": params["auto_profile"],
        # 条款确认必须为真，否则 validate_profile 直接拒绝
        "muse_accept_terms": True,
        "muse_birth_year_min": params["birth_year_min"],
        "muse_birth_year_max": params["birth_year_max"],
        "muse_auto_terms": params["auto_terms"],
        "muse_activate": params["activate"],
        "muse_set_assistant_name": params["set_assistant_name"],
        # 任务级设备绑定：留空用全局；填端口即可让本批次独占那台设备
        "muse_module_url": str(params.get("muse_module_url") or "").strip(),
    }
    if not params["auto_profile"]:
        import secrets as _secrets
        from datetime import date as _date

        year = _secrets.randbelow(max(1, params["birth_year_max"] - params["birth_year_min"] + 1)) \
            + params["birth_year_min"]
        extra["muse_first_name"] = _secrets.choice(_FALLBACK_FIRST)
        extra["muse_last_name"] = _secrets.choice(_FALLBACK_LAST)
        extra["muse_birthdate"] = _date(year, _secrets.randbelow(12) + 1,
                                        _secrets.randbelow(28) + 1).isoformat()

    return {
        "platform": "muse",
        "executor_type": "protocol",
        "count": 1,
        "concurrency": 1,
        "register_retry_times": params["retry_times"],
        "proxy": proxy,
        "extra": extra,
    }


def _read_state(row) -> dict:
    credentials = app_storage.recoverable_credentials(row) or {}
    public = json.loads(row.public_json or "{}") if row.public_json else {}
    identity = public.get("device_identity") or {}
    device_id = public.get("device_id") or row.device_id or ""
    token = credentials.get("abra_access_token") or ""
    headers = {"Accept": "application/json", "X-API-Version": "1.0.0",
               "Authorization": "Bearer " + token, **identity}

    def call(path: str, query: str = "") -> dict:
        try:
            resp = requests.post(module_base_url() + "/forward",
                                 json={"url": BASE + path + query, "method": "GET",
                                       "headers": headers, "body": ""},
                                 timeout=45, proxies=_no_proxy())
            result = resp.json().get("result", "")
            if "|" not in result:
                return {}
            return json.loads(result.split("|", 1)[1])
        except Exception:  # noqa: BLE001
            return {}

    age = call("/hatch/age_verification/status")
    tos = call("/hatch/tos_status")
    act = call("/hatch/activation_statuses",
               f"?device_id={device_id}" if device_id else "")
    profile = call("/hatch/viewer/profile")
    return {
        "age_state": age.get("state"),
        "age_methods": ",".join(age.get("methods") or []),
        "tos_accepted": tos.get("has_accepted_tos"),
        "waitlist": act.get("waitlist_status"),
        "hatch": act.get("has_hatch_access"),
        "vm": act.get("has_provisioned_vm"),
        "completed_assistant": act.get("has_completed_activation"),
        "name": profile.get("name"),
        "device_id": device_id,
    }



def _task_detail(task_id: str) -> dict:
    """从任务详情里取资料与激活结果（补齐 CSV 的年龄与激活摘要）。"""
    try:
        info = requests.get(f"{API}/api/tasks/{task_id}", timeout=30,
                            proxies=_no_proxy()).json()
    except Exception:  # noqa: BLE001
        return {}
    attempts = (info.get("meta") or {}).get("muse_attempts") or []
    if not attempts:
        return {}
    attempt = attempts[0]
    profile = attempt.get("profile") or {}
    activation = attempt.get("activation") or {}
    return {
        "first": profile.get("first_name") or "",
        "last": profile.get("last_name") or "",
        "age_years": (attempt.get("profile_validation") or {}).get("age_years"),
        "activation_accepted": activation.get("accepted"),
        "activation_steps": len(activation.get("steps") or []),
    }

def window_signal(recent: int = 3) -> bool | None:
    """基于最近几次**实际投放结果**判断窗口状态。

    为什么不用 has_cleared_acquisition：那是「渠道清关」门，与真正拦我们的
    `ccv_status`（年龄核验）无关 —— 实测存在 cleared=True 却 ccv_required 的账号，
    所以读它无法预测本单会不会被拦。

    返回：
      True  = 最近 recent 次里有成功（窗口大概率开着，可继续投放）
      False = 最近 recent 次全部命中年龄核验（窗口关，应等待）
      None  = 数据不足（少于 recent 条或最近记录无状态）
    """
    from sqlmodel import Session as _Session, select as _select

    from core import db as _db
    from core.db import MuseAttempt as _Attempt

    try:
        with _Session(_db.engine) as session:
            rows = sorted(session.exec(_select(_Attempt)).all(),
                          key=lambda r: r.created_at or datetime.min.replace(tzinfo=timezone.utc),
                          reverse=True)[:recent]
    except Exception:  # noqa: BLE001
        return None
    if len(rows) < recent:
        return None

    ok = False
    gated = 0
    for row in rows:
        public = json.loads(row.public_json or "{}")
        snapshot = public.get("activation_snapshot") or {}
        if snapshot.get("has_provisioned_vm") is True:
            ok = True
        elif str(snapshot.get("ccv_status") or "").lower() == "ccv_required":
            gated += 1
    if ok:
        return True
    if gated == recent:
        return False
    return None


def window_probe() -> bool | None:
    """兼容旧名：优先用实际投放结果判断，退化时才查 activation_statuses。

    返回 True（可继续）/ False（窗口关，等待）/ None（无法判定，按可继续处理）。
    """
    signal = window_signal()
    if signal is not None:
        return signal

    from sqlmodel import Session as _Session, select as _select

    from core import db as _db
    from core.db import MuseAttempt as _Attempt
    from platforms.muse import app_storage as _storage
    from platforms.muse import live_state as _live

    try:
        with _Session(_db.engine) as session:
            row = sorted(session.exec(_select(_Attempt)).all(),
                         key=lambda r: r.created_at or datetime.min.replace(tzinfo=timezone.utc),
                         reverse=True)[0]
        credentials = _storage.recoverable_credentials(row) or {}
        token = credentials.get("abra_access_token") or ""
        if not token:
            return None
        public = json.loads(row.public_json or "{}")
        device_id = public.get("device_id") or row.device_id or ""
        headers = {"Accept": "application/json", "X-API-Version": "1.0.0",
                   "Authorization": "Bearer " + token, **(public.get("device_identity") or {})}
        body = _live._call(headers, "/hatch/activation_statuses",
                           f"?device_id={device_id}" if device_id else "")
        if not body:
            return None
        return bool(body.get("has_cleared_acquisition")) if "has_cleared_acquisition" in body else None
    except Exception:  # noqa: BLE001
        return None


class BatchRunner:
    def __init__(self, batch_id: int, params: dict):
        self.batch_id = batch_id
        self.params = params
        self.state = "running"
        self.submitted = 0
        self.completed = 0
        self.success = 0
        self.gated = 0
        self.failed = 0
        self.consecutive_failures = 0
        # 窗口门控只探测一次，避免每轮都打接口
        self._checked_window = False
        self.stop_requested = False
        self.last_error = ""
        self._gate_lock = threading.Lock()
        self._next_allowed = time.monotonic() + params["start_delay_seconds"]
        self._seq = 0
        self._csv_path = OUTPUT_DIR / f"muse-batch-{batch_id}.csv"
        self._threads: list[threading.Thread] = []
        self._stop_file = OUTPUT_DIR / f"muse-batch-{batch_id}.stop"
        if self._stop_file.exists():
            self._stop_file.unlink()

    # ---------- 持久化 ----------
    def _log(self, message: str) -> None:
        """记录一条批次事件（写进 last_error 供页面/CLI 显示）。"""
        stamp = time.strftime("%H:%M:%S")
        self.last_error = f"[{stamp}] {message}"
        self._save()

    def _save(self) -> None:
        with Session(db.engine) as session:
            row = session.get(MuseBatch, self.batch_id)
            if row is None:
                return
            row.state = self.state
            row.params_json = json.dumps(self.params, ensure_ascii=False)
            row.submitted = self.submitted
            row.completed = self.completed
            row.success = self.success
            row.gated = self.gated
            row.failed = self.failed
            row.stop_requested = self.stop_requested
            row.last_error = self.last_error
            row.csv_path = str(self._csv_path)
            row.updated_at = datetime.now(timezone.utc)
            session.add(row)
            session.commit()

    # ---------- 闸门 ----------
    def _acquire_slot(self) -> bool:
        while True:
            if self._should_stop():
                return False
            with self._gate_lock:
                now = time.monotonic()
                wait = self._next_allowed - now
                if wait <= 0:
                    self._next_allowed = now + self.params["interval_seconds"]
                    return True
            time.sleep(min(5.0, max(1.0, wait)))

    def _should_stop(self) -> bool:
        if self.stop_requested or self.state != "running":
            return True
        if self.params.get("require_open_window"):
            # 窗口额度模型（docs/55 §11）：窗口关闭不等于本批失败，
            # 而是「等待窗口重开后再继续投放」。
            if not self._checked_window:
                self._checked_window = True
            if not self._wait_for_window():
                return True
        if self._stop_file.exists():
            self.stop_requested = True
            return True
        if self.success >= self.params["count"]:
            return True
        if self.consecutive_failures >= self.params["max_failures"]:
            self.stop_requested = True
            self.last_error = f"连续失败达到上限 {self.params['max_failures']}"
            return True
        return False

    def _wait_for_window(self, max_wait_seconds: int = 7200) -> bool:
        """窗口关闭时阻塞等待（每 window_probe_interval_seconds 探一次）。

        返回 True 表示可以继续投放；返回 False 表示已停止或等待超时。
        """
        probe_interval = int(self.params.get("window_probe_interval_seconds") or 30)
        deadline = time.monotonic() + max_wait_seconds
        announced = False
        while True:
            if self.stop_requested or self.state != "running" or self._stop_file.exists():
                return False
            if self.success >= self.params["count"]:
                return True
            opened = window_probe()
            if opened is not False:
                if announced:
                    self._log("窗口已重开，继续投放")
                return True
            if not announced:
                self._log(f"窗口未开启，每 {probe_interval}s 探测一次，等待放行")
                announced = True
            if time.monotonic() >= deadline:
                self.stop_requested = True
                self.last_error = f"等待窗口超过 {max_wait_seconds}s 仍未放行，暂停本批"
                return False
            time.sleep(probe_interval)

    # ---------- 单任务 ----------
    def _submit_once(self) -> tuple[str, str]:
        payload = _task_payload(self.params)
        resp = requests.post(API + "/api/tasks/register", json=payload,
                             timeout=90, proxies=_no_proxy())
        task_id = resp.json().get("task_id", "")
        if not task_id:
            return "", "submit_failed"
        deadline = time.time() + self.params["timeout_seconds"]
        status = ""
        while time.time() < deadline:
            time.sleep(10)
            try:
                info = requests.get(f"{API}/api/tasks/{task_id}", timeout=30,
                                    proxies=_no_proxy()).json()
                status = info.get("status", "")
                if status in ("done", "failed"):
                    return task_id, status
            except Exception:  # noqa: BLE001
                continue
        return task_id, "timeout"

    def _latest_attempt(self, task_id: str):
        with Session(db.engine) as session:
            rows = session.exec(select(MuseAttempt)).all()
        candidates = [r for r in rows if getattr(r, "task_id", "") == task_id]
        if candidates:
            return max(candidates, key=lambda r: r.created_at)
        return max(rows, key=lambda r: r.created_at) if rows else None

    def _record(self, task_id: str, status: str, row) -> dict:
        state = _read_state(row) if row is not None else {}
        detail = _task_detail(task_id) if task_id else {}
        self._seq += 1
        record = {
            "seq": self._seq,
            "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "task_id": task_id,
            "task_status": status,
            "email": getattr(row, "email", "") if row is not None else "",
            "note": "",
            **{k: state.get(k) for k in
               ("name", "device_id", "age_state", "age_methods", "tos_accepted",
                "waitlist", "hatch", "vm", "completed_assistant")},
            "age_years": detail.get("age_years"),
            "note": (f'activation accepted={detail.get("activation_accepted")} steps={detail.get("activation_steps")}' if detail else ""),
        }
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        new_file = not self._csv_path.exists()
        with self._csv_path.open("a", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=BATCH_FIELDS, extrasaction="ignore")
            if new_file:
                writer.writeheader()
            writer.writerow(record)
        return record

    def _worker(self, worker_index: int) -> None:
        # 整轮都在本批次的设备上下文里：注册、状态回读、补激活都用同一台设备
        module_override = str(self.params.get("muse_module_url") or "").strip()
        with use_module(module_override):
            self._worker_loop(worker_index)

    def _worker_loop(self, worker_index: int) -> None:
        while True:
            if not self._acquire_slot():
                return
            try:
                task_id, status = self._submit_once()
            except Exception as exc:  # noqa: BLE001
                self.failed += 1
                self.consecutive_failures += 1
                self.last_error = f"worker{worker_index} 提交异常: {type(exc).__name__}"
                self._save()
                continue
            self.submitted += 1
            row = self._latest_attempt(task_id) if task_id else None
            record = self._record(task_id, status, row)
            # 注册完成后立即补齐条款/穿戴/VM，并把真实状态写回库（页面才显示正确）
            if row is not None:
                try:
                    from platforms.muse.advance import advance as _advance
                    _advance(row.id)
                except Exception:  # noqa: BLE001
                    pass
                # 补激活后重新回读一次，成功判定要看真实状态而不是「有没有邮箱」
                refreshed = self._latest_attempt(task_id)
                if refreshed is not None:
                    record = self._record(task_id, status, refreshed)
            self.completed += 1
            # 开户被拒（registrationBlocked）= 风控升级，比年龄门更重，必须立即停
            public = json.loads(getattr(row, "public_json", "") or "{}") if row is not None else {}
            if str(public.get("result_code") or "") == "registrationBlocked":
                self.failed += 1
                self.consecutive_failures += 1
                if self.params.get("stop_on_registration_blocked", True):
                    self.stop_requested = True
                    cooldown = int(self.params.get("blocked_cooldown_seconds") or 3600)
                    self.last_error = (
                        f"开户被拒 registrationBlocked —— 风控已升级，"
                        f"建议空置 {cooldown} 秒后再试")
                    self._save()
                    return
            if record.get("age_state") == "REQUIRED":
                self.gated += 1
                self.consecutive_failures = 0
                if self.params["stop_on_age_gate"]:
                    # 窗口额度模型（docs/55 §11）：命中说明本窗口额度已用尽，
                    # 不是整批失败。等 window_probe_interval_seconds 后由
                    # _wait_for_window() 重新探测，窗口开则继续投。
                    # 只有连续命中达到 max_gate_retries 才真正停批。
                    self._gate_streak = getattr(self, "_gate_streak", 0) + 1
                    limit = int(self.params.get("max_gate_retries") or 12)
                    if self._gate_streak >= limit:
                        self.stop_requested = True
                        self.last_error = (f"连续 {self._gate_streak} 次命中年龄核验，"
                                           f"达到 max_gate_retries={limit}，停止整批")
                    else:
                        self.last_error = (f"本窗口额度用尽（第 {self._gate_streak} 次命中），"
                                           f"等待窗口重开")
                        time.sleep(int(self.params.get("cooldown_after_gate_seconds") or 120))
            elif status == "done" and record.get("email"):
                # 成功判定必须看真实状态，不能只看「有没有邮箱」：
                #   有 VM           → 成功
                #   admitted 待激活 → 成功
                #   waitlisted      → 失效（docs/56：候补永久不放行）
                if record.get("vm") or record.get("waitlist") == "admitted":
                    self.success += 1
                    self.consecutive_failures = 0
                    self._gate_streak = 0
                else:
                    self.gated += 1
                    self.consecutive_failures = 0
                    self._gate_streak = getattr(self, "_gate_streak", 0) + 1
            else:
                self.failed += 1
                self.consecutive_failures += 1
            self._save()
            if self._should_stop():
                return

    # ---------- 生命周期 ----------
    def start(self) -> None:
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        self._save()
        for index in range(self.params["concurrency"]):
            thread = threading.Thread(target=self._worker, args=(index + 1,),
                                      name=f"muse-batch-{self.batch_id}-w{index + 1}",
                                      daemon=True)
            thread.start()
            self._threads.append(thread)
        threading.Thread(target=self._join, name=f"muse-batch-{self.batch_id}-join",
                         daemon=True).start()

    def _join(self) -> None:
        for thread in self._threads:
            thread.join()
        self.state = "finished" if not self.stop_requested else "stopped"
        if self.failed and self.success == 0 and self.gated == 0:
            self.state = "failed"
        self._save()

    def request_stop(self) -> None:
        self.stop_requested = True
        self._save()


_RUNNERS: dict[int, BatchRunner] = {}
_LOCK = threading.Lock()


def create_batch(raw_params: dict | None) -> MuseBatch:
    params = _merge_params(raw_params)
    with Session(db.engine) as session:
        batch = MuseBatch(state="pending",
                          params_json=json.dumps(params, ensure_ascii=False))
        session.add(batch)
        session.commit()
        session.refresh(batch)
    return batch


def start_batch(batch_id: int) -> BatchRunner:
    with Session(db.engine) as session:
        batch = session.get(MuseBatch, batch_id)
        if batch is None:
            raise ValueError(f"批次不存在: {batch_id}")
        params = _merge_params(json.loads(batch.params_json or "{}"))
    runner = BatchRunner(batch_id, params)
    # 续跑：沿用库里已有进度，避免重启后计数归零
    runner.submitted = batch.submitted or 0
    runner.completed = batch.completed or 0
    runner.success = batch.success or 0
    runner.gated = batch.gated or 0
    runner.failed = batch.failed or 0
    runner._seq = runner.completed  # CSV 序号接着往上写
    with _LOCK:
        if batch_id in _RUNNERS and _RUNNERS[batch_id].state == "running":
            return _RUNNERS[batch_id]
        _RUNNERS[batch_id] = runner
    runner.start()
    return runner


def get_runner(batch_id: int) -> BatchRunner | None:
    with _LOCK:
        return _RUNNERS.get(batch_id)


def stop_batch(batch_id: int) -> bool:
    runner = get_runner(batch_id)
    if runner is not None:
        runner.request_stop()
        return True
    with Session(db.engine) as session:
        batch = session.get(MuseBatch, batch_id)
        if batch is None:
            return False
        batch.stop_requested = True
        batch.state = "stopped"
        session.add(batch)
        session.commit()
    return True


def force_stop_all_running() -> int:
    """把所有 state=='running' 的批次强制标记为 stopped（清掉重启后复活的僵尸批次）。"""
    count = 0
    with Session(db.engine) as session:
        rows = session.exec(select(MuseBatch)).all()
    for batch in rows:
        if batch.state != "running":
            continue
        batch.state = "stopped"
        batch.stop_requested = True
        batch.last_error = "启动时清理：进程重启不再自动恢复，避免多批并发投放过快"
        with Session(db.engine) as session:
            session.add(batch)
            session.commit()
        count += 1
    return count


def resume_running_batches() -> int:
    resumed = 0
    with Session(db.engine) as session:
        rows = session.exec(select(MuseBatch)).all()
    # 默认不自动恢复：每次后端重启都 resume 会导致同一批被多次启动，
    # 多批并发投放在一起，等效速率翻几倍 → 持续触发 registrationBlocked。
    import os as _os
    if str(_os.environ.get("MUSE_RESUME_BATCHES", "")).strip().lower() not in ("1", "true", "yes"):
        return 0
    for batch in rows:
        if batch.state == "running":
            params = _merge_params(json.loads(batch.params_json or "{}"))
            if batch.success < params["count"]:
                try:
                    start_batch(batch.id)
                    resumed += 1
                except Exception:  # noqa: BLE001
                    continue
    return resumed
