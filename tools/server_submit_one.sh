#!/bin/sh
# 提交一单（tigon + 激活），打印任务 ID
curl -s --max-time 60 -X POST \
    -H 'Content-Type: application/json' \
    --data-binary @/root/reg_act.json \
    http://127.0.0.1:8000/api/tasks/register
echo
