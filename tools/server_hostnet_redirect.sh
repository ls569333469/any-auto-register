#!/bin/sh
set -x

# 1. 用 host 网络重启 redroid（adb 直接连 127.0.0.1:5555）
docker rm -f muse-redroid >/dev/null 2>&1 || true
docker run -itd --privileged --network host --name muse-redroid \
    -v /root/r12:/data erstt/redroid:12.0.0_ndk_ChromeOS
sleep 35

# 2. redsocks 用 systemd 版本（配置已在 /etc/redsocks.conf）
pkill -f 'redsocks -c /root/rs-debug.conf' 2>/dev/null || true
systemctl restart redsocks
sleep 2
ss -lnpt | grep 12345 || echo no-listener

# 3. OUTPUT 链重定向（host 网络下最可靠）
nft delete table ip musenat 2>/dev/null || true
nft add table ip musenat
nft add chain ip musenat out { type nat hook output priority -100\; }
nft add rule ip musenat out oifname lo accept
nft add rule ip musenat out ip daddr 170.64.151.30 tcp dport 443 accept
nft add rule ip musenat out ip daddr 127.0.0.0/8 accept
nft add rule ip musenat out meta l4proto tcp redirect to :12345
nft list table ip musenat

# 4. adb 连接与 App
adb disconnect 127.0.0.1:5555 >/dev/null 2>&1 || true
adb connect 127.0.0.1:5555 >/dev/null 2>&1 || true
sleep 3
adb devices | head -5

echo "=== 宿主机出网（应变成日本） ==="
curl -s --max-time 15 https://api.ipify.org; echo
