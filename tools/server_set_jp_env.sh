#!/bin/sh
# 单变量实验：把 redroid 的时区/语言改成日本，其它不动
set -x

adb -s 127.0.0.1:5555 shell getprop persist.sys.timezone
adb -s 127.0.0.1:5555 shell getprop persist.sys.locale
adb -s 127.0.0.1:5555 shell date

echo "=== 设置 Asia/Tokyo + ja-JP ==="
adb -s 127.0.0.1:5555 shell setprop persist.sys.timezone Asia/Tokyo
adb -s 127.0.0.1:5555 shell setprop persist.sys.locale ja-JP
adb -s 127.0.0.1:5555 shell setprop ro.product.locale ja-JP

echo "=== 重启容器使属性生效（数据卷不变，App 仍装着） ==="
docker restart muse-redroid
sleep 45

adb disconnect 127.0.0.1:5555 >/dev/null 2>&1 || true
adb connect 127.0.0.1:5555 >/dev/null 2>&1 || true
sleep 3

echo "=== 生效后确认 ==="
adb -s 127.0.0.1:5555 shell getprop persist.sys.timezone
adb -s 127.0.0.1:5555 shell getprop persist.sys.locale
adb -s 127.0.0.1:5555 shell date

echo "=== 启动 App ==="
adb -s 127.0.0.1:5555 shell am start -n com.facebook.aura/.main.AuraMainActivity >/dev/null 2>&1 || true
sleep 30
adb -s 127.0.0.1:5555 shell pidof com.facebook.aura
adb -s 127.0.0.1:5555 forward tcp:18081 tcp:18081 >/dev/null 2>&1 || true
curl -s --max-time 8 http://127.0.0.1:18081/health; echo
