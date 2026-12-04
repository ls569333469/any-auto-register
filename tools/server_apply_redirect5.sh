#!/bin/sh
set -x

sysctl -w net.ipv4.conf.docker0.route_localnet=1
sysctl -w net.ipv4.conf.all.route_localnet=1
sysctl -w net.ipv4.conf.lo.route_localnet=1
echo 'net.ipv4.conf.docker0.route_localnet=1' >> /etc/sysctl.d/99-muse.conf
echo 'net.ipv4.conf.all.route_localnet=1' >> /etc/sysctl.d/99-muse.conf

nft list table ip musenat

echo "=== 容器出网（应为日本） ==="
docker run --rm --net bridge alpine sh -c 'wget -qO- --timeout=15 https://api.ipify.org; echo'

echo "=== redsocks 最近日志 ==="
journalctl -u redsocks -n 6 --no-pager 2>/dev/null | tail -6
