"""对比两台 MuMu 实例的设备身份四项（判断是否真正独立）。"""
import requests

NO = {"http": None, "https": None}


def main() -> int:
    for port, tag in ((18081, "旧实例 mumu1"), (18082, "新实例 mumu1-2")):
        try:
            data = requests.get(f"http://127.0.0.1:{port}/device", timeout=12, proxies=NO).json()
        except Exception as exc:  # noqa: BLE001
            print(f"{tag}: 不可用 {type(exc).__name__}")
            continue
        headers = data.get("headers") or {}
        ua = data.get("user_agent", "")
        model = ""
        for token in ("FBDV", "FBBD", "FBCR"):
            if token + "/" in ua:
                model += token + "=" + ua.split(token + "/")[1].split(";")[0] + " "
        print(f"{tag}:")
        print(f"   device_id  = {data.get('device_id')}")
        print(f"   android_id = {headers.get('X-ANDROID-ID')}")
        print(f"   machine    = {headers.get('X-FB-Integrity-Machine-Id')}")
        print(f"   fdid       = {headers.get('X-FB-Family-Device-Id')}")
        print(f"   UA 设备段  = {model.strip()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
