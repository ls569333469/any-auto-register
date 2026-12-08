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
from datetime import datetime, timedelta, timezone
from pathlib import Path
from .evidence_redaction import redact_body, redact_headers, redact_url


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
                 override_headers: dict | None = None, evidence_sink=None):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.path = self.directory / f"{name}.har"
        self.entries: list[dict] = []
        self.creator = creator
        self.evidence_sink = evidence_sink
        # 兼容旧调用参数：仅保存设备快照，不能覆盖本次请求头。
        self.override_headers = dict(override_headers or {})

    def add(self, *, method: str, url: str, request_headers: dict | None,
            request_body: str | None, status: int | None,
            response_headers: dict | None, response_text: str | None,
            started: datetime | None = None, elapsed_ms: float = 0,
            http_version: str | None = None,
            request_source: str = "client_prepared",
            response_source: str = "unknown") -> None:
        duration = max(0.0, float(elapsed_ms))
        started_at = started or (datetime.now(timezone.utc) - timedelta(milliseconds=duration))
        # 先持久化完整材料，再形成脱敏投影；密文写入失败时不落明文回退。
        evidence_reference = None
        if self.evidence_sink is not None:
            evidence_reference = self.evidence_sink({
                "stage": "har_exchange", "method": method, "url": url,
                "request_headers": dict(request_headers or {}), "request_text": request_body,
                "response_headers": dict(response_headers or {}), "response_text": response_text,
                "device_header_snapshot": self.override_headers, "http_status": status,
                "http_version": http_version, "request_source": request_source,
                "response_source": response_source,
            })
        merged_headers = redact_headers(request_headers)
        request_full = request_body or ""
        request_projection = redact_body(request_full)
        request_text = request_projection[:20000]
        response_full = response_text or ""
        response_projection = redact_body(response_full)
        text = response_projection[:20000]
        safe_response_headers = redact_headers(response_headers)
        safe_url = redact_url(url)
        protocol = http_version if http_version in ("HTTP/1.0", "HTTP/1.1", "HTTP/2", "HTTP/3") else ""
        def mime(headers):
            return next((str(v) for k, v in (headers or {}).items() if k.lower() == "content-type"), "")
        entry = {
            "startedDateTime": started_at.isoformat(),
            "_startedDateTimeSource": "provided" if started else "estimated_from_elapsed",
            "time": round(duration, 1),
            "_evidenceReference": evidence_reference,
            "_rawEvidenceStored": evidence_reference is not None,
            "_observation": {"request_source": request_source, "response_source": response_source,
                             "http_version_available": bool(protocol),
                             "http_version_source": response_source if protocol else "unknown"},
            "request": {
                "method": method.upper(),
                "url": safe_url,
                "httpVersion": protocol,
                "headers": _headers_list(merged_headers),
                "queryString": _query_list(safe_url),
                "cookies": [],
                "headersSize": -1,
                "bodySize": len(request_text.encode("utf-8")),
                "_bodySizeSource": "utf8_text_representation",
                "_originalBodySize": len(request_full.encode("utf-8")),
                "_bodyTruncated": len(request_text) < len(request_projection),
                "_redactedBodySize": len(request_projection.encode("utf-8")),
                "_redacted": True,
            },
            "response": {
                "status": status if status is not None else 0,
                "statusText": "",
                "httpVersion": protocol,
                "headers": _headers_list(safe_response_headers),
                "cookies": [],
                "content": {
                    "size": len(text.encode("utf-8")),
                    "mimeType": mime(response_headers),
                    "text": text,
                },
                "redirectURL": "",
                "headersSize": -1,
                "bodySize": len(text.encode("utf-8")),
                "_bodySizeSource": "utf8_text_representation",
                "_originalBodySize": len(response_full.encode("utf-8")),
                "_bodyTruncated": len(text) < len(response_projection),
                "_redactedBodySize": len(response_projection.encode("utf-8")),
                "_redacted": True,
            },
            "cache": {},
            "timings": {"send": -1, "wait": round(duration, 1), "receive": -1},
        }
        if self.override_headers:
            entry["_deviceHeaderSnapshot"] = {"source": "device_snapshot", "headers": _headers_list(redact_headers(self.override_headers)),
                                              "native_request_observed": False}
        if request_body:
            entry["request"]["postData"] = {
                "mimeType": mime(merged_headers),
                "text": request_text,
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
