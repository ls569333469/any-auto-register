#!/bin/sh
# 内存/实例状态诊断
echo "=== 内存 ==="
free -h | head -3
echo
echo "=== swap / 容器 ==="
docker ps -a --format '{{.Names}} {{.Status}}' 2>/dev/null | head -5
echo
echo "=== OOM 记录（最近 3 条） ==="
dmesg -T 2>/dev/null | grep -i "out of memory" | tail -3 || echo "无 OOM 记录"
echo
echo "=== 各实例卷里是否装了 App ==="
for v in a b c; do
    size=$(du -sh /root/rd$v 2>/dev/null | cut -f1)
    echo "  rd$v : $size"
done
echo
echo "=== 当前模块/接口 ==="
echo "  health: $(curl -s --max-time 8 http://127.0.0.1:18081/health || echo 不可达)"
echo "  device: $(curl -s --max-time 8 http://127.0.0.1:18081/device | head -c 100)"
echo "  api   : $(curl -s -o /dev/null -w '%{http_code}' --max-time 8 http://127.0.0.1:8000/api/platforms)"
echo
echo "=== 系统服务 ==="
systemctl is-active muse-runtime muse-register redsocks
