#!/bin/sh
# 验证容器流量是否被透明转发到 redsocks
set -x

# 1. 用临时容器做对照（alpine 自带 wget，避免装 curl）
docker run --rm --net bridge alpine sh -c 'wget -qO- --timeout=12 https://api.ipify.org; echo'
echo "alpine-exit=$?"

# 2. 查看 PREROUTING 命中计数
iptables -t nat -L PREROUTING -n -v | head -8

# 3. 容器网关与路由
docker exec muse-redroid sh -c 'ip route 2>/dev/null || true'
