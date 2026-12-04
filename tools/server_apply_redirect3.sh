#!/sh
#!/bin/sh
set -x

# 1. 清掉之前 iptables-legacy 残留的 nat 规则（切回 nft 后它仍生效）
iptables-legacy -t nat -F PREROUTING 2>/dev/null || true
iptables-legacy -t nat -L PREROUTING -n 2>/dev/null | head -4

# 2. 重建 nft 规则（简化语法，port range 显式给出）
nft delete table ip musenat 2>/dev/null || true
nft add table ip musenat
nft add chain ip musenat pre { type nat hook prerouting priority -100\; }
nft add rule ip musenat pre ip daddr 170.64.151.30 tcp dport 443 accept
nft add rule ip musenat pre iifname docker0 tcp dport 1-65535 redirect to :12345
nft list table ip musenat

# 3. redsocks 状态与日志
systemctl is-active redsocks
journalctl -u redsocks -n 5 --no-pager 2>/dev/null | tail -5

# 4. 容器出网
docker run --rm --net bridge alpine sh -c 'wget -qO- --timeout=15 https://api.ipify.org; echo'
