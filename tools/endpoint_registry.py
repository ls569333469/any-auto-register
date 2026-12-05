"""从 StefiHatchPath 生成完整接口注册表，并与「我们代码/HAR 实际调用」交叉比对。

输出：docs/40-MUSE-ENDPOINT-REGISTRY.md + outputs/muse-endpoints.csv
规则：任何动作都必须能映射到 ActivationState 的某个状态转移；否则视为噪声，不做。
"""
from __future__ import annotations

import csv
import glob
import json
import re
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
SOURCES = Path(r"C:/Users/ls569/Documents/deepseek-harness/default-workspace/muse-re/out/sources")
STEPI = SOURCES / "com/facebook/aura/network/api/StefiHatchPath.java"

# 状态机里「客户端下一步」→ 相关接口（来自 ACCOUNT-STATE-MAP §4）
STATE_MAP = {
    "RETOS": ["/hatch/accept_tos"],
    "REQUEST_WAITLIST": ["/hatch/waitlist/join"],
    "ALREADY_WAITLISTED": [],
    "LIMITED_WAITLIST": [],
    "REQUEST_INVITE_CODE": ["/hatch/invite_code/redeem"],
    "GEO_BLOCKED": [],
    "NO_ACCESS": [],
    "NDA": [],
    "BLOCKED": [],
    "AGE_VERIFICATION": ["/hatch/age_verification/start", "/hatch/age_verification/submit",
                         "/hatch/checkout/init", "/hatch/checkout/finalize"],
    "DISCLOSURE_ToS": ["/hatch/accept_tos"],
    "WEARABLES_LINKING": ["/hatch/wearables/link", "/hatch/wearables/complimentary_offer"],
    "NAME_REQUIRED": ["/hatch/auth/register_completion_linked"],
    "CONFIDENTIAL_VM_SETUP": ["/hatch/cvm-chip-selection", "/hatch/lease_vm"],
    "VM_PROVISIONING": ["/hatch/vm/wake"],
    "FULLY_ACTIVATED": [],
}


def apk_paths() -> list[tuple[str, str]]:
    """从 StefiHatchPath 提取 (路径, 内部类名)。"""
    text = STEPI.read_text(encoding="utf-8", errors="ignore")
    rows = []
    current_class = ""
    for line in text.splitlines():
        match_class = re.search(r"public static final class (\w+)", line)
        if match_class:
            current_class = match_class.group(1)
        match_path = re.search(r'String value = "(/hatch/[^"]+)"', line)
        if match_path:
            rows.append((match_path.group(1), current_class))
    return rows


def har_usage() -> dict[str, int]:
    used: dict[str, int] = {}
    for path in glob.glob(str(PROJECT / "outputs/har/*.har")):
        try:
            data = json.load(open(path, encoding="utf-8"))
        except Exception:  # noqa: BLE001
            continue
        for entry in data["log"]["entries"]:
            url = entry["request"]["url"]
            if "/hatch/" in url:
                key = "/hatch/" + url.split("/hatch/", 1)[1].split("?")[0].rstrip("/")
                used[key] = used.get(key, 0) + 1
    return used


def code_usage() -> dict[str, int]:
    blob = "\n".join(
        p.read_text(encoding="utf-8", errors="ignore")
        for pattern in ("platforms/muse/*.py", "api/*.py", "core/*.py", "tools/*.py")
        for p in PROJECT.glob(pattern)
    )
    counts: dict[str, int] = {}
    for match in re.finditer(r'"(/hatch/[A-Za-z0-9_/\-]+)"', blob):
        key = match.group(1)
        counts[key] = counts.get(key, 0) + 1
    return counts


def states_of(path: str) -> list[str]:
    hits = []
    for state, paths in STATE_MAP.items():
        for candidate in paths:
            if candidate == path or candidate.startswith(path.rstrip("/") + "/"):
                hits.append(state)
    return hits


def main() -> int:
    declared = apk_paths()
    used = har_usage()
    coded = code_usage()

    rows = []
    for path, owner in declared:
        states = states_of(path)
        if used.get(path, 0) > 0:
            verdict = "已使用"
        elif coded.get(path, 0) > 0:
            verdict = "代码引用"
        elif states:
            verdict = "状态机需要"
        else:
            verdict = "未使用"
        rows.append({
            "path": path,
            "owner_class": owner,
            "har_calls": used.get(path, 0),
            "code_refs": coded.get(path, 0),
            "state_step": ",".join(states) if states else "-",
            "verdict": verdict,
        })
    rows.sort(key=lambda r: (r["verdict"], r["path"]))

    out_csv = PROJECT / "outputs" / "muse-endpoints.csv"
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    with out_csv.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    total = len(rows)
    counts = {}
    for row in rows:
        counts[row["verdict"]] = counts.get(row["verdict"], 0) + 1
    print(f"接口总数 {total}")
    for key, value in counts.items():
        print(f"  {key:8} {value}")

    print("\n=== 状态机需要但从未调用（待补） ===")
    for row in rows:
        if row["state_step"] != "-" and row["har_calls"] == 0:
            print(f"  {row['path']:44} 状态={row['state_step']:24} 代码引用={row['code_refs']}")

    print("\n=== 未使用且不属状态机（不做） ===")
    for row in rows:
        if row["verdict"] == "未使用":
            print(f"  {row['path']}")
    print("\nCSV:", out_csv)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
