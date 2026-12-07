"""通过 Chrome DevTools Protocol 操作设备上的网页。

绕过 adb input 的输入法问题：直接执行 JS 填表、点按钮。

用法：
  python tools/cdp_control.py list
  python tools/cdp_control.py eval <page_index> "<js>"
  python tools/cdp_control.py fb-login <email> <password>
"""
import json
import sys
import time
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

import requests  # noqa: E402
import websocket  # noqa: E402

NO_PROXY = {"http": None, "https": None}
CDP = "http://127.0.0.1:9222"


def pages() -> list:
    r = requests.get(CDP + "/json", timeout=12, proxies=NO_PROXY)
    return r.json()


def connect(page: dict) -> websocket.WebSocket:
    return websocket.create_connection(page["webSocketDebuggerUrl"],
                                       timeout=30,
                                       suppress_origin=True)


def evaluate(ws, expression: str, await_promise: bool = True) -> dict:
    msg = {
        "id": int(time.time() * 1000) % 100000,
        "method": "Runtime.evaluate",
        "params": {
            "expression": expression,
            "returnByValue": True,
            "awaitPromise": await_promise,
        },
    }
    ws.send(json.dumps(msg))
    deadline = time.time() + 30
    while time.time() < deadline:
        raw = ws.recv()
        data = json.loads(raw)
        if data.get("id") == msg["id"]:
            return data
    return {}


def pick_page(keyword: str) -> dict | None:
    for p in pages():
        if keyword.lower() in (p.get("url") or "").lower():
            return p
    return None


def fb_login(email: str, password: str) -> int:
    page = pick_page("facebook")
    if not page:
        print("找不到 Facebook 页面")
        return 1
    print(f"页面: {page.get('title')}  {page.get('url')[:70]}")
    ws = connect(page)

    # 1) 探测页面上的输入框
    probe = """
    (() => {
      const inputs = [...document.querySelectorAll('input')];
      return inputs.map((el, i) => ({
        i, type: el.type, name: el.name, id: el.id,
        placeholder: el.placeholder || '',
        aria: el.getAttribute('aria-label') || '',
        visible: el.offsetParent !== null,
      }));
    })()
    """
    res = evaluate(ws, probe)
    value = (res.get("result") or {}).get("result", {}).get("value") or []
    print(f"\n找到 {len(value)} 个 input:")
    for item in value:
        print(f"  [{item['i']}] type={item['type']:10} name={item['name'][:24]:26} "
              f"placeholder={item['placeholder'][:22]:24} aria={item['aria'][:20]}")

    if not value:
        print("页面没有 input —— 可能没加载完或者结构不同")
        ws.close()
        return 0

    # 2) 填表（用原生 setter 触发 React/Vue 的 onChange）
    fill_js = f"""
    (() => {{
      const setVal = (el, v) => {{
        const proto = el instanceof HTMLTextAreaElement
            ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
        const setter = Object.getOwnPropertyDescriptor(proto, 'value').set;
        setter.call(el, v);
        el.dispatchEvent(new Event('input', {{ bubbles: true }}));
        el.dispatchEvent(new Event('change', {{ bubbles: true }}));
      }};
      const inputs = [...document.querySelectorAll('input')];
      let filled = [];
      for (const el of inputs) {{
        const hint = ((el.name || '') + (el.id || '') + (el.placeholder || '')
                      + (el.getAttribute('aria-label') || '')
                      + (el.type || '')).toLowerCase();
        if (el.type === 'password') {{
          setVal(el, {json.dumps(password)});
          filled.push('password');
        }} else if (hint.includes('email') || hint.includes('pass') === false
                   && (hint.includes('email') || hint.includes('phone')
                        || hint.includes('mail') || hint.includes('账号')
                        || hint.includes('邮箱') || hint.includes('手机')
                        || hint.includes('user'))) {{
          setVal(el, {json.dumps(email)});
          filled.push('account:' + (el.name || el.id || ''));
        }}
      }}
      return filled;
    }})()
    """
    res = evaluate(ws, fill_js)
    filled = (res.get("result") or {}).get("result", {}).get("value")
    print(f"\n填充结果: {filled}")

    # 3) 检查填写后的值
    check = """
    (() => {
      const inputs = [...document.querySelectorAll('input')];
      return inputs.map(el => ({type: el.type, len: (el.value || '').length}));
    })()
    """
    res = evaluate(ws, check)
    print(f"填后状态: {(res.get('result') or {}).get('result', {}).get('value')}")
    ws.close()
    return 0


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 1
    cmd = sys.argv[1]

    if cmd == "list":
        for p in pages():
            print(f"  {p.get('title', '')[:40]:42} {p.get('url', '')[:80]}")
        return 0

    if cmd == "eval":
        idx = int(sys.argv[2]) if len(sys.argv) > 2 else 0
        js = sys.argv[3] if len(sys.argv) > 3 else "1+1"
        all_pages = pages()
        if idx >= len(all_pages):
            print("页码超范围")
            return 1
        ws = connect(all_pages[idx])
        res = evaluate(ws, js)
        print(json.dumps(res, ensure_ascii=False)[:2000])
        ws.close()
        return 0

    if cmd == "fb-login":
        if len(sys.argv) < 4:
            print("需要 email 和 password")
            return 1
        return fb_login(sys.argv[2], sys.argv[3])

    print(f"未知命令 {cmd}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
