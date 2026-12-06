"""CCV checkout/init 参数变体探测：找服务端接受的 session/amount 组合。"""
import json
import sys
import time
import uuid
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

import requests  # noqa: E402
from sqlmodel import Session, select  # noqa: E402

from core.db import MuseAttempt, engine  # noqa: E402
from platforms.muse import app_storage  # noqa: E402
from platforms.muse.module_endpoint import module_base_url  # noqa: E402

BASE = "https://hatch-api.meta.ai"
NO_PROXY = {"http": None, "https": None}
EMAIL = sys.argv[1] if len(sys.argv) > 1 else "znmwnjc6n"
PRODUCT = "766358168544755"
RECEIVER = "352501280694489"


def call(headers, method, path, payload=None):
    body = json.dumps(payload, ensure_ascii=False) if payload is not None else ""
    resp = requests.post(module_base_url() + "/forward",
                         json={"url": BASE + path, "method": method,
                               "headers": headers, "body": body},
                         timeout=60, proxies=NO_PROXY)
    result = resp.json().get("result", "")
    if "|" not in result:
        return -1, {"_raw": result[:200]}
    code, text = result.split("|", 1)
    try:
        return int(code.strip()), json.loads(text)
    except Exception:  # noqa: BLE001
        return int(code.strip()), {"_raw": text[:300]}


def main() -> int:
    with Session(engine) as session:
        rows = session.exec(select(MuseAttempt)).all()
    row = next((r for r in rows if EMAIL in (r.email or "")), None)
    credentials = app_storage.recoverable_credentials(row) or {}
    public = json.loads(row.public_json or "{}")
    headers = {"Accept": "application/json", "X-API-Version": "1.0.0",
               "Authorization": "Bearer " + (credentials.get("abra_access_token") or ""),
               **(public.get("device_identity") or {})}

    print("账号:", row.email, "\n")

    variants = {
        "A 带 amount/currency(字符串)": {
            "session_id": f"upl_{int(time.time()*1000)}_{uuid.uuid4()}",
            "product_id": PRODUCT, "receiver_id": RECEIVER,
            "amount": "100", "currency": "USD",
            "otc_session_id": str(uuid.uuid4()), "otc_type": "card",
            "verification_purpose": "ufac_card_check",
        },
        "B 带 amount/currency(整数)": {
            "session_id": f"upl_{int(time.time()*1000)}_{uuid.uuid4()}",
            "product_id": PRODUCT, "receiver_id": RECEIVER,
            "amount": 100, "currency": "USD",
            "otc_session_id": str(uuid.uuid4()), "otc_type": "card",
            "verification_purpose": "ufac_card_check",
        },
        "C 纯 UUID session_id": {
            "session_id": str(uuid.uuid4()),
            "product_id": PRODUCT, "receiver_id": RECEIVER,
            "otc_session_id": str(uuid.uuid4()), "otc_type": "card",
            "verification_purpose": "ufac_card_check",
        },
    }

    for name, payload in variants.items():
        code, body = call(headers, "POST", "/hatch/checkout/init", payload)
        detail = body.get("detail") or body.get("error_title") or body.get("_raw") or ""
        print(f"[{name}] → {code}  {str(detail)[:120]}")

    # 也试 card-processing-info
    code, body = call(headers, "POST", "/hatch/checkout/card-processing-info",
                      {"session_id": f"upl_{int(time.time()*1000)}_{uuid.uuid4()}"})
    print(f"\n[card-processing-info] → {code}  {json.dumps(body, ensure_ascii=False)[:200]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
