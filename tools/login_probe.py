"""用模块 /device 下发的完整 headers 复现 send_otp。"""
import json
import sys
import uuid

sys.path.insert(0, r"D:/Axiangmu/Snow Auto Register")
import requests

NO = {"http": None, "https": None}
MODULE = "http://127.0.0.1:18081"
BASE = "https://hatch-api.meta.ai"
EMAIL = sys.argv[1]


def main() -> int:
    dev = requests.get(MODULE + "/device", timeout=10, proxies=NO).json()
    headers = dict(dev.get("headers") or {})
    headers["User-Agent"] = dev.get("user_agent", "")
    headers["Accept"] = "application/json"
    headers["Content-Type"] = "application/json; charset=utf-8"
    headers["X-API-Version"] = "1.0.0"
    device_id = str(headers.get("X-FB-Device-ID", dev.get("device_id", ""))).upper()
    machine = headers.get("X-FB-Integrity-Machine-Id", "")
    print("设备头:", {k: str(headers.get(k, ""))[:34] for k in
                    ("X-FB-Device-ID", "X-ANDROID-ID", "X-FB-Integrity-Machine-Id", "X-FB-Family-Device-Id")})

    waterfall = str(uuid.uuid4())

    def post(path, payload, bearer=""):
        hh = dict(headers)
        if bearer:
            hh["Authorization"] = "Bearer " + bearer
        resp = requests.post(MODULE + "/forward",
                             json={"url": BASE + path, "method": "POST", "headers": hh,
                                   "body": json.dumps(payload, ensure_ascii=False)},
                             timeout=45, proxies=NO)
        return resp.json().get("result", "")

    started = post("/hatch/auth/start",
                   {"device_id": device_id, "waterfall_id": waterfall, "id_for_aymh": machine})
    print("start:", started[:70])
    token = ""
    if "|" in started:
        try:
            token = json.loads(started.split("|", 1)[1]).get("access_token", "")
        except ValueError:
            token = ""

    sent = post("/hatch/auth/send_otp",
                {"device_id": device_id, "waterfall_id": waterfall,
                 "contact_point": EMAIL,
                 "supported_landing_presentations": ["neutral"],
                 "supports_meta_two_factor": True,
                 "supports_ntp_upsell_account_choice": True,
                 "supports_xapp_two_factor_ntp_upsell": True}, bearer=token)
    print("send_otp:", sent[:260])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
