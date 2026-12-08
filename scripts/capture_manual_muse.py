"""Read-only manual Muse logcat capture; never launches/stops App or sends business requests."""
import sys,json,time,re,subprocess,threading
from pathlib import Path
from datetime import datetime
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from core.secret_box import secret_box
import requests
root=Path('outputs/manual-muse-capture')/datetime.now().strftime('%Y%m%d-%H%M%S');root.mkdir(parents=True,exist_ok=True)
manifest={'started_at':datetime.now().isoformat(),'serial':'127.0.0.1:16416','mode':'manual_ui_read_only','encrypted_log':'logcat.encrypted.jsonl','limitations':['existing module may truncate bodies','responses may not include status/body','provider value does not prove final wire header']}
(root/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
for endpoint in ['health','device']:
 try:
  r=requests.get('http://127.0.0.1:18081/'+endpoint,timeout=6)
  (root/(endpoint+'.encrypted')).write_text(secret_box.encrypt_json({'status':r.status_code,'body':r.text,'time':datetime.now().isoformat()}),encoding='utf-8')
 except Exception as e:print('snapshot',endpoint,type(e).__name__,flush=True)
print('CAPTURE_READY '+str(root.resolve()),flush=True)
p=subprocess.Popen(['adb','-s','127.0.0.1:16416','logcat','-T','1','-v','threadtime'],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding='utf-8',errors='replace')
threading.Timer(900,lambda:p.terminate() if p.poll() is None else None).start()
seen=set();count=0
try:
 with (root/'logcat.encrypted.jsonl').open('a',encoding='utf-8') as f:
  for line in p.stdout:
   if not any(k in line for k in ['LSPTEST','LSPosed-Bridge','HatchGatewayOwnership','AndroidRuntime','com.facebook.aura','ATTEST','SIGN_UPDATE']):continue
   f.write(secret_box.encrypt_json({'captured_at':datetime.now().isoformat(),'line':line.rstrip()})+'\n');f.flush();count+=1
   m=re.search(r'REQ\[[^]]+\]\s+(GET|POST|PUT|DELETE|PATCH)\s+https?://([^\s?]+)',line)
   if m:
    key=(m.group(1),m.group(2))
    if key not in seen:
     seen.add(key);print('OBSERVED '+m.group(1)+' '+m.group(2),flush=True)
finally:
 if p.poll() is None:p.terminate()
 manifest.update(ended_at=datetime.now().isoformat(),captured_lines=count,unique_endpoints=len(seen))
 (root/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
 print('CAPTURE_ENDED lines='+str(count),flush=True)
