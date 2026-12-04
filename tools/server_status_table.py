"""把 6 个账号的实时状态汇总成一张表（App 端真实响应）。"""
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


def call(path, token, identity, params=None):
    url = BASE + path
    if params:
        url += "?" + "&".join(f"{k}={v}" for k, v in params.items())
    headers = {"Accept": "application/json", "X-API-Version": "1.0.0",
               "Authorization": "Bearer " + token, **identity}
    payload = {"url": url, "method": "GET", "headers": headers, "body": ""}
    resp = requests.post(MODULE + "/forward", json=payload, timeout=45,
                         proxies={"http": None, "https": None})
    result = resp.json().get("result", "")
    if "|" not in result:
        return None
    try:
        return json.loads(result.split("|", 1)[1])
    except Exception:  # noqa: BLE001
        return None


with Session(engine) as session:
    rows = session.exec(select(MuseAttempt)).all()

header = f"{'邮箱':42}{'名字':8}{'年龄':14}{'TOS':7}{'waitlist':12}{'hatch':7}{'vm':6}{'激活'}"
print(header)
print("-" * len(header))
summary = []
for row in rows:
    credentials = app_storage.recoverable_credentials(row)
    if not credentials:
        continue
    public = json.loads(row.public_json or "{}") if row.public_json else {}
    device_id = public.get("device_id") or row.device_id or ""
    # 服务端状态是按「注册时那套设备身份」记录的：必须优先用存下来的身份，
    # 否则临时生成的 identity 会读到默认值（表现为 TOS=false / vm=false）。
    identity = public.get("device_identity") or build_device_identity(device_id)
    token = credentials["abra_access_token"]

    profile = call("/hatch/viewer/profile", token, identity) or {}
    age = call("/hatch/age_verification/status", token, identity) or {}
    tos = call("/hatch/tos_status", token, identity) or {}
    act = call("/hatch/activation_statuses", token, identity,
               params={"device_id": device_id} if device_id else None) or {}

    age_state = str(age.get("state") or "?")
    tos_accepted = "已接受" if tos.get("has_accepted_tos") else "未接受"
    waitlist = str(act.get("waitlist_status") or "none")
    hatch = "有" if act.get("has_hatch_access") else "无"
    vm = "有" if act.get("has_provisioned_vm") else "无"
    activation = "已完成" if act.get("has_completed_activation") else "未完成"
    name = str(profile.get("name") or "-")

    print(f"{row.email:42}{name:8}{age_state:14}{tos_accepted:7}{waitlist:12}{hatch:7}{vm:6}{activation}")
    summary.append({"email": row.email, "name": name, "age": age_state,
                    "tos": tos.get("has_accepted_tos"), "waitlist": waitlist,
                    "hatch": act.get("has_hatch_access"),
                    "vm": act.get("has_provisioned_vm")})

print()
print("统计:")
print("  age NOT_REQUIRED :", sum(1 for s in summary if s["age"] == "NOT_REQUIRED"), "/", len(summary))
print("  TOS 未接受       :", sum(1 for s in summary if not s["tos"]), "/", len(summary))
print("  waitlisted       :", sum(1 for s in summary if s["waitlist"] == "waitlisted"), "/", len(summary))
print("  hatch_access     :", sum(1 for s in summary if s["hatch"]), "/", len(summary))
