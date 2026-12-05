"""用本机 MuMu 的设备身份查询指定账号的年龄/条款/激活状态，与服务器身份结果对照。"""
import json
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

import requests  # noqa: E402

MODULE = "http://127.0.0.1:18081"
BASE = "https://hatch-api.meta.ai"
TOKENS = Path(r"D:/systemCache/tokens.json")


def local_device():
    resp = requests.get(MODULE + "/device", timeout=20, proxies={"http": None, "https": None})
    return resp.json()


def query(path, token, device, extra_query=""):
    headers = {"Accept": "application/json", "X-API-Version": "1.0.0",
               "Authorization": "Bearer " + token}
    # 设备身份头用 MuMu 模块回报的真实值
    headers["X-FB-Device-ID"] = device.get("device_id", "")
    headers["User-Agent"] = device.get("user_agent", "")
    for key, value in (device.get("headers") or {}).items():
        headers.setdefault(key, value)
    resp = requests.post(MODULE + "/forward",
                         json={"url": BASE + path + extra_query, "method": "GET",
                               "headers": headers, "body": ""},
                         timeout=45, proxies={"http": None, "https": None})
    result = resp.json().get("result", "")
    if "|" not in result:
        return None, result[:100]
    status, text = result.split("|", 1)
    try:
        return int(status), json.loads(text)
    except Exception:  # noqa: BLE001
        return int(status), text[:140]


def main() -> int:
    data = json.loads(TOKENS.read_text(encoding="utf-8"))
    device = local_device()
    print("MuMu 设备身份:")
    print("  device_id:", device.get("device_id"))
    print("  模块回报的 headers 键:", sorted((device.get("headers") or {}).keys()))
    print()

    for email, payload in data.items():
        print(f"=== {email} ===")
        token = payload.get("abra") or ""
        print(f"  服务器端记录的 device_id : {payload.get('server_device_id')}")
        print(f"  本机 device_id           : {device.get('device_id')}")
        status, age = query("/hatch/age_verification/status", token, device)
        print(f"  [MuMu 身份] age        {status} "
              f"state={age.get('state') if isinstance(age, dict) else age} "
              f"methods={age.get('methods') if isinstance(age, dict) else ''}")
        status, tos = query("/hatch/tos_status", token, device)
        print(f"  [MuMu 身份] tos        {status} "
              f"accepted={tos.get('has_accepted_tos') if isinstance(tos, dict) else tos}")
        query_str = f"?device_id={device.get('device_id')}"
        status, act = query("/hatch/activation_statuses", token, device, query_str)
        if isinstance(act, dict):
            print(f"  [MuMu 身份] activation {status} waitlist={act.get('waitlist_status')} "
                  f"hatch={act.get('has_hatch_access')} vm={act.get('has_provisioned_vm')} "
                  f"completed={act.get('has_completed_activation')}")
        else:
            print(f"  [MuMu 身份] activation {status} {str(act)[:90]}")
        status, prof = query("/hatch/viewer/profile", token, device)
        print(f"  [MuMu 身份] profile    {status} {str(prof)[:80]}")
        print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
