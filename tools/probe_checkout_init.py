"""鎸夊弽缂栬瘧缁撴灉鏋勯€?checkout/init 璇锋眰锛屽疄娴?CCV锛堜俊鐢ㄥ崱骞撮緞纭锛夐摼璺槸鍚﹀彲绾崗璁繘鍏ャ€?
渚濇嵁锛?- HatchCheckoutClientKt: PAYMENT_PRODUCT_ID="766358168544755", RECEIVER_ID="352501280694489"
- 璋冪敤: new HatchCheckoutInitRequestJson(session_id, product_id, receiver_id,
         null, null, otc_session_id, "card", verification_purpose)
- session_id    = "upl_" + currentTimeMillis + "_" + UUID
                  (AbstractC7480GsK.A00 鈫?formatStr("%s_%s_%s","upl",ms,EYt.A0k()))
- otc_session_id= UUID.randomUUID()  (AbstractC4977Ffc.A00)
- verification_purpose = "age_verification"
"""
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
PAYMENT_PRODUCT_ID = "766358168544755"
RECEIVER_ID = "352501280694489"


def call(headers, method, path, payload=None):
    body = json.dumps(payload, ensure_ascii=False) if payload is not None else ""
    resp = requests.post(module_base_url() + "/forward",
                         json={"url": BASE + path, "method": method,
                               "headers": headers, "body": body},
                         timeout=60, proxies=NO_PROXY)
    result = resp.json().get("result", "")
    if "|" not in result:
        return -1, {"_raw": result[:300]}
    code, text = result.split("|", 1)
    try:
        return int(code.strip()), json.loads(text)
    except Exception:  # noqa: BLE001
        return int(code.strip()), {"_raw": text[:400]}


def main() -> int:
    with Session(engine) as session:
        rows = session.exec(select(MuseAttempt)).all()
    row = next((r for r in rows if EMAIL in (r.email or "")), None)
    credentials = app_storage.recoverable_credentials(row) or {}
    public = json.loads(row.public_json or "{}")
    headers = {"Accept": "application/json", "X-API-Version": "1.0.0",
               "Authorization": "Bearer " + (credentials.get("abra_access_token") or ""),
               **(public.get("device_identity") or {})}

    session_id = f"upl_{int(time.time() * 1000)}_{uuid.uuid4()}"
    payload = {
        "session_id": session_id,
        "product_id": PAYMENT_PRODUCT_ID,
        "receiver_id": RECEIVER_ID,
        "otc_session_id": str(uuid.uuid4()),
        "otc_type": "card",
        "verification_purpose": "ufac_card_check",
    }
    print("璐﹀彿:", row.email)
    print("璇锋眰:", json.dumps(payload, ensure_ascii=False))

    code, body = call(headers, "POST", "/hatch/checkout/init", payload)
    print(f"\nPOST /hatch/checkout/init 鈫?{code}")
    print(json.dumps(body, ensure_ascii=False, indent=2)[:1500])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

