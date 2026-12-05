"""批量注册 CLI：创建批次并跟踪进度（参数全可自定义，便于反复测试）。

示例：
  python tools/muse_batch_cli.py --count 1 --interval 60
  python tools/muse_batch_cli.py --count 3 --concurrency 1 --interval 600 --activate 1
  python tools/muse_batch_cli.py --list
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

import requests  # noqa: E402

API = "http://127.0.0.1:8000"
NO_PROXY = {"http": None, "https": None}


def fetch(path: str, method: str = "GET", payload: dict | None = None):
    resp = requests.request(method, API + path, json=payload, timeout=60, proxies=NO_PROXY)
    resp.raise_for_status()
    return resp.json()


def main() -> int:
    parser = argparse.ArgumentParser(description="Muse 批量注册 CLI")
    parser.add_argument("--list", action="store_true", help="列出批次")
    parser.add_argument("--id", type=int, help="跟踪指定批次")
    parser.add_argument("--count", type=int, default=None)
    parser.add_argument("--concurrency", type=int, default=None)
    parser.add_argument("--interval", type=int, default=None, help="提交间隔（秒）")
    parser.add_argument("--timeout", type=int, default=None, help="单任务超时（秒）")
    parser.add_argument("--retry", type=int, default=None)
    parser.add_argument("--max-failures", type=int, default=None)
    parser.add_argument("--start-delay", type=int, default=None)
    parser.add_argument("--year-min", type=int, default=None)
    parser.add_argument("--year-max", type=int, default=None)
    parser.add_argument("--activate", type=int, default=None)
    parser.add_argument("--auto-profile", type=int, default=None)
    parser.add_argument("--auto-terms", type=int, default=None)
    parser.add_argument("--set-name", type=int, default=None)
    parser.add_argument("--stop-on-gate", type=int, default=None)
    parser.add_argument("--transport", default=None)
    parser.add_argument("--attest-mode", default=None)
    parser.add_argument("--otp-mode", default=None)
    parser.add_argument("--ua-profile", default=None,
                        help='JSON: {"FBDV":"SM-S918B","FBMF":"samsung","FBBD":"samsung","FBCR":"SoftBank"}')
    parser.add_argument("--send-region", type=int, default=None,
                        help="1=按 APK 上送 region，0=省略")
    parser.add_argument("--proxy", default=None)
    parser.add_argument("--preset", default="",
                        help="fast / balanced / safe")
    parser.add_argument("--watch", type=int, default=0, help="轮询秒数，0 表示不等")
    args = parser.parse_args()

    if args.list:
        data = fetch("/api/muse/batches?limit=20")
        for item in data.get("items", []):
            print(f"#{item['id']} {item['state']} 成功 {item['success']}/{item['params'].get('count')} "
                  f"间隔 {item['params'].get('interval_seconds')}s 命中 {item['gated']} 失败 {item['failed']}")
        return 0

    if args.id:
        summary = fetch(f"/api/muse/batches/{args.id}")
        print(json.dumps(summary, ensure_ascii=False, indent=2)[:800])
        return 0

    params: dict = {"preset": args.preset or None}

    def put(key: str, value):
        if value is not None:
            params[key] = value

    put("count", args.count)
    put("concurrency", args.concurrency)
    put("interval_seconds", args.interval)
    put("timeout_seconds", args.timeout)
    put("retry_times", args.retry)
    put("max_failures", args.max_failures)
    put("start_delay_seconds", args.start_delay)
    put("birth_year_min", args.year_min)
    put("birth_year_max", args.year_max)
    put("activate", None if args.activate is None else bool(args.activate))
    put("auto_profile", None if args.auto_profile is None else bool(args.auto_profile))
    put("auto_terms", None if args.auto_terms is None else bool(args.auto_terms))
    put("set_assistant_name", None if args.set_name is None else bool(args.set_name))
    put("stop_on_age_gate", None if args.stop_on_gate is None else bool(args.stop_on_gate))
    put("transport", args.transport)
    put("attest_mode", args.attest_mode)
    put("otp_mode", args.otp_mode)
    put("muse_send_region", None if args.send_region is None else bool(args.send_region))
    put("muse_ua_profile", args.ua_profile)
    put("proxy", args.proxy)
    created = fetch("/api/muse/batches", "POST", {"params": params, "autostart": True})
    print(f"批次 #{created['id']} 已创建：目标 {created['params']['count']} 单，"
          f"间隔 {created['params']['interval_seconds']}s，并发 {created['params']['concurrency']}")

    if args.watch:
        deadline = time.time() + args.watch
        last = None
        while time.time() < deadline:
            time.sleep(10)
            summary = fetch(f"/api/muse/batches/{created['id']}")
            line = (f"#{summary['id']} {summary['state']} 成功 {summary['success']}/"
                    f"{summary['params']['count']} 命中 {summary['gated']} 失败 {summary['failed']}")
            if line != last:
                print("  " + line, flush=True)
                last = line
            if summary["state"] in ("finished", "stopped", "failed"):
                break
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
