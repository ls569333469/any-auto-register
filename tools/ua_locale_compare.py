"""对比「旧设备已放行」与「新设备仍在候补」账号的 UA 中 locale/region 信息。"""
import glob
import json
import re
import sys
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

from sqlmodel import Session, select  # noqa: E402

from core.db import MuseAttempt, engine  # noqa: E402


def main() -> int:
    with Session(engine) as session:
        rows = session.exec(select(MuseAttempt)).all()
    targets = {}
    for row in rows:
        email = row.email or ""
        public = json.loads(row.public_json or "{}")
        snapshot = public.get("activation_snapshot") or {}
        if snapshot.get("has_provisioned_vm") is True:
            targets.setdefault("通过", []).append(email)
        elif str(snapshot.get("waitlist_status") or "").lower() == "waitlisted":
            targets.setdefault("候补", []).append(email)

    for group, emails in targets.items():
        print(f"\n== {group}（取前 3 个有 HAR 的）")
        shown = 0
        for path in glob.glob(str(PROJECT / "outputs/har/*.har")):
            stem = Path(path).stem
            email = next((e for e in emails if e in stem), None)
            if not email:
                continue
            data = json.load(open(path, encoding="utf-8"))
            ua = ""
            for entry in data["log"]["entries"]:
                if "send_otp" in entry["request"]["url"]:
                    ua = next((h["value"] for h in entry["request"]["headers"]
                               if h["name"] == "User-Agent"), "")
                    break
            locale = re.findall(r"FBLC/([^;]+)", ua)
            carrier = re.findall(r"FBCR/([^;]+)", ua)
            print(f"  {email[:26]:28} locale={locale[:1]} carrier={carrier[:1]}")
            shown += 1
            if shown >= 3:
                break
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
