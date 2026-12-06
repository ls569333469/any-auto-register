"""对比 blocked 与成功账号的 register_completion 请求体：attestation 字段有没有带。"""
import glob
import json
import os
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
HAR_DIR = PROJECT / "outputs" / "har"


def scan(label: str, want_blocked: bool, limit: int = 6) -> None:
    files = sorted(glob.glob(str(HAR_DIR / "*.har")), key=os.path.getmtime, reverse=True)
    print(f"\n===== {label} =====")
    shown = 0
    for path in files[:400]:
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            continue
        for entry in data.get("log", {}).get("entries", []):
            url = entry["request"]["url"]
            if "register_completion" not in url:
                continue
            status = int((entry.get("response") or {}).get("status") or 0)
            body_text = (entry["request"].get("postData") or {}).get("text", "")
            try:
                payload = json.loads(body_text)
            except Exception:  # noqa: BLE001
                continue
            is_blocked = status == 403
            if is_blocked != want_blocked:
                continue
            keys = sorted(payload.keys())
            has_att = "attestation" in payload
            att = payload.get("attestation")
            att_desc = "无"
            if isinstance(att, dict):
                att_desc = f"有(evidence={'有' if att.get('evidence') else '无'}, proof={'有' if att.get('proof') else '无'})"
            print(f"  {os.path.basename(path)[:46]}")
            print(f"    status={status}  字段={keys}")
            print(f"    attestation={att_desc}")
            shown += 1
            break
        if shown >= limit:
            return


def main() -> int:
    scan("被拒（403 registrationBlocked）", want_blocked=True)
    scan("成功（200 created）", want_blocked=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
