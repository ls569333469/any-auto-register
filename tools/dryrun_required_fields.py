"""dry-run：不实际注册，只构造请求体，验证必填字段是否都带上。"""
import sys
from datetime import date
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

from platforms.muse.app_protocol import (  # noqa: E402
    AppContext, InteractionCapabilities, MuseAppClient, build_os_age_range,
)


def main() -> int:
    client = MuseAppClient(
        proxy_url="",
        context=AppContext("TEST-DEVICE-UUID", "TEST-WATERFALL"),
        transport="tigon",
        send_region=True,
    )
    client._token = "TEST-TOKEN"

    captured = {}

    def fake_post(stage, payload, completion=False):
        captured[stage] = dict(payload)
        if stage == "send_otp":
            return {"flow": "register", "has_muse_account": False,
                    "registration_state": "otp_sent", "auth_state": "AS"}
        return {}

    client._post = fake_post
    client.state = "started"
    try:
        client.send_otp("probe@example.com", "JP")
    except Exception as exc:  # noqa: BLE001
        print("send_otp 异常（预期可能）:", type(exc).__name__)

    REQUIRED = {
        "send_otp": ["contact_point", "region"],
        "register_completion": ["completion_handle", "contact_point", "region",
                                "date_of_birth", "tos_content_version"],
    }
    for stage, required in REQUIRED.items():
        body = captured.get(stage) or {}
        if not body:
            continue
        missing = [f for f in required if f not in body]
        print(f"\n{stage}:")
        print("  实发字段:", sorted(body))
        print("  缺失必填:", missing or "无 ✅")
        if "region" in body:
            print("  region =", body["region"])

    print("\nos_age_range 示例:", build_os_age_range(date(1990, 5, 20)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
