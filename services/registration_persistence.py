"""公共注册保存入口；插件可在同一事务关联自己的结果，默认行为兼容原保存。"""
from core import db, registry


def save_registered_account(account):
    try:
        plugin = registry.get(getattr(account, "platform", ""))
    except KeyError:
        plugin = None
    callback = getattr(plugin, "registration_saved", None)
    if callback and getattr(plugin, "uses_registration_journal", lambda account: False)(account):
        saved = db.save_account(account, preserve_existing=True, after_save=callback)
        # 只在提交成功后回传持久化结果，事务回滚不能让调用者看到虚假的saved。
        account.extra = saved.get_extra()
        return saved
    return db.save_account(account)


def registration_save_failed(account):
    try:
        callback = getattr(registry.get(getattr(account, "platform", "")), "registration_save_failed", None)
    except KeyError:
        callback = None
    if callback:
        callback(account)
