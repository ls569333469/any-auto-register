import json
import urllib.request

TASK = "task_1796360516603"
with urllib.request.urlopen(f"http://127.0.0.1:8000/api/tasks/{TASK}", timeout=25) as resp:
    data = json.loads(resp.read().decode())

print("status      =", data.get("status"))
meta = data.get("meta") or {}
attempts = meta.get("muse_attempts") or []
print("attempts    =", len(attempts))
if not attempts:
    print("无尝试记录")
    raise SystemExit(0)

a = attempts[0]
print("email       =", a.get("email"))
print("device_id   =", a.get("device_id"))
print("registration=", a.get("registration"))
print("result_code =", a.get("result_code"))
print("http_status =", a.get("http_status"))
ctx = a.get("client_context") or {}
print("transport   =", ctx.get("transport"))
print("attest_mode =", ctx.get("attestation_mode"))
acc = a.get("access") or {}
print("age_verif   =", acc.get("age_verification"))
print("waitlist    =", acc.get("waitlist"))
print("terms       =", acc.get("terms"))
print("bootstrap   =", a.get("tigon_bootstrap"))
err = a.get("error") or a.get("error_message")
if err:
    print("error       =", str(err)[:200])
