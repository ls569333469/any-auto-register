#!/bin/sh
set -x

systemctl is-active redsocks || systemctl restart redsocks
sleep 1

nft delete table ip musenat 2>/dev/null || true
nft add table ip musenat
nft 'add chain ip musenat pre { type nat hook prerouting priority -100; }'
nft 'add rule ip musenat pre ip daddr 170.64.151.30 tcp dport 443 accept'
nft 'add rule ip musenat pre iifname "docker0" meta l4proto tcp redirect to :12345'
nft list table ip musenat

echo "=== 容器出网 ==="
docker run --rm --net bridge alpine sh -c 'wget -qO- --timeout=15 https://api.ipify.org; echo'

echo "=== 恢复 App ==="
adb connect 127.0.0.1:5555 >/dev/null 2>&1 || true
sleep 2
adb -s 127.0.0.1:5555 shell am start -n com.facebook.aura/.main.AuraMainActivity >/dev/null 2>&1 || true
sleep 25
adb -s 127.0.0.1:5555 shell pidof com.facebook.aura
adb -s 127.0.0.1:5555 forward tcp:18081 tcp:18081 >/dev/null 2>&1 || true

echo "=== App 出网 ==="
curl -s --max-time 15 -X POST -H Content-Type:application/json --data-binary @/root/fwd.json http://127.0.0.1:18081/forward || echo forward-failed
