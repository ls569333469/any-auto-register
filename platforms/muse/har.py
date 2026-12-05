"""最小可用的 HAR 1.2 录制器：把 Muse 每一步请求写成标准 HAR，便于与 MuMu 对比。

用法：
    recorder = HarRecorder(directory, name)
    recorder.add(method="POST", url=..., request_headers={...}, request_body="...",
                 status=201, response_headers={...}, response_text="...",
                 started=datetime, elapsed_ms=123)
    recorder.save()
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path


def _headers_list(headers: dict | None) -> list[dict]:
    return [{"name": str(key), "value": str(value)} for key, value in (headers or {}).items()]


def _query_list(url: str) -> list[dict]:
    if "?" not in url:
        return []
    query = url.split("?", 1)[1]
    items = []
    for pair in query.split("&"):
        if not pair:
            continue
        key, _, value = pair.partition("=")
        items.append({"name": key, "value": value})
    return items


class HarRecorder:
    def __init__(self, directory: str | Path, name: str, creator: str = "snow-muse",
                 override_headers: dict | None = None):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.path = self.directory / f"{name}.har"
        self.entries: list[dict] = []
        self.creator = creator
        # 设备侧最终生效的头（tigon 模块注入的 UA / X-FB-*），覆盖同名项
        self.override_headers = dict(override_headers or {})

    def add(self, *, method: str, url: str, request_headers: dict | None,
            request_body: str | None, status: int | None,
            response_headers: dict | None, response_text: str | None,
            started: datetime | None = None, elapsed_ms: float = 0) -> None:
        started_at = started or datetime.now(timezone.utc)
        merged_headers = dict(request_headers or {})
        merged_headers.update(self.override_headers)
        text = (response_text or "")[:20000]
        entry = {
            "startedDateTime": started_at.isoformat(),
            "time": round(float(elapsed_ms), 1),
            "request": {
                "method": method.upper(),
                "url": url,
                "httpVersion": "HTTP/1.1",
                "headers": _headers_list(merged_headers),
                "queryString": _query_list(url),
                "cookies": [],
                "headersSize": -1,
                "bodySize": len(request_body or ""),
            },
            "response": {
                "status": status if status is not None else 0,
                "statusText": "",
                "httpVersion": "HTTP/1.1",
                "headers": _headers_list(response_headers),
                "cookies": [],
                "content": {
                    "size": len(text),
                    "mimeType": (response_headers or {}).get("Content-Type", "application/json"),
                    "text": text,
                },
                "redirectURL": "",
                "headersSize": -1,
                "bodySize": len(text),
            },
            "cache": {},
            "timings": {"send": 0, "wait": round(float(elapsed_ms), 1), "receive": 0},
        }
        if request_body:
            entry["request"]["postData"] = {
                "mimeType": merged_headers.get("Content-Type", "application/json"),
                "text": request_body[:20000],
            }
        self.entries.append(entry)
        self.save()

    def save(self) -> None:
        payload = {
            "log": {
                "version": "1.2",
                "creator": {"name": self.creator, "version": "1.0"},
                "pages": [{
                    "startedDateTime": self.entries[0]["startedDateTime"] if self.entries
                    else datetime.now(timezone.utc).isoformat(),
                    "id": "muse",
                    "title": self.path.stem,
                }],
                "entries": self.entries,
            }
        }
        self.path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
