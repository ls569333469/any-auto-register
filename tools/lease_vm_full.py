"""按 APK 的完整租约链路执行 lease_vm，验证「候审」是否由我们请求字段缺失造成。

APK 证据（gateway 包）：
- LeaseVmRequestJson(int hatchling_vm_type, boolean notary_token, String device_id,
                     String attestation_request_id, VmLeaseAttestationJson attestation)
- 客户端调用：new LeaseVmRequestJson(wire, true, deviceId, requestId, attestation)   ← notary_token 恒为 true
- 需证明时先 POST /hatch/vm_lease_attestation/challenge
    body: {device_id, hatchling_vm_type, lease_operation, lease_request_id}
    返回: {attestation_request: {challenge, key_alias, request_id}}

用法：python tools/lease_vm_full.py <email片段>
"""
import json
import sys
import uuid
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

import requests  # noqa: E402
from sqlmodel import Session, select  # noqa: E402

from core.db import MuseAttempt, engine  # noqa: E402
from platforms.muse import app_storage, attestation_local  # noqa: E402

MODULE = "http://127.0.0.1:18081"
BASE = "https://hatch-api.meta.ai"
NO_PROXY = {"http": None, "https": None}
EMAIL = sys.argv[1]


def call(headers, method, path, payload=None):
    resp = requests.post(MODULE + "/forward",
                         json={"url": BASE + path, "method": method,
                               "headers": headers,
                               "body": json.dumps(payload or {}, ensure_ascii=False)},
                         timeout=60, proxies=NO_PROXY)
    result = resp.json().get("result", "")
    if "|" not in result:
        return -1, {}
    head, text = result.split("|", 1)
    try:
        return int(head.strip()), json.loads(text)
    except Exception:  # noqa: BLE001
        return int(head.strip()), {"_raw": text[:150]}


def main() -> int:
    with Session(engine) as session:
        rows = session.exec(select(MuseAttempt)).all()
    row = next(r for r in rows if EMAIL in (r.email or ""))
    credentials = app_storage.recoverable_credentials(row) or {}
    public = json.loads(row.public_json or "{}")
    identity = public.get("device_identity") or {}
    device_id = str(public.get("device_id") or row.device_id or "").upper()
    token = credentials.get("abra_access_token") or ""
    headers = {"Accept": "application/json", "X-API-Version": "1.0.0",
               "Authorization": "Bearer " + token, **identity}

    print("账号:", row.email, "| device:", device_id[:12], "…")

    # 1) 旧写法（只发 hatchling_vm_type）作为对照
    code, body = call(headers, "POST", "/hatch/lease_vm", {"hatchling_vm_type": 0})
    print("\n[对照] 只发 hatchling_vm_type →", code,
          "vm_list=", len(body.get("vm_list") or []) if isinstance(body, dict) else 0,
          "|", (body.get("error_title") if isinstance(body, dict) else "") or "")

    # 2) 完整写法：notary_token=true + device_id
    lease_request_id = str(uuid.uuid4())
    payload = {"hatchling_vm_type": 0, "notary_token": True, "device_id": device_id}
    code, body = call(headers, "POST", "/hatch/lease_vm", payload)
    vms = body.get("vm_list") if isinstance(body, dict) else None
    print("[完整] +notary_token+device_id →", code,
          "vm_list=", len(vms) if isinstance(vms, list) else 0,
          "|", (body.get("error_title") if isinstance(body, dict) else "") or "",
          "| 需证明=", (body.get("vm_lease_attestation_requested") if isinstance(body, dict) else None))

    # 3) 若服务端要求证明 → 走 challenge + 本地签 proof
    if isinstance(body, dict) and body.get("vm_lease_attestation_requested"):
        code, challenge_body = call(headers, "POST", "/hatch/vm_lease_attestation/challenge",
                                    {"device_id": device_id, "hatchling_vm_type": 0,
                                     "lease_operation": "LEASE_VM",
                                     "lease_request_id": lease_request_id})
        print("\nchallenge →", code, json.dumps(challenge_body, ensure_ascii=False)[:160])
        request = (challenge_body or {}).get("attestation_request") or {}
        if request.get("challenge"):
            attestation = attestation_local.build(request["challenge"], request["challenge"])
            code, body = call(headers, "POST", "/hatch/lease_vm",
                              {**payload,
                               "attestation_request_id": request.get("request_id"),
                               "attestation": attestation})
            vms = body.get("vm_list") if isinstance(body, dict) else None
            print("lease(带证明) →", code, "vm_list=", len(vms) if isinstance(vms, list) else 0,
                  "|", (body.get("error_title") if isinstance(body, dict) else "") or "")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
