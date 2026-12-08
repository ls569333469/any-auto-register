"""P72只读节点绑定：现有MuMu配置+实际ADB转发+模块安装身份。"""
from dataclasses import dataclass, field, asdict
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import re
import subprocess
from uuid import UUID
import xml.etree.ElementTree as ET

from .module_endpoint import canonical_module_endpoint, parse_module_endpoint

_ACTIVE = ContextVar('muse_runtime_binding', default=None)


def current_binding():
    return _ACTIVE.get()


@contextmanager
def binding_scope(binding):
    token = _ACTIVE.set(binding)
    try:
        yield binding
    finally:
        _ACTIVE.reset(token)


class BindingError(ValueError):
    def __init__(self, state, message):
        super().__init__(message)
        self.state = state


@dataclass(frozen=True)
class RuntimeBinding:
    node_key: str
    endpoint: str = field(repr=False)
    adb_serial: str = field(repr=False)
    installation_id: str
    android_user_id: int
    app_version: str
    identity_observed_at: str
    package_name: str = 'com.facebook.aura'
    module_version: str | None = None
    config_source: str = field(default='', repr=False)
    config_sha256: str = field(default='', repr=False)
    headers: tuple = field(default=(), repr=False)
    user_agent: str | None = field(default=None, repr=False)
    binding_version: int = 1
    binding_state: str = 'bound'

    def public(self):
        from .public_schema import BINDING
        return {key: value for key, value in asdict(self).items() if key in BINDING}

    def private(self):
        result = asdict(self)
        result['headers'] = [list(pair) for pair in self.headers]
        return result


def read_mumu_nodes(root):
    """仅读.nemu，保留别名碰撞以便拒绝，不能用当前端口当node_key。"""
    nodes = []
    for path in sorted(Path(root).glob('*/*.nemu')):
        try:
            raw = path.read_bytes()
            tree = ET.fromstring(raw)
            machine = next(item for item in tree.iter() if item.tag.rsplit('}', 1)[-1] == 'Machine')
            identity = str(UUID(machine.attrib['uuid'].strip('{}')))
            aliases = set()
            for item in machine.iter():
                if item.tag.rsplit('}', 1)[-1] != 'Forwarding':
                    continue
                if item.get('proto') != '1' or item.get('guestport') != '5555':
                    continue
                host = item.get('hostip')
                if host not in ('127.0.0.1', 'localhost'):
                    continue
                port = int(item.attrib['hostport'])
                if not 1 <= port <= 65535:
                    continue
                aliases.add(f'127.0.0.1:{port}')
            nodes.append({'node_key': 'mumu:' + identity, 'aliases': sorted(aliases),
                          'config_source': str(path.resolve()), 'config_sha256': sha256(raw).hexdigest()})
        except (OSError, ValueError, KeyError, StopIteration, ET.ParseError):
            raise BindingError('configuration_conflict', 'MuMu实例配置不可读，不能排除别名冲突') from None
    return nodes


def node_for_forward(endpoint, forward_text, nodes):
    host, port = parse_module_endpoint(endpoint)
    if host != '127.0.0.1':
        raise BindingError('unavailable', '当前仅能验证本机ADB转发的MuMu节点')
    forwards = [line.split() for line in forward_text.splitlines()]
    matches = [parts for parts in forwards if len(parts) == 3 and parts[1] == f'tcp:{port}']
    if len(matches) != 1 or matches[0][2] != 'tcp:18081':
        raise BindingError('configuration_conflict', 'Muse模块端口没有唯一且匹配的ADB转发')
    serial = matches[0][0]
    alias = serial.replace('localhost:', '127.0.0.1:', 1)
    candidates = [node for node in nodes if alias in node['aliases']]
    if len(candidates) != 1:
        raise BindingError('configuration_conflict', 'ADB别名无法唯一对应MuMu实例UUID')
    node = candidates[0]
    if sum(other['node_key'] == node['node_key'] for other in nodes) != 1:
        raise BindingError('configuration_conflict', 'MuMu配置存在重复实例UUID')
    return node, serial


def _read(command):
    try:
        result = subprocess.run(command, capture_output=True, text=True, encoding='utf-8',
                                errors='replace', timeout=15, check=False)
    except (OSError, subprocess.TimeoutExpired):
        raise BindingError('unavailable', '设备只读身份检查不可用或超时') from None
    if result.returncode != 0:
        raise BindingError('unavailable', '设备只读身份检查失败，未启动或重连实例')
    return result.stdout


def _try_read(command):
    """容错只读：不可用时返回 None，不抛异常。

    只用于可选信息采集（例如模块哈希）。必需信息仍走 _read，读不到必须失败。
    """
    try:
        result = subprocess.run(command, capture_output=True, text=True, encoding='utf-8',
                                errors='replace', timeout=15, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0:
        return None
    return result.stdout


#: 唯一支持的 Muse App 版本（P72-01 基线：18.x 单一版本）。
#:
#: 只维护这一个 18.x：19.x 及其他临时包一律不参与链路。理由不是"18 更好"，
#: 而是多版本并存会让协议字段、UA、设备身份采集点无法形成单一基线，
#: 出问题时无法区分是代码变了还是版本变了。升级时只改这一处。
SUPPORTED_APP_VERSIONS = ('18.0.0.8.161',)


#: 唯一允许的转发模块（LSPatch 注入进 App 进程，提供 /device 与 /forward）。
#:
#: 设备上的三个 com.dsh.* 需要分清：
#:   com.dsh.musetest      —— 本常量。LSPatch 注入，跑在 App 进程内，端口 18081，
#:                            承担 tigon 转发与 /device；这是唯一参与注册链路的模块。
#:   com.dsh.attestor      —— pm 独立安装，端口 18082，只读 device.json；不在 App 进程内。
#:   com.dsh.attestprobe   —— pm 独立安装的探测工具，不参与链路。
#:
#: 不按 `com.dsh.` 前缀在缓存里取首个：缓存目录可能残留旧模块目录，
#: 取首个会把过期模块的哈希当成当前模块身份。
MODULE_PACKAGE = 'com.dsh.musetest'


def _module_apks(prefix, cache, entry):
    """列出某个模块目录下的 (文件名, sha256)；只读，失败返回空列表。"""
    files = _try_read(prefix + [f"su -c 'ls {cache}/{entry}'"])
    if not files:
        return []
    found = []
    for name in files.split():
        if not name.endswith('.apk'):
            continue
        digest = _try_read(prefix + [f"su -c 'sha256sum {cache}/{entry}/{name}'"])
        if not digest:
            continue
        parts = digest.split()
        if parts and re.fullmatch(r'[0-9a-f]{64}', parts[0]):
            found.append((name, parts[0]))
    return found


def read_module_identity(prefix, package_name, *, module_package=MODULE_PACKAGE):
    """读固定模块的 `<包名>@<APK SHA256>`；读不到或不确定返回 None。

    现实约束：模块以 LSPatch 注入形式存在，不走 pm 安装，路径位于
    /data/data/<宿主包>/cache/lspatch/<模块包>/<随机数>.apk，普通 shell 无权限，
    必须 su。只读：不安装、不启动、不修改任何模块或设备状态。

    与旧实现的区别（P72-11「固定唯一插件」）：不再遍历缓存里所有 `com.dsh.*`
    条目并返回首个。现在只认 `module_package`，且该目录下必须恰好一个 APK；
    0 个或多个都返回 None —— 不确定时宁可不给结论，也不拿旧模块或首个候选冒充。
    """
    cache = f'/data/data/{package_name}/cache/lspatch'
    # adb shell 会把多个参数用空格拼接后交给远端 shell，因此 su -c 的命令
    # 必须整体作为一个参数传入，否则 su 只取到第一个词（曾导致误把路径当用户名）。
    listing = _try_read(prefix + [f"su -c 'ls {cache}'"])
    if not listing:
        return None
    if module_package not in listing.split():
        return None                      # 固定模块不在缓存里：不退回任何其他 com.dsh.*
    apks = _module_apks(prefix, cache, module_package)
    if len(apks) != 1:
        return None                      # 0 个或多个 APK：不确定，不用首个冒充
    _, digest = apks[0]
    return f'{module_package}@{digest}'


def module_candidates(prefix, package_name):
    """列出注入缓存里所有 `com.dsh.*` 模块及其 APK 哈希，供诊断与审计。

    只读。返回 [{'package','file','sha256','selected'}]；
    `selected` 表示该条目是否为 MODULE_PACKAGE（即真正参与链路的那一个）。
    """
    cache = f'/data/data/{package_name}/cache/lspatch'
    listing = _try_read(prefix + [f"su -c 'ls {cache}'"])
    if not listing:
        return []
    out = []
    for entry in sorted(listing.split()):
        if not entry.startswith('com.dsh.'):
            continue
        for name, digest in _module_apks(prefix, cache, entry):
            out.append({'package': entry, 'file': name, 'sha256': digest,
                        'selected': entry == MODULE_PACKAGE})
    return out


def locate_node(endpoint):
    """只读取本地映射；供获取节点锁前使用，不请求模块或业务服务。"""
    from .tigon_bootstrap import adb_path, manager_path
    endpoint = canonical_module_endpoint(endpoint)
    nodes = read_mumu_nodes(manager_path().parent.parent / 'vms')
    forwards = _read([str(adb_path()), 'forward', '--list'])
    return node_for_forward(endpoint, forwards, nodes)


def collect_binding(endpoint):
    """不执行connect/forward/launch/force-stop，不从旧账号猜节点。"""
    from .tigon_bootstrap import adb_path
    from .app_transport import TigonTransport
    endpoint = canonical_module_endpoint(endpoint)
    node, serial = locate_node(endpoint)
    prefix = [str(adb_path()), '-s', serial, 'shell']
    current = _read(prefix + ['am', 'get-current-user']).strip()
    if not re.fullmatch(r'\d+', current):
        raise BindingError('unavailable', '未读取到Android当前用户')
    user_id = int(current)
    processes = _read(prefix + ['ps', '-A', '-o', 'USER,NAME'])
    app_users = set()
    for line in processes.splitlines():
        parts = line.split()
        if len(parts) != 2 or parts[1] != 'com.facebook.aura':
            continue
        match = re.fullmatch(r'u(\d+)_a\d+', parts[0])
        if match:
            app_users.add(int(match.group(1)))
        elif parts[0].isdigit():
            app_users.add(int(parts[0]) // 100000)
        else:
            raise BindingError('unavailable', 'Muse进程所属Android用户无法核对')
    if app_users != {user_id}:
        raise BindingError('configuration_conflict', 'Muse进程与当前Android用户不唯一或不一致')
    package = _read(prefix + ['dumpsys', 'package', 'com.facebook.aura'])
    versions = set(re.findall(r'^\s*versionName=([^\s]+)', package, flags=re.M))
    if len(versions) != 1:
        raise BindingError('unavailable', 'Muse安装版本无法唯一确认')
    app_version = versions.pop()
    if app_version not in SUPPORTED_APP_VERSIONS:
        raise BindingError(
            'configuration_conflict',
            f'App版本 {app_version} 不在支持列表 {SUPPORTED_APP_VERSIONS}；'
            '当前只维护 18.x 单一版本，换版本需先更新支持列表再执行')
    host, port = parse_module_endpoint(endpoint)
    probe = TigonTransport({}, host=host, port=port)
    installation = probe.device_identity()
    headers = probe.device_headers()
    header_id = next((value for key, value in headers.items() if key.lower() == 'x-fb-device-id'), None)
    if header_id is not None and str(header_id).strip().upper() != installation:
        raise BindingError('identity_changed', '模块安装ID与设备头快照不一致')
    module_version = read_module_identity(prefix, 'com.facebook.aura')
    return RuntimeBinding(endpoint=endpoint, adb_serial=serial, installation_id=installation,
        android_user_id=user_id, app_version=app_version,
        module_version=module_version,
        identity_observed_at=datetime.now(timezone.utc).isoformat(),
        headers=tuple((str(key), str(value)) for key, value in headers.items()),
        user_agent=probe.app_user_agent, **{key: node[key] for key in
            ('node_key', 'config_source', 'config_sha256')})


def load_attempt_binding(attempt_id):
    """历史账号必须已有密文绑定；不借当前全局端点自动认领。"""
    from sqlmodel import Session
    from core import db
    from .app_storage import private_result
    with Session(db.engine) as session:
        row = session.get(db.MuseAttempt, attempt_id)
        if row is None:
            raise BindingError('not_found', '尝试记录不存在')
        try:
            public = private_result(row)
            if not isinstance(public, dict):
                raise ValueError()
        except Exception:
            raise BindingError('unavailable', '保存的绑定证据不可读取，未改用默认设备') from None
    raw = public.get('runtime_binding_private')
    if not isinstance(raw, dict):
        raise BindingError('legacy_unbound', '历史记录缺少明确节点绑定，未查询当前默认设备')
    try:
        binding = RuntimeBinding(**{**raw, 'headers': tuple(tuple(pair) for pair in raw.get('headers', []))})
        if (binding.binding_version != 1 or binding.binding_state != 'bound'
                or not isinstance(binding.node_key, str) or not binding.node_key.startswith('mumu:')
                or not isinstance(binding.installation_id, str) or not binding.installation_id.strip()
                or type(binding.android_user_id) is not int or binding.android_user_id < 0
                or binding.package_name != 'com.facebook.aura'
                or not isinstance(binding.app_version, str) or not binding.app_version.strip()
                or not binding.adb_serial):
            raise ValueError()
        if any(len(pair) != 2 or not all(isinstance(item, str) for item in pair)
               for pair in binding.headers):
            raise ValueError()
        canonical_module_endpoint(binding.endpoint)
        summary = public.get('runtime_binding')
        if not isinstance(summary, dict) or summary != binding.public():
            raise ValueError()
        for key in ('device_id', 'installation_id'):
            if public.get(key) and str(public[key]).upper() != binding.installation_id.upper():
                raise ValueError()
    except (ValueError, TypeError, KeyError):
        raise BindingError('configuration_conflict', '保存的节点绑定不完整或与账号身份冲突') from None
    return binding


def assert_same_binding(expected, observed):
    if expected.node_key != observed.node_key:
        raise BindingError('configuration_conflict', '模块转发已指向其他MuMu实例')
    if expected.installation_id.upper() != observed.installation_id.upper():
        raise BindingError('identity_changed', 'App安装身份已变化，未重绑定旧账号')
    if any(getattr(expected, key) != getattr(observed, key) for key in
           ('android_user_id', 'package_name', 'app_version')):
        raise BindingError('configuration_conflict', 'Android用户或App版本与保存的绑定不一致')
    if expected.module_version is not None and expected.module_version != observed.module_version:
        raise BindingError('configuration_conflict', '模块版本与保存的绑定不一致')


def check_active_binding():
    """受控业务请求前复核；不将进程锁误称为外部ADB/UI不能改变设备。"""
    binding = current_binding()
    if binding is None:
        return  # 独立底层适配器/离线测试；业务入口负责建立受控作用域。
    from .node_control import check_permission
    from .node_guard import NodeControlBlocked
    try:
        check_permission(binding.node_key)
    except NodeControlBlocked as exc:
        raise BindingError(exc.state, '节点已停止自动操作，等待人工接管或交还核对') from None
    from .node_guard import held_node
    if held_node() != binding.node_key:
        raise BindingError('configuration_conflict', '业务调用缺少所绑定节点的独占锁')
    try:
        observed = collect_binding(binding.endpoint)
    except BindingError:
        raise
    except Exception:
        raise BindingError('unavailable', '业务请求前无法复核绑定身份') from None
    assert_same_binding(binding, observed)


def request_headers(token=None):
    """维护调用使用本轮核对的模块快照，不复制历史设备头或补造Android UA。"""
    binding = current_binding()
    if binding is None:
        raise BindingError('unavailable', '维护调用缺少明确的运行时绑定')
    from .app_transport import USER_AGENT
    headers = {key: value for key, value in binding.headers
               if key.lower() not in ('authorization', 'accept', 'content-type', 'x-api-version')}
    if not any(key.lower() == 'user-agent' for key in headers):
        headers['User-Agent'] = binding.user_agent or USER_AGENT
    headers.update({'Accept': 'application/json', 'X-API-Version': '1.0.0',
                    'Content-Type': 'application/json; charset=utf-8'})
    if token is not None:
        headers['Authorization'] = 'Bearer ' + token
    return headers


@contextmanager
def locked_binding(endpoint, expected=None):
    """先锁节点再读取运行时；二次映射防止取锁前后转发被改动。"""
    from .node_guard import node_guard
    from .module_endpoint import use_module
    endpoint = canonical_module_endpoint(endpoint)
    node, _ = locate_node(endpoint)
    if expected is not None and node['node_key'] != expected.node_key:
        raise BindingError('configuration_conflict', '保存的端点已映射至其他节点')
    with node_guard(node['node_key']), use_module(endpoint):
        try:
            observed = collect_binding(endpoint)
        except BindingError:
            raise
        except Exception:
            raise BindingError('unavailable', '无法读取目标节点运行时身份') from None
        if observed.node_key != node['node_key']:
            raise BindingError('configuration_conflict', '取得节点锁时转发映射已变化')
        if expected is not None:
            assert_same_binding(expected, observed)
        with binding_scope(observed):
            yield observed
