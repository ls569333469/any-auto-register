"""Explicit startup policy for Muse jobs; status queries do not enable jobs."""
import os

STATE_DIAGNOSTICS_REVISION = "p64-20261208-r5"


def background_jobs_enabled() -> bool:
    return os.environ.get("MUSE_BACKGROUND_JOBS", "1").strip().lower() in {
        "1", "true", "yes", "on"}
