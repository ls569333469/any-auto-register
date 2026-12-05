"""全量修复：条款对账 → 穿戴关联 → 复算激活状态，输出分布。"""
import collections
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


def activation_state(r: dict, has_accepted_tos: bool) -> str:
    if r.get("has_hatch_access") is None or any(
            r.get(k) is None for k in ("has_cleared_acquisition",
                                       "invite_code_entry_available", "waitlist_available")):
        return "LOADING"
    waitlist = str(r.get("waitlist_status") or "").upper() or None
    cleared = r.get("has_cleared_acquisition") is True
    if r.get("retos") is not None:
        return "RETOS"
    if waitlist in ("WAITLISTED", "LIMITED") and not cleared and r.get("waitlist_available") is True:
        return "LIMITED_WAITLIST" if waitlist == "LIMITED" else "ALREADY_WAITLISTED"
    if waitlist is None and not cleared and r.get("waitlist_available") is True:
        return "REQUEST_WAITLIST"
    if waitlist is None and not cleared and r.get("invite_code_entry_available") is True:
        return "REQUEST_INVITE_CODE"
    if r.get("has_hatch_access") is False:
        return "NO_ACCESS"
    if r.get("is_nda_required") is True:
        return "NDA"
    ccv = str(r.get("ccv_status") or "").upper() or None
    if ccv == "BLOCKED":
        return "BLOCKED"
    if ccv not in (None, "NOT_REQUIRED"):
        return "AGE_VERIFICATION"
    if not has_accepted_tos:
        return "DISCLOSURE_ToS"
    if r.get("hatch_wearables_linked") is not True:
        return "WEARABLES_LINKING"
    if r.get("requires_name") is True:
        return "NAME_REQUIRED"
    vm = r.get("has_provisioned_vm")
    if r.get("is_vm_type_selection_required") is True and vm is False:
        return "CONFIDENTIAL_VM_SETUP"
    return "FULLY_ACTIVATED" if vm is True else "VM_PROVISIONING"


def main() -> int:
    with Session(engine) as session:
        rows = session.exec(select(MuseAttempt)).all()
    rows = sorted(rows, key=lambda r: r.created_at, reverse=True)

    tos_fixed = wearable_fixed = 0
    states = collections.Counter()
    samples = {}
    seen = 0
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

        code, tos = req(headers, "GET", "/hatch/tos_status")
        if code == 200 and isinstance(tos, dict) and tos.get("has_accepted_tos") is not True:
            version, text = tos.get("disclosure_version"), tos.get("disclosure_text")
            if version and text:
                req(headers, "POST", "/hatch/accept_tos",
                    {"disclosure_version": version, "disclosure_text": text})
                _, tos2 = req(headers, "GET", "/hatch/tos_status")
                if isinstance(tos2, dict) and tos2.get("has_accepted_tos") is True:
                    tos_fixed += 1

        act_before = req(headers, "GET", "/hatch/activation_statuses", query=query)[1]
        if act_before.get("hatch_wearables_linked") is not True:
            req(headers, "POST", "/hatch/wearables/link", {})
            wearable_fixed += 1

        act = req(headers, "GET", "/hatch/activation_statuses", query=query)[1]
        tos3 = req(headers, "GET", "/hatch/tos_status")[1]
        if not act:
            states["查询失败"] += 1
            continue
        state = activation_state(act, bool(tos3.get("has_accepted_tos")))
        states[state] += 1
        seen += 1
        samples.setdefault(state, row.email)

    print(f"本次条款补成 {tos_fixed} 个；穿戴补关联 {wearable_fixed} 个；可查询 {seen} 个")
    print("激活状态分布:")
    for state, count in states.most_common():
        print(f"  {state:24} {count:3}   （示例 {samples.get(state, '-')}）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
