#!/bin/sh
set -x

modprobe nft_redir 2>&1 || true
modprobe nft_nat 2>&1 || true
lsmod | grep -c nft_redir

nft delete table ip musenat 2>/dev/null || true
nft add table ip musenat
nft add chain ip musenat pre { type nat hook prerouting priority -100\; }
nft add rule ip musenat pre ip daddr 170.64.151.30 tcp dport 443 accept
nft add rule ip musenat pre iifname docker0 tcp dport 1-65535 redirect to :12345 && echo REDIRECT_OK
nft list table ip musenat

# 若 redirect 不可用，退回 DNAT 到本机 redsocks
if ! nft list table ip musenat 2>/dev/null | grep -q redirect; then
    echo "redirect 不可用，改用 DNAT"
    sysctl -w net.ipv4.conf.docker0.route_localnet=1
    sysctl -w net.ipv4.conf.all.route_localnet=1
    nft add rule ip musenat pre iifname docker0 tcp dport 1-65535 dnat ip to 127.0.0.1:12345 && echo DNAT_OK
    nft list table ip musenat
fi

echo "=== 容器出网 ==="
docker run --rm --net bridge alpine sh -c 'wget -qO- --timeout=15 https://api.ipify.org; echo'
