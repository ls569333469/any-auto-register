"""逐字段对照：成功账号与年龄门账号的 register_completion 请求。

对象：
  成功   9kxc1dhu3n@dbker.com  05:04:12
  年龄门 qjmczg4a44@dbker.com  05:05:31
"""
import glob
import json
import os
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
HAR_DIR = PROJECT / "outputs" / "har"
A = "9kxc1dhu3n"
B = "qjmczg4a44"


def find(email: str, endpoint: str = "register_completion"):
    for path in sorted(HAR_DIR.glob("*.har"), key=os.path.getmtime, reverse=True):
        if email not in path.name:
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            continue
        for e in (data.get("log") or {}).get("entries") or []:
            if endpoint in (e.get("request") or {}).get("url", ""):
                return path.name, e
    return "", None


def parse(entry):
    req = entry.get("request") or {}
    resp = entry.get("response") or {}
    headers = {h.get("name", ""): h.get("value", "") for h in req.get("headers") or []}
    body_text = (req.get("postData") or {}).get("text") or "{}"
    try:
        body = json.loads(body_text)
    except Exception:  # noqa: BLE001
        body = {"_raw": body_text[:400]}
    return headers, body, resp


def show(key, va, vb):
    sa = json.dumps(va, ensure_ascii=False) if not isinstance(va, str) else va
    sb = json.dumps(vb, ensure_ascii=False) if not isinstance(vb, str) else vb
    same = "  " if sa == sb else "≠≠"
    print(f"{same} {key}")
    print(f"     成功: {sa[:150]}")
    print(f"     年龄门: {sb[:150]}")


def main() -> int:
    fa, ea = find(A)
    fb, eb = find(B)
    print(f"成功  : {fa[:60]}")
    print(f"年龄门: {fb[:60]}")
    if not ea or not eb:
        print("缺样本")
        return 1
    ha, ba, ra = parse(ea)
    hb, bb, rb = parse(eb)

    print()
    print("=" * 78)
    print("状态")
    print("=" * 78)
    print(f"  成功   register_completion → {ra.get('status')}")
    print(f"  年龄门 register_completion → {rb.get('status')}")

    print()
    print("=" * 78)
    print("请求体逐字段（含 os_age_range）")
    print("=" * 78)
    for key in sorted(set(ba) | set(bb)):
        show(key, ba.get(key, "(缺)"), bb.get(key, "(缺)"))

    print()
    print("=" * 78)
    print("请求头逐字段")
    print("=" * 78)
    for key in sorted(set(ha) | set(hb)):
        va, vb = ha.get(key, "(缺)"), hb.get(key, "(缺)")
        if key.lower() == "authorization":
            va, vb = str(va)[:14] + "…", str(vb)[:14] + "…"
        show(key, va, vb)

    print()
    print("=" * 78)
    print("两个请求体是否完全相同（除 token/waterfall 外）")
    print("=" * 78)
    diff = [k for k in set(ba) | set(bb) if ba.get(k) != bb.get(k)]
    print(f"  差异字段: {diff or '无'}")

    # os_age_range 单独展开
    for label, body in (("成功", ba), ("年龄门", bb)):
        raw = body.get("os_age_range")
        if isinstance(raw, str):
            try:
                print(f"\n  [{label}] os_age_range 解析:")
                print(f"    {json.dumps(json.loads(raw), ensure_ascii=False)}")
            except Exception:  # noqa: BLE001
                print(f"\n  [{label}] os_age_range 原文: {raw[:200]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
