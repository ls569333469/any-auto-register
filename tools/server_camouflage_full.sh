#!/bin/sh
# 在当前 redroid 容器上做「完整设备伪装」，对齐 MuMu 的真机特征。
# 只改属性 + 框架重启（不重启容器，避免 4GB 内存下 OOM 失联）。
set -x

CT=muse-redroid
DEV=127.0.0.1:5555

echo "=== 1. 写入机型/指纹属性 ==="
docker exec $CT sh -c '
mount -o remount,rw /system 2>/dev/null
P=/system/build.prop
cp -n $P ${P}.bak 2>/dev/null
sed -i "/^ro.product.model=/d;/^ro.product.brand=/d;/^ro.product.manufacturer=/d;/^ro.product.device=/d;/^ro.product.name=/d;/^ro.build.fingerprint=/d;/^ro.build.product=/d;/^ro.product.locale=/d;/^ro.product.locale.language=/d;/^ro.product.locale.region=/d" $P
cat >> $P <<EOF
ro.product.model=NTH-AN00
ro.product.brand=HONOR
ro.product.manufacturer=HONOR
ro.product.device=NTH
ro.product.name=NTH-AN00
ro.build.product=NTH
ro.build.fingerprint=HONOR/NTH-AN00/HWNTN:12/HONORNTH-AN00/6c68859.1:user/release-keys
ro.product.locale=zh-CN
ro.product.locale.language=zh
ro.product.locale.region=CN
EOF
sync
mount -o remount,ro /system 2>/dev/null
echo props-written
'

echo "=== 2. 屏幕参数对齐 MuMu（1080x1920 / 480dpi）==="
adb -s $DEV shell wm size 1080x1920
adb -s $DEV shell wm density 480

echo "=== 3. 时区/语言 ==="
adb -s $DEV shell setprop persist.sys.timezone Asia/Tokyo
adb -s $DEV shell setprop persist.sys.locale ja-JP

echo "=== 4. 框架重启（不重启容器）==="
adb -s $DEV shell stop
sleep 6
adb -s $DEV shell start
for i in $(seq 1 24); do
    sleep 5
    if adb -s $DEV shell getprop sys.boot_completed 2>/dev/null | grep -q 1; then
        echo "框架已起（第 $i 次）"
        break
    fi
done

echo "=== 5. 属性确认 ==="
adb -s $DEV shell getprop ro.product.model
adb -s $DEV shell getprop ro.product.brand
adb -s $DEV shell getprop ro.build.fingerprint
adb -s $DEV shell wm size

echo "=== 6. 启 App + 等模块 ==="
adb -s $DEV shell am start -n com.facebook.aura/.main.AuraMainActivity >/dev/null 2>&1
adb -s $DEV forward tcp:18081 tcp:18081 >/dev/null 2>&1
for i in $(seq 1 24); do
    sleep 5
    if curl -s --max-time 6 http://127.0.0.1:18081/health | grep -q '"ok":true'; then
        echo "模块就绪（第 $i 次）"
        break
    fi
done

echo "=== 7. 模块回报的 UA ==="
curl -s --max-time 10 http://127.0.0.1:18081/device | head -c 420
echo
