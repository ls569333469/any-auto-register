"""对比各组 HAR 中记录的响应体字段（activation_statuses / tos_status / lease_vm）。"""
from __future__ import annotations

import collections
import glob
import json
import sys
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

from sqlmodel import Session, select  # noqa: E402

from core.db import MuseAttempt, engine  # noqa: E402

NEW_DEVICE = "da5e34a5-2100-4b62-b541-17d187df4027"


def build_map() -> dict[str, str]:
    with Session(engine) as session:
        rows = session.exec(select(MuseAttempt)).all()
    mapping = {}
    for row in rows:
        email = (row.email or "").strip()
        if not email:
            continue
        public = json.loads(row.public_json or "{}")
        snapshot = public.get("activation_snapshot") or {}
        device = str(public.get("device_id") or row.device_id or "").lower()
        is_new = device == NEW_DEVICE
        if snapshot.get("has_provisioned_vm") is True:
            group = "A通过"
        elif snapshot.get("ccv_status") and str(snapshot["ccv_status"]).lower() != "not_required":
            group = "C需核验"
        else:
            group = "B候补"
        mapping[email] = group + ("(新)" if is_new else "(旧)")
    return mapping


def last_bodies(path: str) -> dict[str, dict]:
    data = json.load(open(path, encoding="utf-8"))
    out: dict[str, dict] = {}
    for entry in data["log"]["entries"]:
        url = entry["request"]["url"]
        if "/hatch/" not in url:
            continue
        key = "/hatch/" + url.split("/hatch/", 1)[1].split("?")[0].rstrip("/")
        text = (entry["response"].get("content") or {}).get("text") or ""
        if not text.strip():
            continue
        try:
            out[key] = json.loads(text)
        except ValueError:
            continue
    return out


def main() -> int:
    mapping = build_map()
    groups: dict[str, list[dict]] = collections.defaultdict(list)
    for path in glob.glob(str(PROJECT / "outputs/har/*.har")):
        name = Path(path).stem
        email = next((e for e in mapping if e in name), None)
        if not email:
            continue
        groups[mapping[email]].append(last_bodies(path))

    fields = ("waitlist_status", "has_cleared_acquisition", "ccv_status",
              "has_redeemed_invite_code", "invite_code_entry_available",
              "age_verification_methods", "has_provisioned_vm")
    for group, hars in sorted(groups.items()):
        print(f"\n===== {group}（{len(hars)} 份 HAR）=====")
        for field in fields:
            values = collections.Counter()
            for har in hars:
                body = har.get("/hatch/activation_statuses") or {}
                if field in body:
                    values[json.dumps(body[field], ensure_ascii=False)] += 1
            if values:
                top = ", ".join(f"{v}×{c}" for v, c in values.most_common(3))
                print(f"  {field:32} {top}")
        lease = collections.Counter()
        for har in hars:
            body = har.get("/hatch/lease_vm") or {}
            if isinstance(body, dict):
                if body.get("vm_list"):
                    lease["有 vm_list"] += 1
                elif body.get("error_title"):
                    lease[f"拒绝:{body['error_title']}"] += 1
        if lease:
            print(f"  lease_vm 结果                    {dict(lease)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
