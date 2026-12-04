#!/bin/sh
# 恢复 nft 后端，并用 nftables 自己做容器流量重定向（避免与 Docker 冲突）
set -x

update-alternatives --set iptables /usr/sbin/iptables-nft
update-alternatives --set ip6tables /usr/sbin/ip6tables-nft
iptables -t nat -F PREROUTING 2>/dev/null || true

systemctl restart docker
sleep 6
docker start muse-redroid >/dev/null 2>&1 || true
sleep 20

nft delete table ip musenat 2>/dev/null || true
nft add table ip musenat
nft 'add chain ip musenat pre { type nat hook prerouting priority -100; }'
nft 'add rule ip musenat pre ip daddr 170.64.151.30 tcp dport 443 accept'
nft 'add rule ip musenat pre iifname "docker0" tcp redirect to :12345'
nft list table ip musenat

echo "=== 容器出网测试 ==="
docker run --rm --net bridge alpine sh -c 'wget -qO- --timeout=15 https://api.ipify.org; echo'

echo "=== App 出网测试 ==="
adb connect 127.0.0.1:5555 >/dev/null 2>&1 || true
adb -s 127.0.0.1:5555 forward tcp:18081 tcp:18081 >/dev/null 2>&1 || true
curl -s --max-time 15 -X POST -H Content-Type:application/json --data-binary @/root/fwd.json http://127.0.0.1:18081/forward || echo forward-failed
