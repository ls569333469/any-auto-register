"""Minimal auth/start probe against hatch-api.meta.ai.

Compares the observed app request shape with what this project sends:
  app   : POST /hatch/auth/start, headers Accept + X-API-Version,
          body {"device_id": UPPER, "waterfall_id": uuid}
  python: same URL/body, plus User-Agent / Content-Type on top.

Run with --transport requests or --transport httpx_h2 to compare HTTP/1.1 vs HTTP/2.
"""

from __future__ import annotations

import argparse
import json
import uuid
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from platforms.muse.app_transport import create_transport  # noqa: E402
from core.config_store import config_store  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--transport", default="httpx_h2", choices=["requests", "httpx_h2"])
    parser.add_argument("--proxy", default="")
    parser.add_argument("--device-id", default="")
    parser.add_argument("--with-ua", action="store_true", help="send User-Agent like the project does")
    args = parser.parse_args()

    cfg = config_store.get_all()
    proxy = args.proxy or cfg.get("shifter_proxy_url") or cfg.get("proxy_url") or ""
    if not proxy:
        print(json.dumps({"error": "no proxy configured (shifter_proxy_url empty)"}, ensure_ascii=False))
        return 2

    from core.proxy_utils import build_requests_proxy_config
    proxies = build_requests_proxy_config(proxy)
    transport = create_transport(args.transport, proxies, None)

    device_id = args.device_id or ("54034D9C-5A74-4F0B-B172-B2C5698E9703")
    body = {"device_id": device_id.strip().upper(), "waterfall_id": str(uuid.uuid4())}

    headers = {"Accept": "application/json", "X-API-Version": "1.0.0"}
    if args.with_ua:
        headers["User-Agent"] = "Muse/1062301896 (Android 12)"
        headers["Content-Type"] = "application/json; charset=utf-8"

    url = "https://hatch-api.meta.ai/hatch/auth/start"
    result = {"transport": args.transport, "url": url, "body": body, "headers": sorted(headers)}
    try:
        with transport.post(url, json=body, headers=headers, proxies=dict(proxies),
                            timeout=(10, 30), stream=True, allow_redirects=False) as response:
            status = response.status_code
            result["http_status"] = status
            try:
                payload = response.json()
            except ValueError:
                payload = None
            result["response_type"] = payload.get("type") if isinstance(payload, dict) else None
            result["response_keys"] = sorted(payload) if isinstance(payload, dict) else None
            if isinstance(payload, dict):
                # never echo tokens/handles; only short scalar diagnostics
                for k in ("type", "message", "code"):
                    if isinstance(payload.get(k), str):
                        result["diag_" + k] = payload[k][:200]
    except Exception as exc:  # noqa: BLE001
        result["error"] = type(exc).__name__ + ": " + str(exc)[:300]

    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
