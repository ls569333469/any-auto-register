"""通过 CDP 发送真实鼠标/键盘事件（比 element.click() 更可靠）。

用法：
  python tools/cdp_input.py click <x> <y> [page_keyword]
  python tools/cdp_input.py type <text> [page_keyword]
  python tools/cdp_input.py key <key> [page_keyword]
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
    return requests.get(CDP + "/json", timeout=12, proxies=NO_PROXY).json()


def pick(keyword: str = "") -> dict | None:
    for p in pages():
        if not keyword or keyword.lower() in (p.get("url") or "").lower():
            return p
    return None


class Cdp:
    def __init__(self, page: dict):
        self.ws = websocket.create_connection(page["webSocketDebuggerUrl"],
                                              timeout=30, suppress_origin=True)
        self._id = 0

    def call(self, method: str, params: dict) -> dict:
        self._id += 1
        self.ws.send(json.dumps({"id": self._id, "method": method, "params": params}))
        deadline = time.time() + 20
        while time.time() < deadline:
            data = json.loads(self.ws.recv())
            if data.get("id") == self._id:
                return data
        return {}

    def click(self, x: float, y: float) -> None:
        base = {"x": x, "y": y, "button": "left", "clickCount": 1}
        self.call("Input.dispatchMouseEvent", {**base, "type": "mouseMoved"})
        time.sleep(0.05)
        self.call("Input.dispatchMouseEvent", {**base, "type": "mousePressed"})
        time.sleep(0.08)
        self.call("Input.dispatchMouseEvent", {**base, "type": "mouseReleased"})

    def type_text(self, text: str) -> None:
        for ch in text:
            self.call("Input.dispatchKeyEvent", {"type": "char", "text": ch})
            time.sleep(0.02)

    def press_key(self, key: str) -> None:
        self.call("Input.dispatchKeyEvent", {"type": "keyDown", "key": key})
        time.sleep(0.05)
        self.call("Input.dispatchKeyEvent", {"type": "keyUp", "key": key})

    def close(self) -> None:
        self.ws.close()


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 1
    cmd = sys.argv[1]

    if cmd == "click":
        x, y = float(sys.argv[2]), float(sys.argv[3])
        kw = sys.argv[4] if len(sys.argv) > 4 else ""
        page = pick(kw)
        if not page:
            print("找不到页面")
            return 1
        print(f"页面: {page.get('title', '')[:40]}")
        c = Cdp(page)
        c.click(x, y)
        print(f"已点击 ({x}, {y})")
        c.close()
        return 0

    if cmd == "type":
        text = sys.argv[2]
        kw = sys.argv[3] if len(sys.argv) > 3 else ""
        page = pick(kw)
        if not page:
            print("找不到页面")
            return 1
        c = Cdp(page)
        c.type_text(text)
        print(f"已输入 {len(text)} 个字符")
        c.close()
        return 0

    if cmd == "key":
        key = sys.argv[2]
        kw = sys.argv[3] if len(sys.argv) > 3 else ""
        page = pick(kw)
        if not page:
            print("找不到页面")
            return 1
        c = Cdp(page)
        c.press_key(key)
        print(f"已按键 {key}")
        c.close()
        return 0

    print(f"未知命令 {cmd}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
