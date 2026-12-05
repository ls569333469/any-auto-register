"""按客户端算法复算每个账号的 ActivationState，输出分布。"""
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


def request(headers: dict, path: str, query: str = "") -> dict:
    try:
        resp = requests.post(MODULE + "/forward",
                             json={"url": BASE + path + query, "method": "GET",
                                   "headers": headers, "body": ""},
                             timeout=45, proxies=NO_PROXY)
        result = resp.json().get("result", "")
        if "|" not in result:
            return {}
        return json.loads(result.split("|", 1)[1])
    except Exception:  # noqa: BLE001
        return {}


def activation_state(r: dict, has_accepted_tos: bool, is_pass_geogating: bool = False,
                     skip_wearables: bool = False) -> str:
    """复刻 ActivationState.Companion.getCurrentActivationState 的判定顺序。"""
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

    if is_pass_geogating:
        return "GEO_BLOCKED"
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
    if not skip_wearables and r.get("hatch_wearables_linked") is not True:
        return "WEARABLES_LINKING"
    if r.get("requires_name") is True:
        return "NAME_REQUIRED"

    vm = r.get("has_provisioned_vm")
    if r.get("is_vm_type_selection_required") is True and vm is False:
        return "CONFIDENTIAL_VM_SETUP"
    if vm is True:
        return "FULLY_ACTIVATED"
    return "VM_PROVISIONING"


def main() -> int:
    with Session(engine) as session:
        rows = session.exec(select(MuseAttempt)).all()
    rows = sorted(rows, key=lambda r: r.created_at, reverse=True)

    states = collections.Counter()
    seen = 0
    samples = {}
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
        act = request(headers, "/hatch/activation_statuses",
                      f"?device_id={device_id}" if device_id else "")
        tos = request(headers, "/hatch/tos_status")
        if not act:
            states["查询失败"] += 1
            continue
        state = activation_state(act, bool(tos.get("has_accepted_tos")))
        states[state] += 1
        seen += 1
        samples.setdefault(state, row.email)

    print(f"可查询账号 {seen} 个")
    for state, count in states.most_common():
        print(f"  {state:24} {count:3}   （示例 {samples.get(state, '-')}）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
