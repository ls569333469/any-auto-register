# -*- coding: utf-8 -*-
"""按 MuMu 自身机制轮换设备身份（官方 CLI，不改二进制、不动 data.vdi）。

用法：
    # 只看会生成什么、会执行什么命令（默认演练，不写任何东西）
    python tools/mumu_device_rotate.py generate --index 1
    python tools/mumu_device_rotate.py apply    --index 1

    # 真正执行（需实例已停止）
    python tools/mumu_device_rotate.py apply    --index 1 --yes --stop

    # 回读核对
    python tools/mumu_device_rotate.py verify   --index 1

    # 重置 App 安装级身份（device_id / family_device_id / id_for_aymh）
    python tools/mumu_device_rotate.py reset-app --serial 127.0.0.1:16416 --yes

依据：docs/MuMu模拟器多开设备参数生成机制逆向分析.docx
  - §9.1 `MuMuManager.exe setting -v <idx> -sk/-sv`（phone_brand/model/miit/imei/number）
  - §9.2 `MuMuManager.exe simulation -v <idx> -sk/-sv`（android_id/mac_address/imei/oaid/vdid）
  本仓已实测：simulation 支持上述 5 键；setting -aw 可写键含 phone_brand/imei/miit/model/number。

安全约束：
  - 默认演练；必须 --yes 才执行写操作
  - 实例运行时不写配置（MuMu 要求实例已停止），除非显式 --stop（先 shutdown）
  - 不执行 `pm clear`：会删除 /data/data/<pkg>/cache/lspatch，注入模块随之丢失
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from platforms.muse import device_profile as dp

MUMU_MANAGER = Path(r'D:\软件目录\MuMuPlayer\nx_main\MuMuManager.exe')

APP_PKG = 'com.facebook.aura'
PREFS_DIR = f'/data/data/{APP_PKG}/app_light_prefs/com.facebook.aura'

#: App 安装级身份与其派生态。换账号必须一并重置，否则会留下"旧上下文 + 新身份"。
#:
#: 依据 18.x 源码 com/facebook/aura/attribution/HatchDeviceIdentifiersReporter.java：
#:   KEY_PENDING_AUTH      = device_ids_pending_auth      （"registration" / "login"）
#:   KEY_PENDING_AUTH_MS   = device_ids_pending_auth_ms
#:   KEY_LAST_SENT_MS      = device_ids_last_sent_ms
#:   KEY_SUPPRESSED_COUNT  = device_ids_suppressed_count
#:   THROTTLE_MS = 3600000（1H）、PENDING_AUTH_MAX_AGE_MS = 86400000（24H）
#: 这些键落在 permanent:hatch_attribution —— 是一条独立于请求头的身份上报通道。
#: 若只换请求头而不清它，换身份后一旦越过 1H 门控，就会把"新身份 + 旧 registration"
#: 一起报给服务端，形成身份漂移特征。
IDENTITY_FILES = (
    'permanent:aura_device',                    # device_id / family_device_id / node_device_id
    'permanent:saved_aymh_info',                # id_for_aymh
    'permanent:hatch_attribution',              # device_ids_pending_auth / last_sent_ms / suppressed_count
    'permanent:native_login_remembered_accounts',   # 本机用过的账号记录（容量 NATIVE_LOGIN_MAX_ACCOUNT_ROWS=5）
    'permanent:native_login_one_tap',           # 一键登录 logins（加密）
)


def run(cmd: list[str], *, timeout: int = 60) -> tuple[int, str]:
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8',
                          errors='replace', timeout=timeout)
    return proc.returncode, (proc.stdout or '') + (proc.stderr or '')


def mumu(*args: str) -> dict | str:
    code, out = run([str(MUMU_MANAGER), *args])
    text = out.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return text


def instance_state(index: int) -> str:
    data = mumu('info', '-v', str(index))
    if isinstance(data, dict):
        for key in ('state', 'player_state', 'status'):
            if key in data:
                return str(data[key])
        # info 可能返回 {"0": {...}}
        for value in data.values():
            if isinstance(value, dict):
                for key in ('state', 'player_state', 'status'):
                    if key in value:
                        return str(value[key])
    return 'unknown'


def build_commands(index: int, profile: dict) -> list[list[str]]:
    """把 profile 翻译成 MuMuManager 命令序列（与 MuMu 自身写入路径一致）。"""
    phone = profile['phone']
    return [
        ['simulation', '-v', str(index), '-sk', 'android_id', '-sv', profile['android_id']],
        ['simulation', '-v', str(index), '-sk', 'imei', '-sv', phone['imei']],
        ['simulation', '-v', str(index), '-sk', 'mac_address', '-sv', profile['mac_address']],
        ['simulation', '-v', str(index), '-sk', 'vdid', '-sv', phone['vdid']],
        ['simulation', '-v', str(index), '-sk', 'oaid', '-sv', profile['oaid']],
        # setting 必须用 -k/-val（-sk/-sv 会报 not handle cmd，2026-12-08 实测）
        ['setting', '-v', str(index), '-k', 'phone_brand', '-val', phone['brand']],
        # phone_manufacturer 是只读键（errmsg=key not writable），不写
        ['setting', '-v', str(index), '-k', 'phone_model', '-val', phone['model']],
        ['setting', '-v', str(index), '-k', 'phone_miit', '-val', phone['miit']],
        # phone_imei 与 simulation.imei 是两处，必须同时改
        ['setting', '-v', str(index), '-k', 'phone_imei', '-val', phone['imei']],
    ]


def cmd_generate(args) -> int:
    profile = dp.gen_profile(index=args.index, batch_tail=args.batch_tail,
                             rng=None if args.seed is None else __import__('random').Random(args.seed))
    print(json.dumps(profile, ensure_ascii=False, indent=2))
    return 0


def cmd_apply(args) -> int:
    profile = dp.gen_profile(index=args.index, batch_tail=args.batch_tail)
    commands = build_commands(args.index, profile)

    print(f'=== 目标实例 {args.index} ===')
    print(json.dumps(profile, ensure_ascii=False, indent=2))
    print()
    print(f'=== 将执行的命令（{len(commands)} 条）===')
    for cmd in commands:
        print('  MuMuManager.exe ' + ' '.join(cmd))
    print()

    state = instance_state(args.index)
    print(f'实例状态: {state}')
    if state not in ('stop', 'stopped', '0', 'unknown') and not args.stop:
        print('实例可能仍在运行；MuMu 要求实例已停止才能改配置。')
        print('如需工具先关机再写入，请加 --stop。')
        return 2

    if not args.yes:
        print('演练模式：未写入任何内容。确认无误后加 --yes 执行。')
        return 0

    if args.stop and state not in ('stop', 'stopped', '0'):
        print('=== 关机 ===')
        print(' ', mumu('control', '-v', str(args.index), 'shutdown'))

    failures = []
    for cmd in commands:
        result = mumu(*cmd)
        printed = ' '.join(cmd[:5]) + ' ...'
        ok = isinstance(result, dict) and str(result.get('errcode', '0')) in ('0', '')
        print(f'  {"✅" if ok else "❌"} {printed}')
        if not ok:
            failures.append((cmd, result))

    print()
    if failures:
        print(f'写入失败 {len(failures)} 条：')
        for cmd, result in failures:
            print(f'  {cmd[2]} {cmd[4]} → {result}')
        return 1

    print('全部写入成功。')
    if not args.no_launch:
        print('=== 启动实例使 Build.* 生效 ===')
        print(' ', mumu('control', '-v', str(args.index), 'launch'))
    print()
    print('还需要做的一步：App 安装级身份（device_id / family_device_id / id_for_aymh）'
          '不会自动跟着变，需执行 reset-app 子命令。')
    return 0


def cmd_verify(args) -> int:
    print(f'=== 实例 {args.index} 回读 ===')
    sim = mumu('simulation', '-v', str(args.index))
    print('  simulation:')
    print('    ' + json.dumps(sim, ensure_ascii=False))
    settings = mumu('setting', '-v', str(args.index), '-aw')
    if isinstance(settings, dict):
        print('  setting（身份相关）:')
        for key in ('phone_brand', 'phone_manufacturer', 'phone_model', 'phone_miit',
                    'phone_imei', 'root_permission'):
            if key in settings:
                print(f'    {key} = {settings[key]}')
    return 0


def cmd_reset_app(args) -> int:
    adb = ['adb', '-s', args.serial, 'shell']
    print(f'=== 重置 App 安装级身份（{args.serial}）===')
    print('  注意：不使用 pm clear —— 那会删除 lspatch 注入缓存。')

    if not args.yes:
        print()
        print('  将执行：')
        print(f'    am force-stop {APP_PKG}')
        for name in IDENTITY_FILES:
            print(f'    备份后删除 {PREFS_DIR}/{name}')
        print()
        print('  演练模式：未执行。加 --yes 生效。')
        return 0

    print()
    print('  1) 强制停止 App')
    code, out = run(adb + [f'am force-stop {APP_PKG}'])
    print(f'     rc={code} {out.strip()[:80]}')

    backup_dir = Path('outputs/device-identity-backup') / args.serial.replace(':', '_')
    backup_dir.mkdir(parents=True, exist_ok=True)

    for name in IDENTITY_FILES:
        remote = f'{PREFS_DIR}/{name}'
        print(f'  2) {name}')
        code, content = run(adb + [f'su -c \'cat {remote}\''])
        if code == 0 and content.strip():
            (backup_dir / name.replace(':', '_')).write_text(content, encoding='utf-8')
            print(f'     已备份到 {backup_dir}')
        code, out = run(adb + [f'su -c \'rm -f {remote}\''])
        print(f'     删除 rc={code} {out.strip()[:60]}')

    print()
    print('  完成。下次启动 App 会重新生成 device_id / family_device_id / id_for_aymh。')
    print('  备份目录可回滚。')
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description='按 MuMu 机制轮换设备身份')
    sub = parser.add_subparsers(dest='action', required=True)

    g = sub.add_parser('generate', help='只生成参数，不写任何东西')
    g.add_argument('--index', type=int, required=True)
    g.add_argument('--batch-tail', type=int, default=None, help='同批次 IMEI 第 9-14 位')
    g.add_argument('--seed', type=int, default=None)
    g.set_defaults(func=cmd_generate)

    a = sub.add_parser('apply', help='写入 MuMu 配置（默认演练）')
    a.add_argument('--index', type=int, required=True)
    a.add_argument('--batch-tail', type=int, default=None)
    a.add_argument('--yes', action='store_true', help='真正执行')
    a.add_argument('--stop', action='store_true', help='先关机再写入')
    a.add_argument('--no-launch', action='store_true', help='写完后不自动启动')
    a.set_defaults(func=cmd_apply)

    v = sub.add_parser('verify', help='回读实例当前身份参数')
    v.add_argument('--index', type=int, required=True)
    v.set_defaults(func=cmd_verify)

    r = sub.add_parser('reset-app', help='重置 App 安装级身份（默认演练）')
    r.add_argument('--serial', required=True)
    r.add_argument('--yes', action='store_true')
    r.set_defaults(func=cmd_reset_app)

    args = parser.parse_args()
    if not MUMU_MANAGER.exists() and args.action != 'reset-app':
        print(f'找不到 MuMuManager.exe: {MUMU_MANAGER}')
        return 3
    return args.func(args)


if __name__ == '__main__':
    raise SystemExit(main())
