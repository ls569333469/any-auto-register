#!/bin/sh
# 准备 N 套独立 redroid 实例（每套独立 /data → 独立的 App device_id）
# 4GB 内存限制：同一时刻只跑一个容器，靠切换数据卷实现"换实例"。
set -x

APK=/root/muse.apk
for v in a b c; do
    echo "=== 准备实例 rd$v ==="
    docker rm -f muse-redroid >/dev/null 2>&1 || true
    mkdir -p /root/rd$v
    docker run -itd --privileged --network host --name muse-redroid \
        -v /root/rd$v:/data erstt/redroid:12.0.0_ndk_ChromeOS >/dev/null
    sleep 40
    adb disconnect 127.0.0.1:5555 >/dev/null 2>&1 || true
    adb connect 127.0.0.1:5555 >/dev/null 2>&1 || true
    sleep 3
    adb -s 127.0.0.1:5555 install -r "$APK" 2>&1 | tail -1
    adb -s 127.0.0.1:5555 shell setprop persist.sys.timezone Asia/Tokyo
    adb -s 127.0.0.1:5555 shell setprop persist.sys.locale ja-JP
    adb -s 127.0.0.1:5555 shell am start -n com.facebook.aura/.main.AuraMainActivity >/dev/null 2>&1
    sleep 30
    adb -s 127.0.0.1:5555 forward tcp:18081 tcp:18081 >/dev/null 2>&1
    echo "  health: $(curl -s --max-time 8 http://127.0.0.1:18081/health)"
    echo "  pidof : $(adb -s 127.0.0.1:5555 shell pidof com.facebook.aura)"
    echo "  device: $(curl -s --max-time 8 http://127.0.0.1:18081/device | head -c 120)"
done
echo "=== 预热完成，启动实例 a 供后续使用 ==="
docker rm -f muse-redroid >/dev/null 2>&1 || true
docker run -itd --privileged --network host --name muse-redroid \
    -v /root/rda:/data erstt/redroid:12.0.0_ndk_ChromeOS >/dev/null
sleep 40
adb connect 127.0.0.1:5555 >/dev/null 2>&1 || true
adb -s 127.0.0.1:5555 forward tcp:18081 tcp:18081 >/dev/null 2>&1 || true
adb -s 127.0.0.1:5555 shell am start -n com.facebook.aura/.main.AuraMainActivity >/dev/null 2>&1
sleep 25
echo "  当前 health: $(curl -s --max-time 8 http://127.0.0.1:18081/health)"
