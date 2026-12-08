# -*- coding: utf-8 -*-
"""MuMu 设备参数生成器：按 MuMu 自身机制复刻，供注册链路使用。

依据 `docs/MuMu模拟器多开设备参数生成机制逆向分析.docx`：

- §6.1 IMEI：`86` + 4 位小池 + `0` + {4,5} + 6 位批次段 + Luhn 校验位（15 位）
- §6.2 MAC：`08` 前缀 + 5 字节随机（大写十六进制）
- §6.3 vdid：标准 UUIDv4
- §6.4 ginstance：`ginstance` + 常量 `140159` + 13 位数字
- §6.5 NAT 端口：`16384 + index*32` / `5555 + index*2` / 固定 `7555`
- §6.6 / §8 机型四元组：brand→model→miit→code 成组绑定，不跨品牌混搭
- 附录 B：miit / code 原始字符串序列

设计原则：**只复刻已验证的结构，不发明新字段**。文档 §9.4 明确列为"未验证"的部分
（IMEI 小池完整成员、ginstance 后 13 位生成器、miit↔code 完整配对顺序、
android_id 的 guest 侧算法）在本模块中都以"结构正确 + 取值来自实测池"处理，
不声称已还原其原始随机源。
"""
from __future__ import annotations

import random
import string
import uuid
from typing import Iterator

# ── §8 机型四元组池（文档实测出现的完整组合，brand→model→miit→code 成组绑定）──
MODEL_POOL: tuple[tuple[str, str, str, str], ...] = (
    ('HUAWEI', 'Pura 70 Ultra', 'HBP-AL00', 'HapburnP'),
    ('HUAWEI', 'nova 10', 'NCO-AL00', 'Nicole'),
    ('HONOR', '荣耀 50', 'NTH-AN00', 'Nottingham'),
    ('Samsung', 'Galaxy S24', 'SM-S9210', 'e1q'),
    ('Xiaomi', '14 Ultra', '24031PN0DC', 'aurora'),
    ('Redmi', 'K70', '23113RKC6C', 'vermeer'),
    ('vivo', 'S18 Pro', 'V2344A', 'PD2344'),
)

# ── 附录 B：二进制中 miit / code 的原始排列（用于扩展池，配对未逐项确认）──
MIIT_POOL: tuple[str, ...] = (
    'HBN-AL00', 'ALN-AL00', 'BRA-AL00', 'CET-AL00', 'ABR-AL80', 'DCO-AL00', 'HBP-AL00',
    'NCO-AL00', 'SM-S9210', 'SM-S7110', 'SM-A5560', 'SM-S9280', 'SM-S9080', 'SM-S9260',
    'SM-S9110', 'SM-G9900', 'SM-A5360', 'SM-A5260', 'SM-E5260', 'SM-C5560',
    'NTH-AN00', 'BVL-AN20', 'PGT-AN20', 'PGT-AN10', 'PGT-AN00', 'BVL-AN00', 'BVL-AN16',
    'LGE-AN10', 'SDY-AN00', 'YOK-AN10', 'RKY-AN00', 'PJJ110', 'PGBM10', 'PHY110', 'PGEM10',
    'PFGM00', 'PJB110', 'V2366GA', 'V2324HA', 'V2309A', 'V2185A', 'V2344A', 'V2241A', 'V2362A',
    'V2364A', 'V2284A', 'V2245A', 'V2203A', 'V2166A', '24031PN0DC', '23116PN5BC', '23127PN0CC',
    '2304FPN6DC', '2211133C', '2206122SC', '2206123SC', '2201123C', '23117RK66C', '23113RKC6C',
    '22041211A', '22041216C', '21091116AC', '23076RA4BC',
)

CODE_POOL: tuple[str, ...] = (
    'Hapburn', 'Allen', 'Barry', 'ALN-AL1', 'Draco', 'Cetus', 'Amber', 'Nicole', 'e1q', 'r11q',
    'a55x', 'e3q', 'b0q', 'e2q', 'dm1q', 'r9q', 'a53x', 'a52xq', 'f52x', 'm55xq', 'Nottingham',
    'Bvlgari', 'Piaget', 'Lange', 'Sandy', 'York', 'Rocky', 'daoxiang', 'ali', 'pangu', 'wukong',
    'odin-a', 'fanli', 'PD2366', 'PD2324', 'PD2309', 'PD2185', 'PD2344', 'PD2241', 'PD2362',
    'PD2364', 'PD2284', 'PD2245', 'PD2203', 'PD2166', 'aurora', 'shennong', 'houji', 'ishtar',
    'fuxi', 'unicorn', 'mayfly', 'cupid', 'manet', 'vermeer', 'rubens', 'xaga', 'evergo', 'sky',
)

#: §6.1 IMEI 第 3-6 位小池。文档 §9.4 说明完整成员未取全，此处只放实测出现过的 8 个值。
IMEI_MID_POOL: tuple[int, ...] = (7139, 8425, 3765, 4039, 7672, 1151, 89, 8410)

#: §6.4 ginstance 前缀常量（6/6 样本一致）。
GINSTANCE_PREFIX = 'ginstance140159'

#: §6.2 MAC 首字节恒为 0x08。
MAC_PREFIX = '08'

#: §6.5 端口基数。
ADB_PORT_BASE = 16384
ADB_PORT_STEP = 32
ADB_PORT_EX_BASE = 5555
ADB_PORT_EX_STEP = 2
ADB_PORT_OLD = 7555

_HEX = '0123456789abcdef'


def luhn_check_digit(body14: str) -> int:
    """给定前 14 位，计算第 15 位 Luhn 校验位（复刻文档 §8 实现）。"""
    if len(body14) != 14 or not body14.isdigit():
        raise ValueError('IMEI 前 14 位必须是 14 个数字')
    total = 0
    for i, ch in enumerate(reversed(body14)):
        d = int(ch)
        if i % 2 == 0:                      # 校验位在最右，body 从右往左第 1 位需 x2
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return (10 - total % 10) % 10


def luhn_valid(imei: str) -> bool:
    """校验 15 位 IMEI 是否满足 Luhn。"""
    if len(imei) != 15 or not imei.isdigit():
        return False
    return luhn_check_digit(imei[:14]) == int(imei[14])


def gen_imei(*, mid: int | None = None, flag: str | None = None,
             tail: int | None = None, rng: random.Random | None = None) -> str:
    """§6.1：`86` + 4 位小池 + `0` + {4,5} + 6 位批次段 + Luhn。

    `mid` / `flag` / `tail` 可显式指定，用于复现既有样本或让同批次共享 tail
    （文档实测：第 9-14 位在同批次内完全一致）。
    """
    pick = rng or random
    mid_value = mid if mid is not None else pick.choice(IMEI_MID_POOL)
    flag_value = flag if flag is not None else pick.choice(('4', '5'))
    tail_value = tail if tail is not None else pick.randint(0, 999999)
    body = '86' + f'{mid_value:04d}' + '0' + flag_value + f'{tail_value:06d}'
    return body + str(luhn_check_digit(body))


def gen_mac(*, rng: random.Random | None = None) -> str:
    """§6.2：`08` + 5 字节随机，大写十六进制。"""
    pick = rng or random
    return MAC_PREFIX + ''.join(pick.choice('0123456789ABCDEF') for _ in range(10))


def gen_vdid() -> str:
    """§6.3：标准 UUIDv4。"""
    return str(uuid.uuid4())


def gen_ginstance(*, digits: int | None = None, rng: random.Random | None = None) -> str:
    """§6.4：`ginstance140159` + 13 位数字（后 13 位生成器未定论，此处均匀随机）。"""
    pick = rng or random
    value = digits if digits is not None else pick.randint(0, 10 ** 13 - 1)
    return GINSTANCE_PREFIX + f'{value:013d}'


def gen_android_id(*, rng: random.Random | None = None) -> str:
    """Android SSAID 形态：16 位小写十六进制（对齐实测 `a7f3c9e21b6d4085`）。

    注意：真实 SSAID 由 guest 系统首次开机生成（文档 §4 阶段 C），
    这里生成的是喂给 `simulation.json` / `settings secure android_id` 的覆盖值。
    """
    pick = rng or random
    return ''.join(pick.choice(_HEX) for _ in range(16))


def nat_ports(index: int) -> dict[str, int]:
    """§6.5：确定性端口公式，不是随机值。"""
    if index < 0:
        raise ValueError('实例序号不能为负')
    return {
        'ADB_PORT': ADB_PORT_BASE + index * ADB_PORT_STEP,
        'ADB_PORT_EX': ADB_PORT_EX_BASE + index * ADB_PORT_EX_STEP,
        'ADB_PORT_OLD': ADB_PORT_OLD,
    }


def gen_phone(*, rng: random.Random | None = None) -> dict[str, str]:
    """§6.6：从内置池取**整组**机型四元组，不跨品牌混搭。"""
    pick = rng or random
    brand, model, miit, code = pick.choice(MODEL_POOL)
    return {'brand': brand, 'manufacturer': brand, 'model': model,
            'miit': miit, 'code': code, 'number': ''}


def gen_profile(*, index: int | None = None, batch_tail: int | None = None,
                rng: random.Random | None = None) -> dict:
    """生成一整套设备参数，字段名与 MuMu 配置保持一致。

    `batch_tail` 用于让同批次 IMEI 共享第 9-14 位（文档实测的批次特征）。
    """
    pick = rng or random
    phone = gen_phone(rng=pick)
    phone['imei'] = gen_imei(tail=batch_tail, rng=pick)
    phone['vdid'] = gen_vdid()
    profile = {
        'phone': phone,
        'ginstance': gen_ginstance(rng=pick),
        'mac_address': gen_mac(rng=pick),
        'android_id': gen_android_id(rng=pick),
        'oaid': str(uuid.uuid4()),
    }
    if index is not None:
        profile['index'] = index
        profile['nat'] = nat_ports(index)
    return profile


def iter_profiles(count: int, *, batch_tail: int | None = None,
                  index_start: int = 0, seed: int | None = None) -> Iterator[dict]:
    """批量生成；同一批共享 IMEI 批次段与随机源，便于复现。"""
    rng = random.Random(seed)
    for offset in range(count):
        yield gen_profile(index=index_start + offset, batch_tail=batch_tail, rng=rng)


def self_check() -> dict[str, object]:
    """用文档 §6.1 的 12 个真实 IMEI 反算校验位，验证 Luhn 复刻正确。"""
    samples = ('867139047576671', '868425041044033', '863765044439051', '864039042110216',
               '867672058221019', '861151058221010', '868425048221014', '860089058221013',
               '863765048221018', '868410048221016', '860089055747622', '867672051201851')
    results = {s: luhn_valid(s) for s in samples}
    return {'total': len(samples), 'passed': sum(results.values()), 'detail': results}
