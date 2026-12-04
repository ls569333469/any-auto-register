"""对已注册账号执行激活链路：accept_tos -> waitlist/join -> viewer/name，然后复查。

用法：
    cd /opt/muse && ./.venv/bin/python activate.py            # 全部账号
    cd /opt/muse && ./.venv/bin/python activate.py <email>  # 单个账号
"""
import json
import sys

sys.path.insert(0, "/opt/muse")

import requests  # noqa: E402
from sqlmodel import Session, select  # noqa: E402

from core.db import MuseAttempt, engine  # noqa: E402
from platforms.muse import app_storage  # noqa: E402
from platforms.muse.app_transport import build_device_identity  # noqa: E402

MODULE = "http://127.0.0.1:18081"
BASE = "https://hatch-api.meta.ai"


def call(method, path, token, identity, payload=None):
    headers = {"Accept": "application/json", "X-API-Version": "1.0.0",
               "Authorization": "Bearer " + token, **identity}
    body = json.dumps(payload) if payload is not None else ""
    request = {"url": BASE + path, "method": method, "headers": headers, "body": body}
    resp = requests.post(MODULE + "/forward", json=request, timeout=45,
                         proxies={"http": None, "https": None})
    result = resp.json().get("result", "")
    if "|" not in result:
        return None, result[:140]
    status, text = result.split("|", 1)
    try:
        return int(status), json.loads(text)
    except Exception:  # noqa: BLE001
        return int(status), text[:160]


def audit(token, identity, device_id):
    _, age = call("GET", "/hatch/age_verification/status", token, identity)
    _, tos = call("GET", "/hatch/tos_status", token, identity)
    _, act = call("GET", "/hatch/activation_statuses", token, identity,
                  params=None) if False else (
        None, None)
    url_params = {"device_id": device_id} if device_id else None
    headers = {"Accept": "application/json", "X-API-Version": "1.0.0",
               "Authorization": "Bearer " + token, **identity}
    target = BASE + "/hatch/activation_statuses"
    if url_params:
        target += "?device_id=" + device_id
    resp = requests.post(MODULE + "/forward",
                         json={"url": target, "method": "GET", "headers": headers, "body": ""},
                         timeout=45, proxies={"http": None, "https": None})
    result = resp.json().get("result", "")
    act = json.loads(result.split("|", 1)[1]) if "|" in result else {}
    return {
        "age": (age or {}).get("state") if isinstance(age, dict) else age,
        "tos_accepted": (tos or {}).get("has_accepted_tos") if isinstance(tos, dict) else None,
        "waitlist": act.get("waitlist_status"),
        "activation": act.get("has_completed_activation"),
        "hatch": act.get("has_hatch_access"),
        "vm": act.get("has_provisioned_vm"),
    }


def activate_one(row):
    credentials = app_storage.recoverable_credentials(row)
    if not credentials:
        print("  无凭据，跳过")
        return
    public = json.loads(row.public_json or "{}") if row.public_json else {}
    device_id = public.get("device_id") or row.device_id or ""
    identity = build_device_identity(device_id)
    token = credentials["abra_access_token"]

    print("  激活前:", json.dumps(audit(token, identity, device_id), ensure_ascii=False))

    # 1) 接受 TOS
    _, tos = call("GET", "/hatch/tos_status", token, identity)
    version = (tos or {}).get("disclosure_version") or "HATCH_ROW_v0"
    accepted = False
    for payload in (
        {"disclosure_version": version, "disclosure_entity": ""},
        {"disclosure_version": version},
        {"version": version},
    ):
        status, body = call("POST", "/hatch/accept_tos", token, identity, payload)
        print(f"  accept_tos {sorted(payload)} -> {status} {str(body)[:110]}")
        if status and 200 <= status < 300:
            accepted = True
            break
    print("  TOS 已接受" if accepted else "  TOS 未通过")

    # 2) 加入候补
    status, body = call("POST", "/hatch/waitlist/join", token, identity, {})
    print(f"  waitlist/join -> {status} {str(body)[:110]}")

    # 3) 设置名字：形状必须是 {first_name, last_name}（实测 204 成功，其它形状 400）
    name = None
    _, profile = call("GET", "/hatch/viewer/profile", token, identity)
    if isinstance(profile, dict):
        name = profile.get("name")
    if name:
        status, body = call("POST", "/hatch/viewer/name", token, identity,
                            {"first_name": name, "last_name": "Sato"})
        print(f"  viewer/name first_name={name} -> {status} {str(body)[:90]}")

    print("  激活后:", json.dumps(audit(token, identity, device_id), ensure_ascii=False))


def main() -> int:
    wanted = sys.argv[1] if len(sys.argv) > 1 else ""
    with Session(engine) as session:
        rows = session.exec(select(MuseAttempt)).all()
    for row in rows:
        if wanted and row.email != wanted:
            continue
        print(f"\n=== {row.email} ===")
        try:
            activate_one(row)
        except Exception as exc:  # noqa: BLE001
            print(f"  异常: {type(exc).__name__}: {str(exc)[:120]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
