#!/bin/sh
# 串行提交 5 单（Muse App 首版限制：数量1、并发1、重试0）
# 每单间隔 200 秒，任务 ID 追加写入 /root/batch_ids.txt
rm -f /root/batch_ids.txt
for i in 1 2 3 4 5; do
    printf '%s ' "$(date +%H:%M:%S)"
    curl -s --max-time 60 -X POST -H "Content-Type: application/json" \
        --data-binary @/root/reg_act.json \
        http://127.0.0.1:8000/api/tasks/register >> /root/batch_ids.txt
    printf '\n' >> /root/batch_ids.txt
    if [ "$i" -lt 5 ]; then
        sleep 200
    fi
done
echo "batch done at $(date +%H:%M:%S)" >> /root/batch_ids.txt
