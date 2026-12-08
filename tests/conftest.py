"""测试期的数据库隔离。

``core.db`` 在 import 时就按 ``DATABASE_URL`` 建好 engine，所以这里必须在任何
测试模块 import 之前改环境变量 —— conftest 是 pytest 唯一保证先于测试模块执行
的入口。跑测试不再往仓库根目录写 ``account_manager.db``，也不会读到上一次跑
留下的脏数据。

建表同样放在这里：生产环境由 ``main.py`` 启动时调 ``init_db()``，测试里没人调，
不建表的话所有落库路径都会撞上 ``no such table``。``configs`` 表定义在
``core.config_store`` 里，不 import 它就不会进 ``SQLModel.metadata``。
"""

import os
import tempfile

_TMP_DB_DIR = tempfile.TemporaryDirectory()
os.environ["DATABASE_URL"] = f"sqlite:///{os.path.join(_TMP_DB_DIR.name, 'test.db')}"
os.environ["CREDENTIAL_ENCRYPTION_KEY_FILE"] = os.path.join(_TMP_DB_DIR.name, "credential_key")
os.environ.pop("CREDENTIAL_ENCRYPTION_KEY", None)

import core.config_store  # noqa: E402,F401  注册 configs 表
from core.db import init_db  # noqa: E402  必须在 DATABASE_URL 设好之后再 import

init_db()


import pytest


@pytest.fixture
def muse_bound_runtime(monkeypatch, tmp_path):
    """旧维护用例显式采用假节点；真实缺绑定/冲突由P72专用用例验证。"""
    from platforms.muse import runtime_binding as runtime
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'control'))
    binding = runtime.RuntimeBinding(node_key='mumu:fixture', endpoint='http://127.0.0.1:18081',
        adb_serial='127.0.0.1:16416', installation_id='APP-INSTALLATION', android_user_id=0,
        app_version='18.0.0.8.161', identity_observed_at='2026-12-08T00:00:00Z')
    monkeypatch.setattr(runtime, 'load_attempt_binding', lambda _: binding)
    monkeypatch.setattr(runtime, 'locate_node', lambda _: ({'node_key': binding.node_key}, binding.adb_serial))
    monkeypatch.setattr(runtime, 'collect_binding', lambda _: binding)
    monkeypatch.setattr(runtime, '_read', lambda *_: pytest.fail('unexpected real ADB call'))
    return binding


def pytest_sessionfinish(session, exitstatus):
    from core.db import engine

    engine.dispose()
    try:
        _TMP_DB_DIR.cleanup()
    except PermissionError:
        pass
