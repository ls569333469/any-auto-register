"""P72-07端点子项纯本地验证；不连接模块、不启动MuMu。"""
from types import SimpleNamespace

import pytest

from core.config_store import config_store
from core.task_runtime import NonRetryableRegisterError
from platforms.muse.module_endpoint import (
    canonical_module_endpoint, module_base_url, parse_module_endpoint,
    resolve_task_endpoint, use_module,
)


@pytest.fixture(autouse=True)
def clean_endpoint_sources(monkeypatch):
    monkeypatch.delenv('MUSE_MODULE_URL', raising=False)
    monkeypatch.setattr(config_store, 'get_all', lambda: {})


@pytest.mark.parametrize('value', [
    '', ' ', 18081, False, '127.0.0.1:18081', 'https://127.0.0.1:18081',
    'http://user:password@localhost:18081', 'http://localhost:invalid',
    'http://localhost:0', 'http://localhost:65536', 'http://localhost:18081/forward',
    'http://localhost:18081?node=1', 'http://localhost:18081#fragment',
    'http://local host:18081', 'http://localhost:\n18081',
])
def test_explicit_invalid_endpoint_never_falls_back(value):
    with pytest.raises(ValueError):
        parse_module_endpoint(value)


@pytest.mark.parametrize('value,expected', [
    ('http://localhost:18082/', 'http://127.0.0.1:18082'),
    (' http://127.0.0.1:18081 ', 'http://127.0.0.1:18081'),
    ('http://example.test', 'http://example.test:80'),
    ('http://[::1]:18083', 'http://[::1]:18083'),
])
def test_endpoint_canonicalization_is_explicit(value, expected):
    assert canonical_module_endpoint(value) == expected


def test_task_alias_conflict_and_legacy_compatibility():
    with pytest.raises(ValueError, match='冲突'):
        resolve_task_endpoint({'muse_module_url': 'http://localhost:18082',
                               'muse_attest_provider_url': 'http://localhost:18081'})
    assert resolve_task_endpoint({'muse_module_url': 'http://localhost:18082',
                                  'muse_attest_provider_url': 'http://127.0.0.1:18082/'}) == 'http://127.0.0.1:18082'
    assert resolve_task_endpoint({'muse_attest_provider_url': 'http://localhost:18083'}) == 'http://127.0.0.1:18083'


def test_global_invalid_values_do_not_fall_back(monkeypatch):
    monkeypatch.setattr(config_store, 'get_all', lambda: {'muse_module_url': 'invalid'})
    with pytest.raises(ValueError):
        module_base_url()
    monkeypatch.setenv('MUSE_MODULE_URL', 'https://localhost:18082')
    with pytest.raises(ValueError):
        module_base_url()


def test_context_freezes_endpoint_despite_global_change_and_restores(monkeypatch):
    from platforms.muse.app_transport import _parse_endpoint
    monkeypatch.setenv('MUSE_MODULE_URL', 'http://localhost:18082')
    frozen = resolve_task_endpoint({})
    with pytest.raises(RuntimeError):
        with use_module(frozen):
            monkeypatch.setenv('MUSE_MODULE_URL', 'http://localhost:18083')
            assert module_base_url() == 'http://127.0.0.1:18082'
            assert _parse_endpoint(None) == ('127.0.0.1', 18082)
            with use_module('http://localhost:18084'):
                assert module_base_url().endswith(':18084')
            assert module_base_url().endswith(':18082')
            raise RuntimeError('interrupt')
    assert module_base_url().endswith(':18083')


def test_engine_resolves_once_and_rejects_conflicts_before_work(monkeypatch):
    from platforms.muse.app_registration_engine import MuseAppRegistrationEngine
    engine = MuseAppRegistrationEngine(SimpleNamespace(config=SimpleNamespace(extra={})))
    monkeypatch.setenv('MUSE_MODULE_URL', 'http://localhost:18082')
    def inner(email):
        monkeypatch.setenv('MUSE_MODULE_URL', 'http://localhost:18083')
        return module_base_url()
    monkeypatch.setattr(engine, '_run_inner', inner)
    assert engine.run().endswith(':18082')
    engine.extra = {'muse_module_url': 'http://localhost:18082',
                    'muse_attest_provider_url': 'http://localhost:18081'}
    monkeypatch.setattr(engine, '_run_inner', lambda _: pytest.fail('conflict reached registration'))
    with pytest.raises(NonRetryableRegisterError, match='冲突'):
        engine.run()


def test_custom_endpoint_failure_cannot_recover_default_device(monkeypatch):
    from platforms.muse import tigon_bootstrap
    monkeypatch.setattr(tigon_bootstrap, 'module_health', lambda: False)
    monkeypatch.setattr(tigon_bootstrap, '_run', lambda *args, **kwargs: pytest.fail('default device changed'))
    with use_module('http://localhost:18082'):
        with pytest.raises(RuntimeError, match='未启动或重连默认'):
            tigon_bootstrap.ensure_ready()


def test_health_probe_uses_selected_endpoint(monkeypatch):
    import io
    import socket
    import urllib.request
    from platforms.muse import tigon_bootstrap
    targets = []
    class Socket:
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass
    def connect(address, **kwargs):
        targets.append(address)
        return Socket()
    def open_url(url, **kwargs):
        targets.append(url)
        return io.BytesIO(b'{"ok":true}')
    monkeypatch.setattr(socket, 'create_connection', connect)
    monkeypatch.setattr(urllib.request, 'urlopen', open_url)
    with use_module('http://localhost:18082'):
        assert tigon_bootstrap.module_health() is True
    assert targets == [('127.0.0.1', 18082), 'http://127.0.0.1:18082/health']
