"""测试 VM_PROVISIONING 状态能否被推进：探测 vm/cvm 相关接口。"""
import json
import sys
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

import requests  # noqa: E402
from sqlmodel import Session, select  # noqa: E402

from core.db import MuseAttempt, engine  # noqa: E402
from platforms.muse import app_storage  # noqa: E402

MODULE = "http://127.0.0.1:18081"
BASE = "https://hatch-api.meta.ai"
NO_PROXY = {"http": None, "https": None}

PROBES = [
    ("GET", "/hatch/vm/wake", None),
    ("POST", "/hatch/vm/wake", {}),
    ("POST", "/hatch/lease_vm", {}),
    ("GET", "/hatch/cvm_value_props", None),
    ("GET", "/hatch/cvm/waitlist", None),
    ("POST", "/hatch/cvm/waitlist/join", {}),
]


def req(headers: dict, method: str, path: str, payload: dict | None = None,
        query: str = "") -> tuple[int, dict]:
    try:
        resp = requests.post(MODULE + "/forward",
                             json={"url": BASE + path + query, "method": method,
                                   "headers": headers,
                                   "body": json.dumps(payload or {}, ensure_ascii=False)},
                             timeout=45, proxies=NO_PROXY)
        result = resp.json().get("result", "")
        if "|" not in result:
            return -1, {}
        code_text, text = result.split("|", 1)
        try:
            return int(code_text.strip()), json.loads(text)
        except Exception:  # noqa: BLE001
            return int(code_text.strip()), {"_raw": text[:150]}
    except Exception:  # noqa: BLE001
        return -1, {}


def main() -> int:
    with Session(engine) as session:
        rows = session.exec(select(MuseAttempt)).all()
    rows = sorted(rows, key=lambda r: r.created_at, reverse=True)[:3]

    for row in rows:
        credentials = app_storage.recoverable_credentials(row) or {}
        public = json.loads(row.public_json or "{}")
        identity = public.get("device_identity") or {}
        device_id = public.get("device_id") or row.device_id or ""
        token = credentials.get("abra_access_token") or ""
        if not token:
            continue
        headers = {"Accept": "application/json", "X-API-Version": "1.0.0",
                   "Authorization": "Bearer " + token, **identity}
        query = f"?device_id={device_id}" if device_id else ""

        _, before = req(headers, "GET", "/hatch/activation_statuses", query=query)
        print(f"\n账号 {row.email}  vm_before={before.get('has_provisioned_vm')} "
              f"selection_required={before.get('is_vm_type_selection_required')}")
        for method, path, payload in PROBES:
            code, body = req(headers, method, path, payload)
            text = json.dumps(body, ensure_ascii=False)[:110]
            print(f"  {method:4} {path:28} → HTTP{code} {text}")
        _, after = req(headers, "GET", "/hatch/activation_statuses", query=query)
        print(f"  vm_after={after.get('has_provisioned_vm')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
