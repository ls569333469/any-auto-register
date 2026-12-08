# -*- coding: utf-8 -*-
"""P72-09：node_guard 覆盖所有远端入口（同主机单节点锁）。

本测试把「哪些入口会碰远端、各自靠哪条守卫」固化成清单：
- 任一远端入口缺守卫 → 失败
- 新增路由未分类 → 失败（必须显式声明是远端还是纯本地）

这样以后加接口不能静默绕过人工接管/节点锁。
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

SOURCE = Path(__file__).resolve().parents[1] / "api" / "muse.py"

#: 会触发远端访问的入口，以及它必须命中的守卫符号（任一命中即可）。
REMOTE_ENTRYPOINTS: dict[str, tuple[str, ...]] = {
    "GET /accounts/{account_id}/control": ("node_control", "node_guard"),
    "POST /accounts/{account_id}/control": ("node_control", "node_guard"),
    "POST /accounts/refresh": ("live_state",),
    "POST /accounts/{account_id}/repair": ("repair_",),
    "POST /batches": ("muse_batch", "start_batch"),
    "POST /batches/{batch_id}/resume": ("muse_batch", "start_batch"),
}

#: 明确不碰远端的入口：纯进程内投递或纯本地持久化，不需要节点锁。
LOCAL_ONLY: frozenset[str] = frozenset({
    "GET /status",
    "GET /attempts",
    "GET /tasks/{task_id}",
    "POST /tasks/{task_id}/input",          # 只把 OTP/条款交给已在运行的进程内任务
    "POST /attempts/{attempt_id}/recover",  # 只把已拿到的凭据补存到本地库
    "GET /batches/schema",
    "GET /batches",
    "GET /batches/{batch_id}",
    "POST /batches/{batch_id}/stop",
    "GET /batches/{batch_id}/csv",
})


def _routes() -> dict[str, list[str]]:
    """返回 {「METHOD /path」: 该路由函数体源码行}。"""
    lines = SOURCE.read_text(encoding="utf-8").split("\n")
    starts = [i for i, l in enumerate(lines) if re.match(r"@router\.(get|post|put|delete|patch)\(", l)]
    starts.append(len(lines))
    out: dict[str, list[str]] = {}
    for k in range(len(starts) - 1):
        head, body_end = starts[k], starts[k + 1]
        m = re.match(r"@router\.(get|post|put|delete|patch)\((['\"])([^'\"]+)\2", lines[head])
        if not m:
            continue
        key = f"{m.group(1).upper()} {m.group(3)}"
        out[key] = lines[head:body_end]
    return out


def test_every_route_is_classified():
    """所有路由必须显式归类为远端或纯本地，不允许漏判。"""
    routes = set(_routes())
    declared = set(REMOTE_ENTRYPOINTS) | LOCAL_ONLY
    undeclared = sorted(routes - declared)
    assert not undeclared, (
        "发现未分类路由，必须判断它是否碰远端并加守卫后再登记：\n  " + "\n  ".join(undeclared)
    )
    stale = sorted(declared - routes)
    assert not stale, f"清单里的路由在代码中已不存在，需同步删除：\n  " + "\n  ".join(stale)


@pytest.mark.parametrize("signature,guards", sorted(REMOTE_ENTRYPOINTS.items()))
def test_remote_entrypoint_has_guard(signature, guards):
    """远端入口的函数体里必须出现守卫符号。"""
    body = "\n".join(_routes()[signature])
    hit = [g for g in guards if g in body]
    assert hit, f"{signature} 未命中任何守卫（期望其一：{guards}），远端访问会绕过节点锁/人工接管"


def test_local_only_entries_do_not_touch_remote():
    """纯本地入口不得出现远端调用符号，否则必须从 LOCAL_ONLY 移出。"""
    forbidden = ("_post(", "requests.", "node_guard(", "client.")
    offenders = []
    routes = _routes()
    for signature in sorted(LOCAL_ONLY & set(routes)):
        body = "\n".join(routes[signature])
        found = [f for f in forbidden if f in body]
        if found:
            offenders.append(f"{signature} 命中 {found}")
    assert not offenders, "以下『纯本地』入口实际会碰远端，需改为远端并加守卫：\n  " + "\n  ".join(offenders)


def test_control_endpoints_reject_manual_control_state():
    """接管/交还必须把 NodeControlBlocked 映射成明确状态码，不能 500。"""
    routes = _routes()
    for signature in ("GET /accounts/{account_id}/control", "POST /accounts/{account_id}/control"):
        body = "\n".join(routes[signature])
        assert "NodeControlBlocked" in body, f"{signature} 未处理 NodeControlBlocked"
        assert "HTTPException" in body, f"{signature} 未映射为 HTTP 状态码"
