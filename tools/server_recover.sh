#!/bin/sh
# 服务器一键恢复（幂等）：binder → redroid → APK → App → adb forward → 后端
# 适用场景：重启后、或 App 被清数据/崩溃后。
set -x

APK=/root/muse.apk
VOLUME=/root/r12

# 1. 模块与容器
printf 'binder_linux\nnft_redir\nnft_nat\n' > /etc/modules-load.d/muse.conf
modprobe binder_linux 2>/dev/null || true
modprobe nft_redir 2>/dev/null || true
modprobe nft_nat 2>/dev/null || true

if ! docker ps --format '{{.Names}}' | grep -q muse-redroid; then
    docker rm -f muse-redroid >/dev/null 2>&1 || true
    sleep 3
    docker run -itd --privileged --network host --name muse-redroid \
        -v "$VOLUME":/data erstt/redroid:12.0.0_ndk_ChromeOS >/dev/null
    sleep 45
fi

adb disconnect 127.0.0.1:5555 >/dev/null 2>&1 || true
adb connect 127.0.0.1:5555 >/dev/null 2>&1 || true
sleep 5

# 2. 应用是否在位（清数据会破坏 LSPatch 补丁应用，需要重装）
if ! adb -s 127.0.0.1:5555 shell pm list packages 2>/dev/null | grep -q com.facebook.aura; then
    echo "应用缺失，安装 APK"
    adb -s 127.0.0.1:5555 install -r "$APK" 2>&1 | tail -1
fi

adb -s 127.0.0.1:5555 shell setprop persist.sys.timezone Asia/Tokyo
adb -s 127.0.0.1:5555 shell setprop persist.sys.locale ja-JP
adb -s 127.0.0.1:5555 shell am start -n com.facebook.aura/.main.AuraMainActivity >/dev/null 2>&1
adb -s 127.0.0.1:5555 forward tcp:18081 tcp:18081 >/dev/null 2>&1

# 3. 等模块就绪（最多 3 分钟）
for i in $(seq 1 18); do
    sleep 10
    if curl -s --max-time 6 http://127.0.0.1:18081/health | grep -q '"ok":true'; then
        echo "模块就绪（第 $i 次探测）"
        break
    fi
done

# 4. nft 重定向（只劫持 80/443，放行 22/53/回环/Shifter）
nft delete table ip musenat 2>/dev/null || true
nft add table ip musenat
nft add chain ip musenat out '{' type nat hook output priority -100 ';}'
nft add rule ip musenat out oifname lo accept
nft add rule ip musenat out ip daddr 127.0.0.0/8 accept
nft add rule ip musenat out ip daddr 208.91.111.227 tcp dport 443 accept
nft add rule ip musenat out ip daddr 170.64.151.30 tcp dport 443 accept
nft add rule ip musenat out tcp dport 22 accept
nft add rule ip musenat out tcp dport 53 accept
nft add rule ip musenat out tcp dport 80 redirect to :12345
nft add rule ip musenat out tcp dport 443 redirect to :12345
systemctl restart redsocks
sleep 2

# 5. 后端
systemctl start --no-block muse-register
sleep 8

echo "=== 结果 ==="
echo "health: $(curl -s --max-time 8 http://127.0.0.1:18081/health)"
echo "device: $(curl -s --max-time 8 http://127.0.0.1:18081/device | head -c 90)"
echo "出口  : $(curl -s --max-time 12 https://api.ipify.org)"
echo "api   : $(curl -s -o /dev/null -w '%{http_code}' --max-time 10 http://127.0.0.1:8000/api/platforms)"
echo "内存  : $(awk '/MemAvailable/ {print int($2/1024)}' /proc/meminfo) MB 可用"
