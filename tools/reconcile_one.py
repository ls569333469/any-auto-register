"""单个账号的完整推进流水：条款 → 穿戴 → 候补 → 租 VM，每步后打印状态。"""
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
TARGET_EMAIL = sys.argv[1] if len(sys.argv) > 1 else ""


def req(headers: dict, method: str, path: str, payload: dict | None = None,
        query: str = "") -> tuple[int, dict]:
    try:
        resp = requests.post(MODULE + "/forward",
                             json={"url": BASE + path + query, "method": method,
                                   "headers": headers,
                                   "body": json.dumps(payload or {}, ensure_ascii=False)},
                             timeout=60, proxies=NO_PROXY)
        result = resp.json().get("result", "")
        if "|" not in result:
            return -1, {}
        code_text, text = result.split("|", 1)
        try:
            return int(code_text.strip()), json.loads(text)
        except Exception:  # noqa: BLE001
            return int(code_text.strip()), {"_raw": text[:120]}
    except Exception:  # noqa: BLE001
        return -1, {}


def main() -> int:
    with Session(engine) as session:
        rows = session.exec(select(MuseAttempt)).all()
    rows = sorted(rows, key=lambda r: r.created_at, reverse=True)
    row = next((r for r in rows if TARGET_EMAIL in (r.email or "")), rows[0])

    credentials = app_storage.recoverable_credentials(row) or {}
    public = json.loads(row.public_json or "{}")
    identity = public.get("device_identity") or {}
    device_id = public.get("device_id") or row.device_id or ""
    headers = {"Accept": "application/json", "X-API-Version": "1.0.0",
               "Authorization": "Bearer " + credentials.get("abra_access_token", ""), **identity}
    query = f"?device_id={device_id}" if device_id else ""

    def status(tag: str) -> None:
        _, tos = req(headers, "GET", "/hatch/tos_status")
        _, act = req(headers, "GET", "/hatch/activation_statuses", query=query)
        print(f"[{tag}] tos={tos.get('has_accepted_tos')} ccv={act.get('ccv_status')} "
              f"wear={act.get('hatch_wearables_linked')} waitlist={act.get('waitlist_status')} "
              f"vm={act.get('has_provisioned_vm')}")

    print("账号:", row.email)
    status("初始")

    _, tos = req(headers, "GET", "/hatch/tos_status")
    version, text = tos.get("disclosure_version"), tos.get("disclosure_text")
    code, body = req(headers, "POST", "/hatch/accept_tos",
                     {"disclosure_version": version, "disclosure_text": text})
    print("accept_tos →", code, json.dumps(body, ensure_ascii=False)[:60])
    status("条款后")

    req(headers, "POST", "/hatch/wearables/link", {})
    status("穿戴后")

    code, body = req(headers, "POST", "/hatch/waitlist/join", {})
    print("waitlist/join →", code, json.dumps(body, ensure_ascii=False)[:80])
    status("候补后")

    code, body = req(headers, "POST", "/hatch/lease_vm", {"hatchling_vm_type": 0})
    vms = body.get("vm_list") if isinstance(body, dict) else None
    print("lease_vm →", code, f"vm_count={len(vms) if isinstance(vms, list) else 0}",
          (body.get("error_title") if isinstance(body, dict) else "") or "")
    status("租VM后")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
