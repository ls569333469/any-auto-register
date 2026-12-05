#!/bin/sh
# Muse 服务器运行时恢复脚本（幂等，可反复执行）
#
# 设计要点（每一条都来自一次实际踩坑）：
#   1. binder_linux / nft_redir / nft_nat 必须写入 modules-load.d ——
#      重启后模块不自动加载，nft 的 redirect 会报
#      "Could not process rule: No such file or directory"
#   2. nft 重定向【只劫持 80/443】—— 曾放过全量 tcp，结果 sshd 回包被劫持、
#      22 端口失联（Shifter 隧道返回 504），只能面板重启恢复
#   3. 端口 53 放行，避免 DNS 被劫持
#   4. 花括号集合 `tcp dport {80,443}` 在本环境会被 shell 吃掉，必须写两条独立规则
#   5. redroid 用 --network host + --restart unless-stopped，配合 OUTPUT 链重定向
set -x

# --- 1. 内核模块 ---
printf 'binder_linux\nnft_redir\nnft_nat\n' > /etc/modules-load.d/muse.conf
modprobe binder_linux 2>/dev/null || true
modprobe nft_redir 2>/dev/null || true
modprobe nft_nat 2>/dev/null || true
grep binder /proc/filesystems || echo "binder 缺失"

# --- 2. redroid 容器 ---
docker start muse-redroid 2>/dev/null || docker run -itd --privileged \
    --network host --restart unless-stopped \
    -v /root/r12:/data --name muse-redroid erstt/redroid:12.0.0_ndk_ChromeOS

sleep 40

# --- 3. nft 重定向（只 80/443，放行 22/53/回环/Shifter） ---
nft delete table ip musenat 2>/dev/null || true
nft add table ip musenat
nft add chain ip musenat out { type nat hook output priority -100\; }
nft add rule ip musenat out oifname lo accept
nft add rule ip musenat out ip daddr 127.0.0.0/8 accept
nft add rule ip musenat out ip daddr 170.64.151.30 tcp dport 443 accept
nft add rule ip musenat out tcp dport 22 accept
nft add rule ip musenat out tcp dport 53 accept
nft add rule ip musenat out tcp dport 80 redirect to :12345
nft add rule ip musenat out tcp dport 443 redirect to :12345
nft list table ip musenat

systemctl restart redsocks
sleep 2
systemctl is-active redsocks

# --- 4. adb + App + 日本时区/语言 ---
adb disconnect 127.0.0.1:5555 >/dev/null 2>&1 || true
adb connect 127.0.0.1:5555 >/dev/null 2>&1 || true
sleep 3
adb -s 127.0.0.1:5555 shell setprop persist.sys.timezone Asia/Tokyo
adb -s 127.0.0.1:5555 shell setprop persist.sys.locale ja-JP
adb -s 127.0.0.1:5555 shell am start -n com.facebook.aura/.main.AuraMainActivity >/dev/null 2>&1 || true
sleep 30
adb -s 127.0.0.1:5555 shell pidof com.facebook.aura
adb -s 127.0.0.1:5555 forward tcp:18081 tcp:18081 >/dev/null 2>&1 || true

echo "=== 时区/语言 ==="
adb -s 127.0.0.1:5555 shell getprop persist.sys.timezone
adb -s 127.0.0.1:5555 shell getprop persist.sys.locale
adb -s 127.0.0.1:5555 shell date

echo "=== 模块健康 ==="
curl -s --max-time 8 http://127.0.0.1:18081/health; echo

echo "=== 出口（应为日本） ==="
curl -s --max-time 15 https://api.ipify.org; echo

echo "=== 后端 ==="
systemctl start --no-block muse-register
sleep 5
systemctl is-active muse-register
curl -s -o /dev/null -w "api=%{http_code}\n" --max-time 10 http://127.0.0.1:8000/api/platforms

echo "=== SSH 仍在监听（应为 1） ==="
ss -lnpt | grep -c ':22'
