#!/bin/sh
set -x

adb -s 127.0.0.1:5555 shell pidof com.facebook.aura || {
    adb -s 127.0.0.1:5555 shell am start -n com.facebook.aura/.main.AuraMainActivity
    sleep 30
    adb -s 127.0.0.1:5555 shell pidof com.facebook.aura
}
adb -s 127.0.0.1:5555 forward tcp:18081 tcp:18081 >/dev/null 2>&1 || true
curl -s --max-time 8 http://127.0.0.1:18081/health; echo

echo "=== App 出网 ==="
curl -s --max-time 20 -X POST -H Content-Type:application/json --data-binary @/root/fwd.json http://127.0.0.1:18081/forward; echo
