"""Muse公开结果v2。v1只在读取边界兼容，不改变其他平台模型。"""
from copy import deepcopy

DIMENSIONS = ("age_verification", "waitlist", "geo_access", "terms", "activation",
              "hatch_access", "vm", "chat")
ACTIVE_EXECUTIONS = {"queued", "running", "waiting_input"}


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
    result["access"] = {key: (result.get("access") or {}).get(key, "unknown") for key in DIMENSIONS}
    result["retryable"] = False
    result["recoverable"] = (registration == "created" and result.get("credentials") == "stored"
                             and result.get("persistence") != "saved")
    return result


def aggregate_access(observations: list[dict]) -> dict:
    snapshots = [o["snapshot"] for o in observations if "snapshot" in o]
    result = {}
    for key in DIMENSIONS:
        values = {s[key] for s in snapshots if s.get(key, "unknown") != "unknown"}
        result[key] = next(iter(values)) if len(values) == 1 else "conflict" if values else "unknown"
    return result
