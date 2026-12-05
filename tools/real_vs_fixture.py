"""按「真实账号 vs 测试夹具(example.test)」拆分状态码，识别哪些结论来自真实流量。"""
import collections
import glob
import json
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")


def is_fixture(request_text: str) -> bool:
    return "example.test" in request_text or "TEST-DEVICE-ID" in request_text or '"handle"' in request_text


def main() -> int:
    stat = {"真实": collections.Counter(), "夹具": collections.Counter()}
    per_path = collections.defaultdict(lambda: collections.defaultdict(collections.Counter))
    for path in glob.glob(str(PROJECT / "outputs/har/*.har")):
        try:
            data = json.load(open(path, encoding="utf-8"))
        except Exception:  # noqa: BLE001
            continue
        for entry in data["log"]["entries"]:
            url = entry["request"]["url"]
            if "/hatch/" not in url:
                continue
            text = (entry["request"].get("postData") or {}).get("text", "")
            kind = "夹具" if is_fixture(text) else "真实"
            code = entry["response"]["status"]
            key = "/hatch/" + url.split("/hatch/", 1)[1].split("?")[0].rstrip("/")
            stat[kind][code] += 1
            per_path[key][kind][code] += 1

    for kind in ("真实", "夹具"):
        print(f"\n== {kind}请求状态码分布（共 {sum(stat[kind].values())} 次）")
        for code, count in stat[kind].most_common():
            print(f"   {code}: {count}")

    print("\n== 各接口：真实 vs 夹具")
    for key in sorted(per_path):
        real = dict(per_path[key]["真实"])
        fake = dict(per_path[key]["夹具"])
        if real or fake:
            print(f"  {key:40} 真实={real or '{}':22} 夹具={fake}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
