import json
from dataclasses import dataclass, field
from urllib.parse import urlsplit
from uuid import uuid4

from sqlmodel import Session, select
from core.config_store import ConfigItem
from core.db import engine
from core.secret_box import secret_box

PREFIX = "microsoft_reader_"
DEFAULT_URL = "https://microsoft-reader.duckdns.org/v1"
CIPHER = PREFIX + "api_key_cipher"
DEFAULTS = {PREFIX + "base_url": DEFAULT_URL, PREFIX + "folders": '["inbox","junkemail"]',
            PREFIX + "poll_interval_seconds": "5", PREFIX + "config_revision": ""}
PUBLIC_KEYS = [*DEFAULTS, PREFIX + "api_key_configured"]
WRITE_KEYS = {*DEFAULTS, PREFIX + "api_key", PREFIX + "api_key_clear"} - {PREFIX + "config_revision"}


@dataclass(frozen=True)
class ReaderConfig:
    base_url: str
    key: str = field(repr=False)
    folders: tuple[str, ...] = ("inbox", "junkemail")
    interval: int = 5
    revision: str = ""


def stored():
    # Reader 首版不采用 ConfigStore 的环境变量回退。
    with Session(engine) as s:
        return {i.key: i.value for i in s.exec(select(ConfigItem)).all() if i.key.startswith(PREFIX)}


def validate(values):
    url = str(values.get(PREFIX + "base_url") or DEFAULT_URL).strip().rstrip("/")
    p = urlsplit(url)
    # 读取 port 会拒绝非法端口文本与超出范围的端口。
    _ = p.port
    if p.scheme != "https" or not p.hostname or p.username or p.password or p.query or p.fragment or not p.path.endswith("/v1"):
        raise ValueError("Reader API 地址必须为 HTTPS 的 /v1 根地址，不含认证信息、查询参数或片段")
    try:
        folders = json.loads(values.get(PREFIX + "folders", DEFAULTS[PREFIX + "folders"]))
        if not isinstance(folders, list) or not folders or any(v not in {"inbox", "junkemail"} for v in folders):
            raise ValueError()
        interval = int(str(values.get(PREFIX + "poll_interval_seconds", "5")))
        if not 3 <= interval <= 60:
            raise ValueError()
    except (TypeError, ValueError):
        raise ValueError("Reader 文件夹至少选择收件箱或垃圾邮件之一；轮询间隔须为 3～60 秒整数") from None
    return {PREFIX + "base_url": url, PREFIX + "folders": json.dumps(list(dict.fromkeys(folders))),
            PREFIX + "poll_interval_seconds": str(interval)}


def prepare_update(data):
    relevant = {k: v for k, v in data.items() if k in WRITE_KEYS}
    if not relevant:
        return {}
    previous = stored()
    normal = validate({**DEFAULTS, **previous, **relevant})
    key = relevant.get(PREFIX + "api_key", "")
    clear = relevant.get(PREFIX + "api_key_clear", False)
    if not isinstance(key, str) or not isinstance(clear, bool):
        raise ValueError("Reader 密钥必须为字符串，清除标记必须为布尔值")
    key = key.strip()
    if key and clear:
        raise ValueError("不能同时替换和清除 Reader 密钥")
    if key in {"已配置", "********"} or any(c in key for c in "\r\n"):
        raise ValueError("请输入真实 Reader API Key")
    cipher = previous.get(CIPHER, "")
    # 已有密钥损坏时不允许空值或 clear 操作掩盖损坏。
    if cipher or key:
        secret_box.preflight([cipher] if cipher else [])
    if key:
        normal[CIPHER] = secret_box.encrypt(key.encode())
    elif clear:
        normal[CIPHER] = ""
    changed = any(previous.get(k, DEFAULTS.get(k, "")) != v for k, v in normal.items())
    if changed or not previous.get(PREFIX + "config_revision"):
        normal[PREFIX + "config_revision"] = str(uuid4())
    return normal


def public_config():
    values = stored()
    result = {**DEFAULTS, **{k: v for k, v in values.items() if k in DEFAULTS}}
    cipher = values.get(CIPHER, "")
    configured = False
    if cipher:
        try:
            secret_box.preflight([cipher])
            configured = bool(secret_box.decrypt(cipher))
        except Exception:
            pass
    result[PREFIX + "api_key_configured"] = configured
    return result


def load_config():
    values = stored()
    fields = validate({**DEFAULTS, **values})
    cipher = values.get(CIPHER, "")
    if not cipher:
        raise ValueError("Reader 尚未配置 API Key，请先保存服务配置")
    try:
        secret_box.preflight([cipher])
        key = secret_box.decrypt(cipher).decode()
    except Exception:
        raise ValueError("Reader 密钥无法解密，请检查凭据加密密钥") from None
    return ReaderConfig(fields[PREFIX + "base_url"], key, tuple(json.loads(fields[PREFIX + "folders"])),
                        int(fields[PREFIX + "poll_interval_seconds"]), values.get(PREFIX + "config_revision", ""))
