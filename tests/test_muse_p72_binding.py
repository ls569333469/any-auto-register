"""节点映射与身份快照仅使用临时配置和假ADB/模块，不访问运行设备。"""
from pathlib import Path

import pytest

from platforms.muse import runtime_binding as binding
from platforms.muse.app_transport import TigonTransport


def write_node(root, name='node', identity='00000000-0000-0000-0000-000000000001', ports=(16416, 7555)):
    directory = root / name
    directory.mkdir()
    forwards = ''.join(f'<Forwarding proto="1" hostip="127.0.0.1" hostport="{p}" guestport="5555"/>' for p in ports)
    (directory / f'{name}.nemu').write_text(
        f'<VirtualBox xmlns="http://www.virtualbox.org/"><Machine uuid="{{{identity}}}">{forwards}</Machine></VirtualBox>', encoding='utf-8')


def test_node_aliases_share_identity_but_duplicate_old_port_is_rejected(tmp_path):
    write_node(tmp_path, ports=(16416, 5557, 7555))
    write_node(tmp_path, 'other', '00000000-0000-0000-0000-000000000002', (16384, 7555))
    nodes = binding.read_mumu_nodes(tmp_path)
    primary, _ = binding.node_for_forward('http://127.0.0.1:18082', '127.0.0.1:16416 tcp:18082 tcp:18081', nodes)
    alias, _ = binding.node_for_forward('http://127.0.0.1:18082', 'localhost:5557 tcp:18082 tcp:18081', nodes)
    assert primary['node_key'] == alias['node_key']
    with pytest.raises(binding.BindingError, match='唯一'):
        binding.node_for_forward('http://127.0.0.1:18082', '127.0.0.1:7555 tcp:18082 tcp:18081', nodes)


@pytest.mark.parametrize('forward', ['', '127.0.0.1:9999 tcp:18082 tcp:18081',
    '127.0.0.1:16416 tcp:18082 tcp:9999',
    '127.0.0.1:16416 tcp:18082 tcp:18081\n127.0.0.1:16416 tcp:18082 tcp:18081'])
def test_forward_must_uniquely_match_config(tmp_path, forward):
    write_node(tmp_path)
    with pytest.raises(binding.BindingError):
        binding.node_for_forward('http://127.0.0.1:18082', forward, binding.read_mumu_nodes(tmp_path))


def test_duplicate_uuid_and_unreadable_config_fail_closed(tmp_path):
    write_node(tmp_path)
    write_node(tmp_path, 'duplicate', ports=(16384,))
    with pytest.raises(binding.BindingError, match='重复'):
        binding.node_for_forward('http://127.0.0.1:18082', '127.0.0.1:16416 tcp:18082 tcp:18081', binding.read_mumu_nodes(tmp_path))
    (tmp_path / 'duplicate' / 'duplicate.nemu').write_text('invalid', encoding='utf-8')
    with pytest.raises(binding.BindingError, match='不可读'):
        binding.read_mumu_nodes(tmp_path)


def fake_collector(monkeypatch, tmp_path, processes='u0_a123 com.facebook.aura', version='versionName=18.0.0.8.161', header_id='actual-id'):
    from platforms.muse import tigon_bootstrap
    root = tmp_path / 'vms'
    root.mkdir()
    write_node(root)
    monkeypatch.setattr(tigon_bootstrap, 'manager_path', lambda: tmp_path / 'shell' / 'manager.exe')
    monkeypatch.setattr(tigon_bootstrap, 'adb_path', lambda: Path('fake-adb.exe'))
    calls = []
    def read(command):
        calls.append(command)
        suffix = command[1:]
        if suffix == ['forward', '--list']:
            return '127.0.0.1:16416 tcp:18082 tcp:18081'
        assert suffix[:3] == ['-s', '127.0.0.1:16416', 'shell']
        rest = suffix[3:]
        if rest == ['am', 'get-current-user']:
            return '0'
        if rest == ['ps', '-A', '-o', 'USER,NAME']:
            return processes
        assert rest == ['dumpsys', 'package', 'com.facebook.aura']
        return version
    monkeypatch.setattr(binding, '_read', read)
    def module_call(self, path, body, timeout):
        calls.append((self.host, self.port, path))
        assert path == '/device'
        return {'device_id': 'actual-id', 'user_agent': 'private-ua',
                'headers': {'X-FB-Device-ID': header_id}}
    monkeypatch.setattr(TigonTransport, '_call', module_call)
    return calls


def test_collection_reuses_one_snapshot_and_only_read_commands(monkeypatch, tmp_path):
    calls = fake_collector(monkeypatch, tmp_path)
    result = binding.collect_binding('http://localhost:18082')
    assert result.installation_id == 'ACTUAL-ID'
    assert result.android_user_id == 0
    assert result.app_version == '18.0.0.8.161'
    assert result.module_version is None
    assert calls[-1] == ('127.0.0.1', 18082, '/device')
    assert len(calls) == 5  # four read-only ADB commands, one module snapshot
    assert not {'headers', 'user_agent', 'endpoint', 'adb_serial'} & result.public().keys()
    assert result.private()['headers'] == [['X-FB-Device-ID', 'actual-id']]
    with pytest.raises(AttributeError):
        result.node_key = 'changed'


@pytest.mark.parametrize('processes,version,header_id', [
    ('u10_a123 com.facebook.aura', 'versionName=18', 'actual-id'),
    ('u0_a123 com.facebook.aura\nu10_a123 com.facebook.aura', 'versionName=18', 'actual-id'),
    ('u0_a123 another.app', 'versionName=18', 'actual-id'),
    ('u0_a123 com.facebook.aura', '', 'actual-id'),
    ('u0_a123 com.facebook.aura', 'versionName=18\nversionName=19', 'actual-id'),
    ('u0_a123 com.facebook.aura', 'versionName=18', 'wrong-id'),
])
def test_collection_rejects_unverified_identity(monkeypatch, tmp_path, processes, version, header_id):
    fake_collector(monkeypatch, tmp_path, processes, version, header_id)
    with pytest.raises(binding.BindingError):
        binding.collect_binding('http://127.0.0.1:18082')


def test_empty_installation_id_is_not_accepted(monkeypatch):
    monkeypatch.setattr(TigonTransport, '_call', lambda *args: {'device_id': '   '})
    with pytest.raises(Exception, match='未返回设备标识'):
        TigonTransport({}).device_identity()


def test_journal_id_never_replaces_observed_identity():
    from platforms.muse.app_storage import AppJournal, public_attempts
    journal = AppJournal(task_id='binding-local-test', email='fixture@example.test')
    journal.save({'device_id': 'APP-INSTALLATION', 'installation_id': 'APP-INSTALLATION'})
    result = public_attempts('binding-local-test')[0]
    assert result['device_id'] == 'APP-INSTALLATION'
    assert result['installation_id'] == 'APP-INSTALLATION'
    assert result['journal_installation_id'] == journal.device_id
    unknown = AppJournal(task_id='binding-unknown-test', email='unknown@example.test')
    unknown.save({})
    result = public_attempts('binding-unknown-test')[0]
    assert not result.get('device_id')
    assert result['journal_installation_id'] == unknown.device_id
