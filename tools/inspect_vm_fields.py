"""看一个可用账号的完整 activation_statuses 响应，找出 vm_ws_url 等缺失字段的真实位置。"""
import json
import sys
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

from sqlmodel import Session, select  # noqa: E402

from core.db import MuseAttempt, engine  # noqa: E402
from platforms.muse import app_storage, live_state  # noqa: E402


def main() -> int:
    with Session(engine) as session:
        rows = [r for r in session.exec(select(MuseAttempt)).all() if r.created_at]
    rows.sort(key=lambda r: r.created_at, reverse=True)

    target = None
    for row in rows:
        public = json.loads(row.public_json or "{}")
        if (public.get("activation_snapshot") or {}).get("has_provisioned_vm") is True:
            target = row
            break
    if target is None:
        print("没有可用账号")
        return 1

    credentials = app_storage.recoverable_credentials(target) or {}
    public = json.loads(target.public_json or "{}")
    device_id = public.get("device_id") or target.device_id or ""
    headers = {"Accept": "application/json", "X-API-Version": "1.0.0",
               "Authorization": "Bearer " + (credentials.get("abra_access_token") or ""),
               **(public.get("device_identity") or {})}

    print(f"账号: {target.email}\n")
    body = live_state._call(headers, "/hatch/activation_statuses",
                            f"?device_id={device_id}" if device_id else "") or {}
    print("activation_statuses 返回的全部键：")
    for key, value in body.items():
        text = json.dumps(value, ensure_ascii=False) if not isinstance(value, str) else value
        if len(text) > 200:
            text = text[:200] + "…"
        print(f"  {key:34} = {text}")

    # VM 相关接口
    print("\n尝试读 VM 列表：")
    vm = live_state._call(headers, "/hatch/vm", "") or {}
    if vm:
        print("  /hatch/vm →", json.dumps(vm, ensure_ascii=False)[:400])
    else:
        print("  /hatch/vm 无返回或不存在")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
