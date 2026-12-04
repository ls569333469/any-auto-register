#!/bin/sh
# 部署进度检查
echo "=== site-packages 数量 ==="
ls /opt/muse/.venv/lib/python3.12/site-packages 2>/dev/null | wc -l

echo "=== pip 日志尾部 ==="
tail -4 /root/pip.log 2>/dev/null || echo no-log

echo "=== 依赖导入检查 ==="
cd /opt/muse || exit 1
./.venv/bin/python - <<'PY'
try:
    import fastapi, sqlmodel, requests, cryptography  # noqa: F401
    print("imports-ok")
except Exception as exc:
    print("imports-fail:", type(exc).__name__, exc)
PY
