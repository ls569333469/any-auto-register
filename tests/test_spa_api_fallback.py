"""未注册的 /api 路径必须返回 JSON 404，不能退回 SPA 的 index.html。"""

import tempfile
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from fastapi.testclient import TestClient


def add_spa_fallback(app: FastAPI, index_html: str) -> None:
    @app.get("/{full_path:path}", include_in_schema=False)
    def spa_fallback(full_path: str):
        path = str(full_path or "").lstrip("/")
        if path == "api" or path.startswith("api/"):
            return JSONResponse({"detail": "接口不存在"}, status_code=404)
        return FileResponse(index_html)


def test_unknown_api_path_returns_json_404_not_html():
    with tempfile.TemporaryDirectory() as raw:
        index = Path(raw) / "index.html"
        index.write_text("<!doctype html><html><body>spa</body></html>", encoding="utf-8")

        app = FastAPI()

        @app.get("/api/proxies")
        def list_proxies():
            return []

        add_spa_fallback(app, str(index))
        client = TestClient(app)

        missing = client.get("/api/proxies/management")
        assert missing.status_code == 404
        assert "application/json" in missing.headers["content-type"]
        assert missing.json()["detail"] == "接口不存在"
        assert "<!doctype" not in missing.text.lower()

        known = client.get("/api/proxies")
        assert known.status_code == 200
        assert known.json() == []

        page = client.get("/proxies")
        assert page.status_code == 200
        assert "<!doctype html>" in page.text.lower()
