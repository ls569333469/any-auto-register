"""Muse 注册输入的局部边界，不改变共享邮箱、代理或其他平台配置。"""
import re


def parse_bool(value, *, name="Muse选项") -> bool:
    if type(value) is bool:
        return value
    if type(value) is int and value in (0, 1):
        return value == 1
    if isinstance(value, str):
        text = value.strip().lower()
        if text in ("true", "1", "yes", "on"):
            return True
        if text in ("false", "0", "no", "off"):
            return False
    raise ValueError(f"{name}需要明确的布尔值")


def region_hint(value) -> str | None:
    if value is None or value == "":
        return None
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z]{2}", value.strip()):
        raise ValueError("Muse地区提示需要两位国家代码，不从IP或UA推断")
    return value.strip().upper()


def requested_region(extra: dict) -> str | None:
    enabled = parse_bool(extra.get("muse_send_region", False), name="muse_send_region")
    if not enabled:
        return None
    value = region_hint(extra.get("muse_region"))
    if value is None:
        raise ValueError("启用Muse地区提示时需要明确填写muse_region，不从代理IP推断")
    return value


def execution_origin(extra: dict) -> dict:
    """任务显式来源，仅为追踪元数据，不用于授权或认领账号/任务。"""
    source = extra.get('muse_execution_source', 'single')
    batch_id, attempt_no = extra.get('muse_batch_id'), extra.get('muse_batch_attempt_no')
    if source == 'single' and batch_id is None and attempt_no is None:
        return {'source': 'single', 'batch_id': None, 'attempt_no': None}
    if (source != 'batch' or type(batch_id) is not int or batch_id < 1
            or type(attempt_no) is not int or attempt_no < 1):
        raise ValueError('Muse批次来源需要明确的正整数batch_id和attempt_no')
    return {'source': 'batch', 'batch_id': batch_id, 'attempt_no': attempt_no}
