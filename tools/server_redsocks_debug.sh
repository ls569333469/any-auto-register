#!/bin/sh
set -x

systemctl stop redsocks 2>/dev/null || true

cat > /root/rs-debug.conf <<'EOF'
base {
    log_debug = on;
    log_info = on;
    daemon = off;
    redirector = iptables;
}
redsocks {
    local_ip = 127.0.0.1;
    local_port = 12345;
    ip = 170.64.151.30;
    port = 443;
    type = http-connect;
    login = "customer-ls569333469-country-jp";
    password = "UFOCPR9";
}
EOF

nohup redsocks -c /root/rs-debug.conf > /root/rs.log 2>&1 &
sleep 3
ss -lnpt | grep 12345 || echo no-listener

echo "=== 触发容器请求 ==="
docker run --rm --net bridge alpine sh -c 'wget -qO- --timeout=10 https://api.ipify.org; echo' 2>&1 | tail -2

echo "=== redsocks 日志 ==="
tail -25 /root/rs.log
