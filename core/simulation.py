"""模拟注册的首版契约类型。

这些字段是实施时补上的默认值，公共层按此绑定任务 ID 与停止控制，
插件只通过上下文汇报日志/进度，不直接写库。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Optional


SIMULATION_MODE = "simulation"
SIMULATE_REGISTRATION_CAPABILITY = "simulate_registration"
REGISTER_CAPABILITY = "register"
SIMULATION_ENV_VAR = "AUTO_SIMULATION_ENABLED"
SIMULATION_SCENARIOS = ("success", "registration_blocked", "mail_timeout")


def is_simulation_enabled(environ: dict[str, str] | None = None) -> bool:
    """仅当明确打开环境变量时，模拟能力才生效。默认关闭。"""
    source = environ if environ is not None else __import__("os").environ
    raw = str(source.get(SIMULATION_ENV_VAR, "") or "").strip().lower()
    return raw in {"1", "true", "yes", "on"}


@dataclass(slots=True)
class SimulationContext:
    """公共层绑定到具体任务后交给模拟插件的上下文。

    - task_id: 当前任务 ID
    - platform_id: 目录中的平台 ID
    - scenario: 已校验的场景名
    - log(message): 追加一条任务日志并持久化快照
    - set_progress(current, total): 将进度写成 "{current}/{total}"
    - checkpoint(): 协作式停止检查，绑定 RegisterTaskControl.checkpoint
    - task_exit: 本次运行开始时快照的任务出口（manual / shifter）
    - proxy: 出口为 Shifter 时的内存中连接，不得写入日志
    """

    task_id: str
    platform_id: str
    scenario: str
    log: Callable[[str], None]
    set_progress: Callable[[int, int], None]
    checkpoint: Callable[[], None]
    task_exit: str = "manual"
    proxy: Optional[str] = None


__all__ = [
    "REGISTER_CAPABILITY",
    "SIMULATE_REGISTRATION_CAPABILITY",
    "SIMULATION_ENV_VAR",
    "SIMULATION_MODE",
    "SIMULATION_SCENARIOS",
    "SimulationContext",
    "is_simulation_enabled",
]
