"""Muse公开结果v2。v1只在读取边界兼容，不改变其他平台模型。"""
from copy import deepcopy

DIMENSIONS = ("age_verification", "waitlist", "geo_access", "terms", "activation",
              "hatch_access", "vm", "chat")
ACTIVE_EXECUTIONS = {"queued", "running", "waiting_input"}
ACCESS_METADATA = ("activation_state", "activation_label", "reason", "next_action",
                   "repair", "repair_steps", "terminal", "checked_at",
                   "pending_reason", "query_error")


def project_diagnostics(result: dict) -> dict:
    """兼容投影，不新增状态优先级，不把历史值拼成一次成功查询。

    逐端点last_check/last_valid_snapshot由读取层提供；缺失时保持未知。
    access只复制同一结果的公共投影，不在这里重新运行判定器。
    """
    previous = result.get("diagnostics")
    previous = previous if isinstance(previous, dict) else {}
    access = deepcopy(result.get("access") or {})
    return {
        "schema_version": 1,
        "last_check": deepcopy(previous.get("last_check")),
        "last_valid_snapshot": deepcopy(previous.get("last_valid_snapshot") or []),
        "access": access,
        "vm": {"allocation": access.get("vm", "unknown"),
               "wake": "unknown", "connection": "unknown"},
        "usability": {"state": "not_tested", "checked_at": None},
        "next_action": {"action": access.get("next_action"),
                        "state": access.get("activation_state"),
                        "reason": access.get("reason"),
                        "executable": False},
    }


def normalize_result(value: dict, **updates) -> dict:
    result = deepcopy(value or {})
    result.update(updates)
    result.update(schema_version=2, executor="app_protocol")
    registration = result.get("registration", "not_started")
    if registration == "not_created":
        registration = "rejected" if result.get("http_status") == 403 and result.get("stage") == "register_completion" else "unknown"
    result["registration"] = registration
    result.setdefault("account_id", None)
    result.setdefault("credentials", "not_received")
    result.setdefault("execution", "interrupted")
    result.setdefault("persistence", "pending" if registration == "created" else "not_applicable")
    result.setdefault("http_status", None)
    result.setdefault("error", None)
    result.setdefault("evidence_storage", "unknown")
    result.setdefault("access_observations", [])
    source_access = result.get("access")
    source_access = source_access if isinstance(source_access, dict) else {}
    result["access"] = {key: source_access.get(key, "unknown") for key in DIMENSIONS}
    for key in ACCESS_METADATA:
        if key in source_access:
            result["access"][key] = deepcopy(source_access[key])
    # 设备作用域的候补单独保留：它不是账号维度，但丢弃它就看不到设备真实状态。
    if isinstance(source_access.get("waitlist_device"), str):
        result["access"]["waitlist_device"] = source_access["waitlist_device"]
    # 旧记录不补造查询时间或成功证据；新结果显式开启兼容诊断投影。
    if isinstance(result.get("diagnostics"), dict):
        result["diagnostics"] = project_diagnostics(result)
    result["retryable"] = False
    result["recoverable"] = (registration == "created" and result.get("credentials") == "stored"
                             and result.get("persistence") != "saved")
    return result


def aggregate_access(observations: list[dict]) -> dict:
    snapshots = [o["snapshot"] for o in observations if "snapshot" in o]
    result = {}
    for key in DIMENSIONS:
        if key == "waitlist":
            continue  # 单独按作用域计算，避免设备级判定影响账号级结论
        values = {s[key] for s in snapshots if s.get(key, "unknown") != "unknown"}
        result[key] = next(iter(values)) if len(values) == 1 else "conflict" if values else "unknown"
    # waitlist 有两个作用域，混在一起会把「账号未候补」误报成「候补中」：
    #   session       —— 账号级，登录后实际状态（真实归属）
    #   installation  —— 设备级，这台设备是否加入候补队列
    # 账号维度只认 session；设备级单独记录，避免影响 result_code 与页面展示。
    session_values = {o["snapshot"]["waitlist"] for o in observations
                      if "snapshot" in o
                      and o.get("query_context") == "session"
                      and o["snapshot"].get("waitlist", "unknown") != "unknown"}
    result["waitlist"] = (next(iter(session_values)) if len(session_values) == 1
                          else "conflict" if session_values else "unknown")
    device_values = {o["snapshot"]["waitlist"] for o in observations
                     if "snapshot" in o
                     and o.get("query_context") == "installation"
                     and o["snapshot"].get("waitlist", "unknown") != "unknown"}
    result["waitlist_device"] = (next(iter(device_values)) if len(device_values) == 1
                                 else "conflict" if device_values else "unknown")
    return result
