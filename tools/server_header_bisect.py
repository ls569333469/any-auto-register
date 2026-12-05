"""头部变量 bisect：同一账号、同一 token，只改请求头组合，看判定是否翻转。

对照组取值来自本机 MuMu 的 /device（已实测其在 MuMu 下为 NOT_REQUIRED）。
"""
import json
import sys

sys.path.insert(0, "/opt/muse")

import requests  # noqa: E402
from sqlmodel import Session, select  # noqa: E402

from core.db import MuseAttempt, engine  # noqa: E402
from platforms.muse import app_storage  # noqa: E402

MODULE = "http://127.0.0.1:18081"
BASE = "https://hatch-api.meta.ai"
TARGET = sys.argv[1] if len(sys.argv) > 1 else "44wpc0b4uw@fluix.qzz.io"

# 本机 MuMu 的实际取值
MUMU = {
    "device_id": "3b25749b-d2d1-4a55-9102-6dc8396b449c",
    "android_id": "d64f11798606588d",
    "family_id": "1162EEBC-24EC-4FE4-A211-37B1985D42F9",
    "machine_id": "06kRa2G4CXSx8hHxuZoe1496",
    "ua": ("Dalvik/2.1.0 (Linux; U; Android 12; NTH-AN00 Build/6c68859.1) "
           "[FBAN/AuraForAndroid;FBAV/18.0.0.8.161;FBPN/com.facebook.aura;"
           "FBLC/zh_CN_%23Hans;FBBV/1125345678;FBCR/CHINA+MOBILE;FBMF/HONOR;"
           "FBBD/HONOR;FBDV/NTH-AN00;FBSV/12;FBCA/x86:armeabi-v7a;"
           "FBDM/{density=3.0,width=1080,height=1920};]"),
}


def query(token, profile, path="/hatch/age_verification/status"):
    headers = {"Accept": "application/json", "X-API-Version": "1.0.0",
               "Authorization": "Bearer " + token,
               "User-Agent": profile["ua"],
               "X-FB-Device-ID": profile["device_id"],
               "X-ANDROID-ID": profile["android_id"],
               "X-FB-Family-Device-Id": profile["family_id"],
               "X-FB-Integrity-Machine-Id": profile["machine_id"],
               "X-Meta-USDID": "", "X-Meta-USDID-Missing": "1"}
    resp = requests.post(MODULE + "/forward",
                         json={"url": BASE + path, "method": "GET",
                               "headers": headers, "body": ""},
                         timeout=45, proxies={"http": None, "https": None})
    result = resp.json().get("result", "")
    if "|" not in result:
        return result[:80]
    body = result.split("|", 1)[1]
    try:
        data = json.loads(body)
        return f'{data.get("state")} methods={data.get("methods")}'
    except Exception:  # noqa: BLE001
        return body[:100]


with Session(engine) as session:
    rows = session.exec(select(MuseAttempt)).all()
row = next((r for r in rows if r.email == TARGET), None)
if row is None:
    print("找不到账号:", TARGET)
    raise SystemExit(1)

credentials = app_storage.recoverable_credentials(row) or {}
public = json.loads(row.public_json or "{}") if row.public_json else {}
server_identity = public.get("device_identity") or {}
token = credentials.get("abra_access_token") or ""

server_profile = {
    "device_id": public.get("device_id") or row.device_id or "",
    "android_id": server_identity.get("X-ANDROID-ID", ""),
    "family_id": server_identity.get("X-FB-Family-Device-Id", ""),
    "machine_id": server_identity.get("X-FB-Integrity-Machine-Id", ""),
    "ua": server_identity.get("User-Agent", ""),
}

print("账号:", row.email)
print()
profiles = {
    "A 服务器身份（基线）": server_profile,
    "B 完全 MuMu 身份": MUMU,
    "C 服务器 device_id + MuMu 其余": {**MUMU, "device_id": server_profile["device_id"]},
    "D 服务器 device_id/android/machine + MuMu UA": {
        **server_profile, "ua": MUMU["ua"]},
    "E 服务器 device_id + MuMu UA/family/机器码": {
        **MUMU, "device_id": server_profile["device_id"],
        "android_id": server_profile["android_id"],
        "machine_id": server_profile["machine_id"]},
}
for label, profile in profiles.items():
    print(f"{label:46} -> {query(token, profile)}")
