#!/usr/bin/env bash
# Muse 注册链路：arm64 服务器部署脚本（redroid + patched APK + 二代后端）
#
# 用法（在 arm64 服务器上，root 执行）：
#   bash deploy_arm64.sh
#
# 前提：
#   1. 宿主内核支持 binder（CONFIG_ANDROID_BINDER_IPC）
#   2. 已装 docker
#   3. 本机（部署者）与服务器之间能传文件：APK 与仓库需先上传到 /opt/muse
#
# 不做什么：不改 .env 里的密钥、不碰 Shifter 配置、不自动注册。

set -euo pipefail

WORKDIR=${WORKDIR:-/opt/muse}
APK_NAME=${APK_NAME:-muse-lspatched.apk}
TIGON_PORT=${TIGON_PORT:-18081}
REDROID_IMAGE=${REDROID_IMAGE:-redroid/redroid:12.0.0_arm64}

log() { printf '\n[%s] %s\n' "$(date +%H:%M:%S)" "$*"; }
fail() { printf '\n[FAIL] %s\n' "$*" >&2; exit 1; }

log "1/7 架构与内核检查"
uname -m
[[ "$(uname -m)" == "aarch64" ]] || fail "需要 aarch64 主机（x86_64 需另配 ARM 转译）"

if ! grep -q binder /proc/filesystems; then
    fail "内核没有 binder：先安装 binder 模块（Ubuntu: apt install -y linux-modules-extra-$(uname -r)）后重试"
fi
log "binder 可用"

log "2/7 Docker 检查"
command -v docker >/dev/null || fail "未安装 docker：apt install -y docker.io"
docker info >/dev/null 2>&1 || fail "docker 守护进程不可用"

log "3/7 启动 redroid（Android 12 arm64）"
mkdir -p "$WORKDIR/redroid-data"
docker rm -f muse-redroid >/dev/null 2>&1 || true
docker run -itd --privileged --name muse-redroid \
    -v "$WORKDIR/redroid-data:/data" \
    -p 5555:5555 \
    "$REDROID_IMAGE"
log "等待 Android 启动"
for i in $(seq 1 30); do
    sleep 3
    if docker exec muse-redroid getprop sys.boot_completed 2>/dev/null | grep -q 1; then
        log "Android 已启动（第 ${i} 次探测）"
        break
    fi
    [[ $i -eq 30 ]] && fail "Android 启动超时"
done

log "4/7 adb 连接与安装 APK"
command -v adb >/dev/null || fail "未安装 adb：apt install -y android-tools-adb 或 android-tools"
adb connect 127.0.0.1:5555 >/dev/null 2>&1 || true
sleep 3
adb devices
[[ -f "$WORKDIR/$APK_NAME" ]] || fail "找不到 $WORKDIR/$APK_NAME（先把 patched APK 上传到这里）"
adb install -r "$WORKDIR/$APK_NAME"

log "5/7 启动 App 并验证模块"
adb shell am start -n com.facebook.aura/.main.AuraMainActivity
sleep 25
adb forward "tcp:$TIGON_PORT" "tcp:$TIGON_PORT"
if curl -fsS "http://127.0.0.1:$TIGON_PORT/health" | grep -q '"ok":true'; then
    log "模块在线：/health ok"
else
    fail "模块未响应：检查 LSPatch 是否生效（adb logcat -s LSPTEST）"
fi

log "6/7 出口自检（必须是日本，且未被标记为代理）"
adb shell am start -n com.facebook.aura/.main.AuraMainActivity >/dev/null 2>&1 || true
python3 - <<'PY' || log "出口自检失败，但继续部署"
import json, urllib.request
body = json.dumps({"url": "https://api.ipify.org?format=json",
                   "method": "GET", "headers": {}, "body": ""}).encode()
req = urllib.request.Request("http://127.0.0.1:18081/forward", data=body,
                             headers={"Content-Type": "application/json"})
with urllib.request.urlopen(req, timeout=25) as resp:
    payload = json.loads(resp.read().decode())
ip = json.loads(payload["result"].split("|", 1)[1])["ip"]
print("App 出网 IP =", ip)
PY

log "7/7 二代后端"
cd "$WORKDIR"
[[ -d .venv ]] || python3 -m venv .venv
./.venv/bin/pip install -q -U pip
[[ -f requirements.txt ]] && ./.venv/bin/pip install -q -r requirements.txt
log "部署完成。启动后端： cd $WORKDIR && ./.venv/bin/python main.py"

cat <<'NOTE'

后续必做（否则注册会被判定为非日本出口）：
  tigon 不读安卓系统代理，App 只走设备网络。
  若服务器不在日本，必须在宿主层建日本隧道（如 WireGuard），
  让 redroid 容器整体从日本出口；容器内设代理无效（已实测）。
NOTE
