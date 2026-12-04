import json
import urllib.request

TASK = "task_1796360516603"
with urllib.request.urlopen(f"http://127.0.0.1:8000/api/tasks/{TASK}", timeout=25) as resp:
    data = json.loads(resp.read().decode())

a = (data.get("meta") or {}).get("muse_attempts", [{}])[0]
print("=== access_observations ===")
for obs in a.get("access_observations") or []:
    path = obs.get("path")
    body = obs.get("body")
    if isinstance(body, (dict, list)):
        body = json.dumps(body, ensure_ascii=False)[:120]
    print(f"{path:42} {obs.get('http_status')} {obs.get('outcome')} {str(body)[:120]}")
print("\n=== access 汇总 ===")
print(json.dumps(a.get("access") or {}, ensure_ascii=False, indent=2)[:600])
print("\n=== activation 步骤 ===")
for step in (a.get("activation") or a.get("activation_steps") or []):
    print(" ", json.dumps(step, ensure_ascii=False)[:140])
