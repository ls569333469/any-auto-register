from fastapi import APIRouter

from core.plugin_catalog import list_catalog

router = APIRouter(prefix="/platforms", tags=["platforms"])


@router.get("")
def get_platforms():
    """返回平台目录。沿用 name / display_name / version，并补充状态与有效能力。

    不返回模块路径、entrypoint 或密钥。现有注册页仍应只使用带 register
    有效能力的平台；Muse 页面只消费自身能力状态。
    """
    from platforms.muse.app_registration_engine import protocol_enabled
    items = list_catalog()
    for item in items:
        if item.get("id") == "muse":
            item["app_protocol_enabled"] = protocol_enabled()
    return items
