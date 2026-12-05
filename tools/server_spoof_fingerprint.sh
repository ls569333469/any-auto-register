#!/bin/sh
# 把 redroid 的机型指纹改成真机样式（对齐 MuMu 的 NTH-AN00），避免被判定为模拟器
set -x

CT=muse-redroid

docker exec $CT sh -c '
mount -o remount,rw /system 2>/dev/null
PROP=/system/build.prop
cp -n $PROP ${PROP}.bak 2>/dev/null
sed -i "/^ro.product.model=/d;/^ro.product.brand=/d;/^ro.product.manufacturer=/d;/^ro.product.device=/d;/^ro.product.name=/d;/^ro.build.fingerprint=/d;/^ro.build.product=/d" $PROP
cat >> $PROP <<EOF
ro.product.model=NTH-AN00
ro.product.brand=HUAWEI
ro.product.manufacturer=HUAWEI
ro.product.device=NTH
ro.product.name=NTH-AN00
ro.build.product=NTH
ro.build.fingerprint=HUAWEI/NTH-AN00/HWNTN:12/HUAWEINTH-AN00/6c68859.1:user/release-keys
EOF
sync
mount -o remount,ro /system 2>/dev/null
echo spoof-applied
'

echo "=== 重启容器使属性生效 ==="
docker restart $CT
sleep 45
adb disconnect 127.0.0.1:5555 >/dev/null 2>&1 || true
adb connect 127.0.0.1:5555 >/dev/null 2>&1 || true
sleep 4
adb -s 127.0.0.1:5555 forward tcp:18081 tcp:18081 >/dev/null 2>&1 || true
adb -s 127.0.0.1:5555 shell am start -n com.facebook.aura/.main.AuraMainActivity >/dev/null 2>&1

echo "=== 属性确认 ==="
adb -s 127.0.0.1:5555 shell getprop ro.product.model
adb -s 127.0.0.1:5555 shell getprop ro.product.manufacturer
adb -s 127.0.0.1:5555 shell getprop ro.build.fingerprint

echo "=== 模块回报的 UA ==="
sleep 30
curl -s --max-time 10 http://127.0.0.1:18081/device | head -c 320
echo
