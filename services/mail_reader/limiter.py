"""SQLite 共享限流：不同进程共享 key 预算和保守的端点/IP预算。"""
import hashlib
import time
from sqlalchemy import Column, String, Float, Table, MetaData, delete, insert, select
from core.db import engine

_meta = MetaData()
_events = Table("reader_rate_events", _meta, Column("scope", String, index=True), Column("at", Float))


def acquire(base_url, key, endpoint, deadline, checkpoint, sleep):
    with engine.begin() as c:
        c.exec_driver_sql("CREATE TABLE IF NOT EXISTS reader_rate_events (scope TEXT NOT NULL, at REAL NOT NULL)")
        c.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_reader_rate_events_scope ON reader_rate_events (scope)")
    # 本部署所有出口共用一份端点预算，保守覆盖未知 NAT/IP 映射。
    scopes = [("key:" + hashlib.sha256((base_url + key).encode()).hexdigest(), 100),
              ("endpoint:" + base_url + endpoint, 30 if endpoint == "accounts" else 240 if endpoint == "folder" else 500)]
    if endpoint == "probe":
        scopes = [("probe:" + base_url, 5)]
    while True:
        checkpoint()
        if time.monotonic() >= deadline:
            return False
        now = time.time()
        with engine.connect() as c:
            c.exec_driver_sql("BEGIN IMMEDIATE")
            c.execute(delete(_events).where(_events.c.at <= now - 60))
            wait = 0.0
            for scope, limit in scopes:
                events = c.execute(select(_events.c.at).where(_events.c.scope == scope).order_by(_events.c.at)).scalars().all()
                if len(events) >= limit:
                    wait = max(wait, events[0] + 60 - now)
            if wait <= 0:
                c.execute(insert(_events), [{"scope": scope, "at": now} for scope, _ in scopes])
            c.commit()
        if wait <= 0:
            return True
        remaining = deadline - time.monotonic()
        if wait >= remaining:
            return False
        sleep(min(wait, .25))
