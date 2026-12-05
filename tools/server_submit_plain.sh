#!/bin/sh
# 用「不开激活」的请求体（reg.json）提交一单，用于对照
curl -s --max-time 60 -X POST \
    -H 'Content-Type: application/json' \
    --data-binary @/root/reg.json \
    http://127.0.0.1:8000/api/tasks/register
echo
