"""Explicit startup policy for Muse jobs; status queries do not enable jobs."""
import os

STATE_DIAGNOSTICS_REVISION = "p64-20261208-r5"


def background_jobs_enabled() -> bool:
    """Muse 后台任务是否开启。

    **默认关闭**（2026-12-08 用户要求）：用户不主动点「刷新真实状态」时，
    服务不应自动去扫账号、也不应自动请求远端。此前默认为 "1"，导致服务一启动
    就每 120 秒自动扫描最新 40 条尝试记录并刷新，属于用户未授权的后台活动；
    该自动循环已整段移除（见 main.py 注释）。

    需要时显式设置 MUSE_BACKGROUND_JOBS=1 才开启（当前仅影响启动时的批次续跑）。
    """
    return os.environ.get("MUSE_BACKGROUND_JOBS", "0").strip().lower() in {
        "1", "true", "yes", "on"}
