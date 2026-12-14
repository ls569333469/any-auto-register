"""Muse 本地批量自动注册：参数全可自定义的调度核心。

参数分两层：
1) 批次层（本模块自己的调度参数）：数量、并发、间隔、超时、重试、失败上限、冷却、启动延迟、代理
2) 引擎层（每个账号的注册行为）：传输、attestation、OTP 模式、明确提供的注册资料、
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
    "max_failures": 100,
    "stop_on_age_gate": False,
    "require_open_window": False,
    "window_probe_interval_seconds": 30,   # 窗口关闭时多久探一次
    "max_gate_retries": 15,                # 连续命中多少次才判定整批失败（docs/57：超过 15 易诱发升级）
    # 服务端拒绝时停止；不能据此推断拒绝原因或恢复时间。
    "stop_on_registration_blocked": True,
    "blocked_cooldown_seconds": 3600,
    "muse_module_url": "",                # 该批次使用的 App 模块地址（空=全局默认）                # 连续命中多少次才判定整批失败
    "cooldown_after_gate_seconds": 120,
    "start_delay_seconds": 0,
    "proxy": "",
    "muse_send_region": False,
    "muse_region": "",
    # ---- 引擎层 ----
    "transport": "tigon",
    "attest_mode": "local",
    # 留空 = 运行时按「线程绑定的设备地址」决定；填死会破坏多设备并行
    "attest_provider_url": "",
    "otp_mode": "auto",
    "auto_profile": False,
    "muse_first_name": "",
    "muse_last_name": "",
    "muse_birthdate": "",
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
        "label": "失败上限 20 次",
        "values": {
            "interval_seconds": 60,
            "concurrency": 1,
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
            "max_failures": 100,
        },
    },
    "safe": {
        "label": "低失败上限（6 次）",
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
    {"key": "count", "group": "批次", "label": "目标交付数", "type": "int",
     "min": 1, "max": 200, "help": "沿用VM/准入交付判定；不是总发起上限，也不代表聊天可用实测"},
    {"key": "concurrency", "group": "批次", "label": "并发数", "type": "int",
     "min": 1, "max": 1, "help": "每批绑定一个节点，并发固定1；多节点使用各自绑定的批次"},
    {"key": "interval_seconds", "group": "节奏", "label": "提交间隔（秒）", "type": "int",
     "min": 60, "max": 86400,
     "help": "批次产品间隔下限 60 秒；不是服务端配额或放行保证"},
    {"key": "timeout_seconds", "group": "节奏", "label": "单任务超时（秒）", "type": "int",
     "min": 120, "max": 3600, "help": "等待单任务结束的上限"},
    {"key": "start_delay_seconds", "group": "节奏", "label": "批次启动延迟（秒）", "type": "int",
     "min": 0, "max": 3600, "help": "创建后等待多久再提交第一单"},
    {"key": "retry_times", "group": "节奏", "label": "任务内重试次数", "type": "int",
     "min": 0, "max": 0, "help": "任务内不自动重试，固定0"},
    {"key": "max_failures", "group": "节奏", "label": "连续失败上限", "type": "int",
     "min": 1, "max": 100, "help": "连续失败达到即停批"},
    {"key": "muse_module_url", "group": "设备", "label": "模块地址（留空用全局）",
     "type": "str", "help": "例如 http://127.0.0.1:18082；不同批次填不同地址即可多设备并行"},
    {"key": "stop_on_age_gate", "group": "策略", "label": "命中年龄核验即停", "type": "bool",
     "help": "对齐 docs/16 §16.4，命中就停批"},
    {"key": "cooldown_after_gate_seconds", "group": "策略", "label": "命中后冷却（秒）", "type": "int",
     "min": 0, "max": 86400, "help": "历史参数保留；当前不据此自动冷却或重开"},
    {"key": "proxy", "group": "网络", "label": "代理（留空=用全局）", "type": "str",
     "help": "公共任务代理参数；不会配置Android VPN或证明Muse出口"},
    # 引擎
    {"key": "transport", "group": "引擎", "label": "传输", "type": "enum",
     "options": ["tigon"],
     "help": "只支持 tigon：由设备内 App 发请求，设备身份从 App 真实读取"},
    {"key": "attest_mode", "group": "引擎", "label": "Attestation", "type": "enum",
     "options": ["local", "module"], "help": "历史配置兼容；官方证明能力尚未接入，需要证明时停止"},
    {"key": "attest_provider_url", "group": "引擎", "label": "Attestation 服务地址", "type": "str",
     "help": "旧模块地址别名，必须与模块地址一致；不代表官方证明已接入"},
    {"key": "otp_mode", "group": "引擎", "label": "验证码方式", "type": "enum",
     "options": ["auto"], "help": "批次使用公共邮箱取码；人工接码请使用可指定邮箱的单次任务"},
    {"key": "muse_first_name", "group": "资料", "label": "名", "type": "str", "help": "用户明确提供的注册资料"},
    {"key": "muse_last_name", "group": "资料", "label": "姓", "type": "str", "help": "用户明确提供的注册资料"},
    {"key": "muse_birthdate", "group": "资料", "label": "出生日期", "type": "str", "help": "YYYY-MM-DD，纯日期；不自动生成"},
    {"key": "auto_terms", "group": "资料", "label": "自动接受条款", "type": "bool",
     "help": "开户时的条款确认"},
    {"key": "activate", "group": "激活", "label": "注册后自动激活", "type": "bool",
     "help": "按当前状态和授权推进已实现动作；需要官方证明或人工操作时停止"},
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


def _validate_batch_execution(params: dict) -> None:
    from .app_transport import validate_transport
    validate_transport(params.get('transport', 'tigon'))
    if params.get('attest_mode', 'local') not in ('local', 'module'):
        raise ValueError('Muse历史证明配置只接受local/module；均不代表官方证明能力')
    for key, expected, label in (('concurrency', 1, '并发'), ('retry_times', 0, '任务内重试')):
        value = params.get(key, expected)
        if type(value) not in (int, str) or str(value).strip() != str(expected):
            raise ValueError(f'Muse单节点批次{label}固定为{expected}，未创建或派发任务')
    if params.get('otp_mode', 'auto') != 'auto':
        raise ValueError('Muse批次只支持公共邮箱自动取码；人工接码请使用指定邮箱的单次任务')


def _merge_params(raw: dict | None) -> dict:
    from .registration_options import parse_bool, requested_region
    params = dict(DEFAULT_PARAMS)
    preset = str((raw or {}).get("preset") or "").strip().lower()
    if preset in PRESETS:
        params.update(PRESETS[preset]["values"])
    params.update(raw or {})
    _validate_batch_execution(params)
    params['concurrency'], params['retry_times'] = 1, 0
    for key in ("count", "interval_seconds", "timeout_seconds",
                "max_failures", "cooldown_after_gate_seconds",
                "start_delay_seconds", "birth_year_min", "birth_year_max"):
        try:
            params[key] = int(params[key])
        except (TypeError, ValueError):
            params[key] = DEFAULT_PARAMS[key]
    params["count"] = max(1, params["count"])
    params["interval_seconds"] = max(60, params["interval_seconds"])  # 硬下限：禁止 0 秒连打
    params["timeout_seconds"] = max(120, params["timeout_seconds"])
    params["max_failures"] = max(1, min(100, params["max_failures"]))
    for key in ("stop_on_age_gate", "auto_profile", "auto_terms", "activate",
                "set_assistant_name", "require_open_window", "stop_on_registration_blocked"):
        params[key] = parse_bool(params[key], name=key)
    params["muse_send_region"] = parse_bool(params["muse_send_region"], name="muse_send_region")
    requested_region(params)
    return params


def _task_payload(params: dict) -> dict:
    _validate_batch_execution(params)
    proxy = params.get("proxy") or config_store.get_all().get("shifter_proxy_url", "")
    extra = {
        "muse_transport": params["transport"],
        "muse_attest_mode": params["attest_mode"],
        "muse_attest_provider_url": params["attest_provider_url"],
        "muse_otp_mode": params["otp_mode"],
        # 仅OTP地区提示；开户region独立按目标App邮箱分支省略
        "muse_send_region": params.get("muse_send_region", False),
        "muse_region": params.get("muse_region"),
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
    from .module_endpoint import resolve_task_endpoint
    endpoint = resolve_task_endpoint(extra)
    # 批次只在首次解析默认值，后续提交和恢复沿用已保存的显式端点。
    params['muse_module_url'] = extra['muse_module_url'] = endpoint
    from .registration_options import validate_profile
    if params["auto_profile"]:
        raise ValueError("Muse注册需要明确提供姓名和生日，不能自动生成资料")
    for key in ("muse_first_name", "muse_last_name", "muse_birthdate"):
        extra[key] = params.get(key)
    validate_profile(extra)

    return {
        "platform": "muse",
        "executor_type": "protocol",
        "count": 1,
        "concurrency": 1,
        "register_retry_times": 0,
        "proxy": proxy,
        "extra": extra,
    }


def _read_state(row) -> dict:
    from . import live_state
    result = live_state.refresh_account(row.id)
    if result.get('error'):
        return {'query_error': result['error']}
    with Session(db.engine) as session:
        latest = session.get(MuseAttempt, row.id)
        public = json.loads(latest.public_json or '{}') if latest else {}
    return _state_from_public(public)


def _state_from_public(public: dict) -> dict:
    """复用同一已保存诊断，不联网、不从CSV或设备候补重算账号状态。"""
    snapshot = public.get('diagnostic_snapshot') or {}
    raw = snapshot.get('activation') or {}
    access = public.get('access') or {}
    return {'age_state': snapshot.get('age_state') or (
            'REQUIRED' if access.get('age_verification') == 'required' else None),
        'age_methods': ','.join(raw.get('age_verification_methods') or []),
        'tos_accepted': {'accepted': True, 'not_accepted': False}.get(access.get('terms')),
        'waitlist': raw.get('waitlist_status'), 'hatch': raw.get('has_hatch_access'),
        'vm': raw.get('has_provisioned_vm'),
        'completed_assistant': raw.get('has_completed_hatch_activation'),
        'device_id': public.get('installation_id') or public.get('device_id'),
        'query_error': access.get('query_error')}


def _delivery_result(status: str, record: dict, public: dict) -> tuple[str, str | None]:
    if public.get('result_code') == 'registrationBlocked':
        return 'failed', 'registrationBlocked'
    if record.get('age_state') == 'REQUIRED':
        return 'gated', 'age_required'
    if status == 'done' and record.get('email'):
        return ('success' if record.get('vm') is True or record.get('waitlist') == 'admitted'
                else 'gated'), None
    return 'failed', None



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
    """保留历史函数名；年龄门/VM快照不是服务端注册窗口证据。"""
    return None


def window_probe() -> bool | None:
    """尚无受支持窗口状态来源；不读取全局最近账号或错误节点。"""
    return None


def batch_stage_stats(params: dict, submitted: int = 0) -> dict:
    """只按持久的任务关联读取结果；阶段独立计数，不取代交付停止条件。"""
    raw_refs = params.get('_p72_task_refs')
    refs = list(dict.fromkeys(item for item in raw_refs if isinstance(item, str) and item)) if isinstance(raw_refs, list) else []
    stats = dict(linked_tasks=len(refs), observed_tasks=0, unobserved_tasks=max(submitted, len(refs)),
                 created=0, rejected=0, registration_unknown=0, age_required=0,
                 manual_required=0, usability_available=0, usability_observed=0,
                 coverage='unlinked' if not refs else 'partial')
    if not refs:
        return stats
    with Session(db.engine) as session:
        rows = session.exec(select(MuseAttempt).where(MuseAttempt.task_id.in_(refs))).all()
    latest = {}
    for row in rows:
        previous = latest.get(row.task_id)
        if previous is None or (row.created_at, row.id) > (previous.created_at, previous.id):
            latest[row.task_id] = row
    for row in latest.values():
        try:
            public = json.loads(row.public_json or '{}')
        except (ValueError, TypeError):
            continue
        if not isinstance(public, dict):
            continue
        stats['observed_tasks'] += 1
        registration = public.get('registration')
        if registration in ('created', 'rejected'):
            stats[registration] += 1
        elif registration == 'unknown':
            stats['registration_unknown'] += 1
        access = public.get('access') if isinstance(public.get('access'), dict) else {}
        if access.get('age_verification') == 'required':
            stats['age_required'] += 1
        if access.get('repair') == 'manual':
            stats['manual_required'] += 1
        diagnostics = public.get('diagnostics') if isinstance(public.get('diagnostics'), dict) else {}
        usability = diagnostics.get('usability') if isinstance(diagnostics.get('usability'), dict) else {}
        if usability.get('checked_at') and usability.get('state') in ('available', 'unavailable'):
            stats['usability_observed'] += 1
            stats['usability_available'] += int(usability['state'] == 'available')
    stats['unobserved_tasks'] = max(submitted, len(refs)) - stats['observed_tasks']
    if stats['unobserved_tasks'] == 0:
        stats['coverage'] = 'linked_records'
    return stats


class BatchRunner:
    def __init__(self, batch_id: int, params: dict, *, clear_stop_file: bool = True):
        self.batch_id = batch_id
        self.params = params
        self.state = "running"
        self.submitted = 0
        self.completed = 0
        self.success = 0
        self.gated = 0
        self.failed = 0
        self.consecutive_failures = 0
        # 是否已进入窗口门控；停止条件在每次探测及等待中优先检查。
        self._checked_window = False
        self.stop_requested = False
        self.last_error = ""
        self._state_lock = threading.RLock()
        self._gate_lock = threading.Lock()
        self._next_allowed = time.monotonic() + params["start_delay_seconds"]
        self._seq = 0
        self._csv_path = OUTPUT_DIR / f"muse-batch-{batch_id}.csv"
        self._threads: list[threading.Thread] = []
        self._stop_file = OUTPUT_DIR / f"muse-batch-{batch_id}.stop"
        if clear_stop_file and self._stop_file.exists():
            self._stop_file.unlink()

    # ---------- 持久化 ----------
    def _accounting(self) -> dict:
        accounting = self.params.get('_p72_accounting')
        if accounting is not None:
            if (not isinstance(accounting, dict) or type(accounting.get('version')) is not int
                    or accounting.get('version') != 1
                    or not isinstance(accounting.get('baseline'), dict)
                    or not isinstance(accounting.get('tasks'), dict)
                    or not isinstance(accounting.get('errors'), list)
                    or type(accounting.get('next_event')) is not int or accounting['next_event'] < 0
                    or not isinstance(accounting.get('baseline_tasks'), list)):
                raise ValueError('批次计数凭据格式未确认，不重新派发')
            baseline_tasks = accounting['baseline_tasks']
            if (any(not isinstance(key, str) or not key for key in baseline_tasks)
                    or len(set(baseline_tasks)) != len(baseline_tasks)
                    or set(baseline_tasks) & set(accounting['tasks'])):
                raise ValueError('批次历史计数归属冲突，不重新派发')
            events = []
            for item in accounting['tasks'].values():
                if (not isinstance(item, dict) or item.get('submitted') is not True
                        or item.get('bucket') not in (None, 'success', 'gated', 'failed')):
                    raise ValueError('批次任务计数凭据未确认，不重新派发')
                if item.get('bucket') is not None:
                    events.append(item.get('event'))
            if any(not isinstance(item, dict) for item in accounting['errors']):
                raise ValueError('批次本地失败凭据未确认，不重新派发')
            events.extend(item.get('event') for item in accounting['errors'])
            if (any(type(event) is not int or not 1 <= event <= accounting['next_event'] for event in events)
                    or len(set(events)) != len(events)):
                raise ValueError('批次计数事件序号冲突，不重新派发')
            return accounting
        refs = set(self.params.get('_p72_task_refs') or [])
        refs.update(i['task_id'] for i in self.params.get('_p72_submission_intents', [])
                    if i.get('task_id'))
        # 没有逐任务凭据的旧批次，只能把完整闭合的历史作为固定基线。
        if refs and not (self.submitted == self.completed == len(refs)
                         and self.success + self.gated + self.failed == self.completed):
            raise ValueError('旧批次缺少逐任务计数凭据，无法核对中断间隙；不重新派发')
        if self.failed:
            raise ValueError('旧批次缺少失败事件顺序，无法还原连续失败计数；不重新派发')
        accounting = {'version': 1, 'baseline': {key: getattr(self, key) for key in (
            'submitted', 'completed', 'success', 'gated', 'failed', 'consecutive_failures')},
            'baseline_tasks': sorted(refs), 'tasks': {}, 'errors': [], 'next_event': 0}
        self.params['_p72_accounting'] = accounting
        return accounting

    def _rebuild_counts(self) -> None:
        accounting = self._accounting()
        baseline = accounting['baseline']
        for key in ('submitted', 'completed', 'success', 'gated', 'failed', 'consecutive_failures'):
            value = baseline.get(key)
            if type(value) is not int or value < 0:
                raise ValueError('批次基线计数未确认，不重新派发')
            setattr(self, key, value)
        events = []
        for item in accounting['tasks'].values():
            if item.get('submitted') is True:
                self.submitted += 1
            bucket = item.get('bucket')
            if bucket in ('success', 'gated', 'failed'):
                self.completed += 1
                setattr(self, bucket, getattr(self, bucket) + 1)
                events.append((item['event'], bucket))
        for item in accounting['errors']:
            self.failed += 1
            events.append((item['event'], 'failed'))
        self.consecutive_failures = baseline['consecutive_failures']
        for _, bucket in sorted(events):
            self.consecutive_failures = self.consecutive_failures + 1 if bucket == 'failed' else 0

    def _mark_submitted(self, task_id: str, *, save: bool = True) -> None:
        with self._state_lock:
            accounting = self._accounting()
            refs = self.params.setdefault('_p72_task_refs', [])
            if task_id not in refs:
                refs.append(task_id)
            if task_id not in accounting['baseline_tasks']:
                accounting['tasks'].setdefault(task_id, {'submitted': True, 'bucket': None})
            self._rebuild_counts()
            if save:
                self._save()

    def _apply_result_stop(self, reason) -> None:
        if reason == 'registrationBlocked' and self.params.get('stop_on_registration_blocked', True):
            self.stop_requested = True
            self.last_error = '服务端拒绝开户 registrationBlocked，已停止本批；原因和恢复时间未确认'
        elif reason == 'age_required' and self.params['stop_on_age_gate']:
            self.stop_requested = True
            self.last_error = '本账号需要年龄核验，已按命中即停配置停止本批'

    def _finish_task(self, task_id, status, record, public, *, save=True,
                     source='live_result', observed_at=None) -> None:
        with self._state_lock:
            self._mark_submitted(task_id, save=False)
            accounting = self._accounting()
            if task_id in accounting['baseline_tasks']:
                return
            item = accounting['tasks'][task_id]
            if item.get('bucket') is None:
                bucket, reason = _delivery_result(status, record, public)
                accounting['next_event'] += 1
                item.update(bucket=bucket, reason=reason, event=accounting['next_event'],
                            task_status=status, source=source, observed_at=observed_at,
                            recorded_at=datetime.now(timezone.utc).isoformat())
            self._rebuild_counts()
            self._apply_result_stop(item.get('reason'))
            if save:
                self._save()

    def _recover_accounting(self) -> None:
        """只消费明确关联的已落库事实，不重发注册、刷新或后续动作。"""
        accounting = self._accounting()
        linked = {item['task_id'] for item in self.params.get('_p72_submission_intents', [])}
        if not set(accounting['tasks']).issubset(linked):
            raise ValueError('逐任务计数凭据缺少明确提交关联，不重新派发')
        self._rebuild_counts()
        with Session(db.engine) as session:
            for intent in self.params.get('_p72_submission_intents', []):
                task_id = intent['task_id']  # start_batch已校验关联和公共任务终态。
                if task_id in accounting['baseline_tasks']:
                    continue
                item = accounting['tasks'].get(task_id) or {}
                if item.get('bucket') is not None:
                    self._apply_result_stop(item.get('reason'))
                    continue
                rows = session.exec(select(MuseAttempt).where(MuseAttempt.task_id == task_id)).all()
                if not rows:
                    raise ValueError('关联任务缺少可核对的账号结果，不重新派发')
                row = max(rows, key=lambda value: (value.created_at, value.id))
                public = json.loads(row.public_json or '{}')
                if (public.get('registration') in ('unknown', 'in_progress')
                        or row.completion_submitted and public.get('registration') not in ('created', 'rejected')
                        or any(i.get('outcome') in ('submitted', 'unknown')
                               for i in public.get('action_intents') or [])):
                    raise ValueError('关联账号含未知提交结果，需核对原尝试；不重新派发')
                if public.get('registration') not in ('created', 'rejected', 'not_started'):
                    raise ValueError('关联账号开户结果未确认，不重新派发')
                task = session.get(db.TaskRunModel, task_id)
                record = {**_state_from_public(public), 'email': row.email}
                self._finish_task(task_id, task.status, record, public, save=False,
                    source='saved_attempt_recovery', observed_at=row.updated_at.isoformat())
        if self.stop_requested:
            self.state = 'stopped'
            self._save()
            raise ValueError('已核对并补记原任务，但原停止条件仍成立；不重新派发')
        if self.consecutive_failures >= self.params['max_failures']:
            self.stop_requested = True
            self.state = 'stopped'
            self.last_error = '恢复计数后连续失败达到上限，未重新派发'
            self._save()
            raise ValueError(self.last_error)

    def _log(self, message: str) -> None:
        """记录一条批次事件（写进 last_error 供页面/CLI 显示）。"""
        stamp = time.strftime("%H:%M:%S")
        self.last_error = f"[{stamp}] {message}"
        self._save()

    def _save(self) -> None:
        with self._state_lock, Session(db.engine) as session:
            row = session.get(MuseBatch, self.batch_id)
            if row is None:
                raise ValueError('批次记录不存在，未保存状态')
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

    def _terminal_condition_met(self) -> bool:
        """终止条件不能被窗口探测或等待掩盖；等待中也复用此判断。"""
        if self.stop_requested or self.state != "running":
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

    def _should_stop(self) -> bool:
        if self._terminal_condition_met():
            return True
        if self.params.get("require_open_window"):
            self._checked_window = True
            if not self._wait_for_window():
                return True
        return self._terminal_condition_met()

    def _wait_for_window(self, max_wait_seconds: int = 7200) -> bool:
        """窗口关闭时阻塞等待（每 window_probe_interval_seconds 探一次）。

        返回 True 表示可以继续投放；返回 False 表示已停止或等待超时。
        """
        probe_interval = int(self.params.get("window_probe_interval_seconds") or 30)
        deadline = time.monotonic() + max_wait_seconds
        announced = False
        while True:
            if self._terminal_condition_met():
                return False
            opened = window_probe()
            if self._terminal_condition_met():
                return False
            if opened is None:
                self.stop_requested = True
                self.last_error = '未取得服务端注册窗口证据；窗口门控已停止，未发起注册'
                self._save()
                return False
            if opened is True:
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
            next_probe = time.monotonic() + probe_interval
            while time.monotonic() < next_probe:
                if self._terminal_condition_met():
                    return False
                time.sleep(min(1.0, max(0.0, next_probe - time.monotonic())))

    # ---------- 单任务 ----------
    def _submit_once(self) -> tuple[str, str]:
        payload = _task_payload(self.params)
        with self._state_lock:
            if self._terminal_condition_met():
                return '', 'stopped'
            self._accounting()
            sequence = max(int(self.params.get('_p72_next_attempt_no', 0)), self.submitted) + 1
            self.params['_p72_next_attempt_no'] = sequence
            self.params.setdefault('_p72_task_refs', [])
            intent = {'attempt_no': sequence, 'outcome': 'submitted', 'task_id': None}
            self.params.setdefault('_p72_submission_intents', []).append(intent)
            self._save()  # 先保留序号和未知提交意图；崩溃后不自动补发。
        payload['extra'].update(muse_execution_source='batch', muse_batch_id=self.batch_id,
                                muse_batch_attempt_no=sequence)
        resp = requests.post(API + "/api/tasks/register", json=payload,
                             timeout=90, proxies=_no_proxy())
        task_id = resp.json().get("task_id", "")
        if not isinstance(task_id, str) or not task_id.strip():
            raise ValueError('task_submission_unknown')
        with self._state_lock:
            refs = self.params['_p72_task_refs']
            if task_id in refs:
                raise ValueError('task_submission_conflict')
            refs.append(task_id)
            intent.update(outcome='linked', task_id=task_id)
            self._mark_submitted(task_id)  # 关联与提交计数同事务；不等轮询终态才计数。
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
        # 当前任务没有记录时，不能认领全库最近账号并对其执行后续动作。
        return None

    def _record(self, task_id: str, status: str, row) -> dict:
        state = _read_state(row) if row is not None else {}
        detail = _task_detail(task_id) if task_id else {}
        with self._state_lock:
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
                with self._state_lock:
                    accounting = self.params.get('_p72_accounting')
                    if isinstance(accounting, dict) and accounting.get('version') == 1:
                        accounting['next_event'] += 1
                        accounting['errors'].append({'event': accounting['next_event']})
                        self._rebuild_counts()
                    else:
                        self.failed += 1
                        self.consecutive_failures += 1
                    self.stop_requested = True
                    self.last_error = f"worker{worker_index} 提交结果未确认: {type(exc).__name__}；已停止，不自动重提"
                    self._save()
                    return
            if status == 'stopped':
                return
            self._mark_submitted(task_id)
            if status == 'timeout':
                with self._state_lock:
                    self.stop_requested = True
                    self.last_error = '任务等待超时，结果未确认；已停止派发，请核对原任务'
                    self._save()
                    return
            row = self._latest_attempt(task_id) if task_id else None
            record = self._record(task_id, status, row)
            # 注册完成后立即补齐条款/穿戴/VM，并把真实状态写回库（页面才显示正确）
            if row is not None and not (
                record.get("age_state") == "REQUIRED" and self.params["stop_on_age_gate"]
            ):
                try:
                    from platforms.muse.advance import advance as _advance
                    actions = []
                    if self.params['activate']:
                        actions.extend(('waitlist_join', 'wearables_link', 'lease_vm'))
                        if self.params['auto_terms']:
                            actions.append('accept_tos')
                        if self.params['set_assistant_name']:
                            actions.append('viewer_name')
                    _advance(row.id, allowed_actions=tuple(actions))
                except Exception:  # noqa: BLE001
                    pass
                # 补激活后重新回读一次，成功判定要看真实状态而不是「有没有邮箱」
                refreshed = self._latest_attempt(task_id)
                if refreshed is not None:
                    record = self._record(task_id, status, refreshed)
            public = json.loads(getattr(row, "public_json", "") or "{}") if row is not None else {}
            self._finish_task(task_id, status, record, public)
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
        with self._state_lock:
            self.stop_requested = True
            self._save()


_RUNNERS: dict[int, BatchRunner] = {}
_LOCK = threading.Lock()


def create_batch(raw_params: dict | None) -> MuseBatch:
    params = _merge_params(raw_params)
    params = {key: value for key, value in params.items() if not key.startswith('_p72_')}
    _task_payload(params)  # 缺少明确资料时，不创建可启动批次
    with Session(db.engine) as session:
        batch = MuseBatch(state="pending",
                          params_json=json.dumps(params, ensure_ascii=False))
        session.add(batch)
        session.commit()
        session.refresh(batch)
    return batch


def start_batch(batch_id: int) -> BatchRunner:
    with _LOCK:
        if batch_id in _RUNNERS and _RUNNERS[batch_id].state == "running":
            return _RUNNERS[batch_id]
        with Session(db.engine) as session:
            batch = session.get(MuseBatch, batch_id)
            if batch is None:
                raise ValueError(f"批次不存在: {batch_id}")
            params = _merge_params(json.loads(batch.params_json or "{}"))
            intents = params.get('_p72_submission_intents', [])
            refs = params.get('_p72_task_refs', [])
            if not isinstance(intents, list) or not isinstance(refs, list):
                raise ValueError('批次提交关联格式未确认，不重新派发')
            task_ids = set()
            for intent in intents:
                if not isinstance(intent, dict):
                    raise ValueError('批次提交意图格式未确认，不重新派发')
                if intent.get('outcome') != 'linked' or not intent.get('task_id'):
                    raise ValueError('批次存在结果未知的提交意图，需核对原提交；不重新派发')
                task_id = intent['task_id']
                if not isinstance(task_id, str) or task_id in task_ids:
                    raise ValueError('批次任务关联冲突，不重新派发')
                task_ids.add(task_id)
            if any(not isinstance(task_id, str) or not task_id for task_id in refs):
                raise ValueError('批次任务引用格式未确认，不重新派发')
            for task_id in task_ids | set(refs):
                task = session.get(db.TaskRunModel, task_id)
                if task is None or task.platform != 'muse' or task.status not in ('done', 'failed', 'stopped'):
                    raise ValueError('批次关联任务尚未确认结束，需先核对原任务；不重新派发')
        _task_payload(params)  # 历史批次也必须具备明确资料，不能恢复随机生成。
        runner = BatchRunner(batch_id, params, clear_stop_file=False)
        # 续跑保留计数及单调序号；先检查已有runner，避免误删其停止文件。
        runner.submitted = batch.submitted or 0
        runner.completed = batch.completed or 0
        runner.success = batch.success or 0
        runner.gated = batch.gated or 0
        runner.failed = batch.failed or 0
        runner.state = batch.state
        runner._recover_accounting()
        runner._seq = runner.completed
        if runner._csv_path.exists():
            with runner._csv_path.open(encoding='utf-8', newline='') as handle:
                rows = csv.DictReader(handle)
                if rows.fieldnames != BATCH_FIELDS:
                    raise ValueError('历史CSV表头未确认，保留文件且不重新派发')
                try:
                    runner._seq = max([runner._seq] + [int(row['seq']) for row in rows])
                except (ValueError, TypeError, KeyError):
                    raise ValueError('历史CSV序号未确认，保留文件且不重新派发') from None
        runner.state = 'running'
        if runner._stop_file.exists():
            runner._stop_file.unlink()
        _RUNNERS[batch_id] = runner
        try:
            runner.start()
        except Exception:
            _RUNNERS.pop(batch_id, None)
            raise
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
