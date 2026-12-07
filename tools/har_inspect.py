"""分析 HAR：提取每个请求的路径 / 状态码 / 关键字段，用于新旧对照。

用法：
  python tools/har_inspect.py <har文件>          详细看一个
  python tools/har_inspect.py --today            汇总今天所有 HAR 的结果分布
"""
import json
import sys
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
HAR_DIR = PROJECT / "outputs" / "har"

# 关注这些端点
KEY_PATHS = (
    "restart", "send_otp", "confirm_otp", "register_completion",
    "accept_tos", "activation_statuses", "lease_vm", "fetch_vms",
)


def load(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def entries(data: dict) -> list:
    return (data.get("log") or {}).get("entries") or []


def summarize(path: Path) -> dict:
    """返回一个 HAR 的关键摘要。"""
    data = load(path)
    out = {"file": path.name, "size_kb": round(path.stat().st_size / 1024), "steps": []}
    for entry in entries(data):
        url = (entry.get("request") or {}).get("url", "")
        status = (entry.get("response") or {}).get("status")
        method = (entry.get("request") or {}).get("method")
        for key in KEY_PATHS:
            if key in url:
                body = ""
                content = (entry.get("response") or {}).get("content") or {}
                text = content.get("text") or ""
                if text:
                    try:
                        parsed = json.loads(text)
                        if isinstance(parsed, dict):
                            # 抓错误类型或关键状态
                            for field in ("type", "error", "registration_state",
                                          "ccv_status", "waitlist_status", "detail"):
                                if parsed.get(field):
                                    body = f"{field}={parsed[field]}"
                                    break
                    except Exception:  # noqa: BLE001
                        body = text[:60]
                out["steps"].append({"step": key, "method": method,
                                     "status": status, "note": body})
                break
    return out


def main() -> int:
    if "--today" in sys.argv:
        files = sorted(HAR_DIR.glob("*.har"), key=lambda p: p.stat().st_mtime, reverse=True)
        files = files[:40]
        print(f"最近 {len(files)} 个 HAR 的注册结果:\n")
        print(f"{'时间':12} {'邮箱':26} {'register_completion':22} {'403?':6}")
        print("-" * 74)
        for path in files:
            info = summarize(path)
            rc = next((s for s in info["steps"] if s["step"] == "register_completion"), None)
            import datetime as dt
            ts = dt.datetime.fromtimestamp(path.stat().st_mtime).strftime("%H:%M")
            email = path.stem.split("-", 1)[-1][-26:] if "-" in path.stem else path.stem[:26]
            if rc:
                status = rc["status"]
                note = rc["note"][:20]
                print(f"{ts:12} {email:26} {str(status) + ' ' + note:22} {'YES' if status == 403 else '':6}")
            else:
                print(f"{ts:12} {email:26} {'(无 register_completion)':22}")
        return 0

    if len(sys.argv) < 2:
        print("用法: har_inspect.py <har文件> | --today")
        return 1

    target = sys.argv[1]
    path = Path(target) if Path(target).is_file() else HAR_DIR / target
    if not path.is_file():
        print(f"找不到 {target}")
        return 1

    info = summarize(path)
    print(f"文件: {info['file']}  ({info['size_kb']} KB)")
    print()
    for step in info["steps"]:
        print(f"  {step['step']:22} {step['method']:5} → {step['status']}  {step['note']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
