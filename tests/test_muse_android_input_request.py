"""Muse Android 人工输入请求：一次性消费、上下文绑定、重启失效。"""
import json
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import update as sa_update
from sqlmodel import Session, select

from core import db
from platforms.muse import android_input_request as air
from platforms.muse.android_input_request import InputRequestError

NODE = "node-abc"
TOKEN = "page-token-1"


def _open(uid, **overrides):
    values = dict(task_id=f"task-{uid}", attempt_id=f"attempt-{uid}",
                  node_key=NODE, page_token=TOKEN, kind="otp")
    values.update(overrides)
    return air.open_request(**values)


def test_open_then_pending_projection_is_public_only():
    opened = _open("p1")
    pending = air.pending_for("task-p1")
    assert [item["request_id"] for item in pending] == [opened["request_id"]]
    blob = json.dumps(pending)
    assert TOKEN not in blob
    assert NODE not in blob
    assert "value" not in pending[0]


def test_second_open_for_same_slot_is_refused():
    _open("dup")
    with pytest.raises(InputRequestError):
        _open("dup")


def test_consume_is_single_use():
    opened = _open("once")
    first = air.consume(opened["request_id"], node_key=NODE, page_token=TOKEN)
    assert first["state"] == "consumed"
    assert first["kind"] == "otp"
    with pytest.raises(InputRequestError):
        air.consume(opened["request_id"], node_key=NODE, page_token=TOKEN)


def test_consume_refuses_stale_page_or_foreign_node():
    opened = _open("ctx")
    with pytest.raises(InputRequestError):
        air.consume(opened["request_id"], node_key=NODE, page_token="other-page")
    with pytest.raises(InputRequestError):
        air.consume(opened["request_id"], node_key="other-node", page_token=TOKEN)
    # Still usable with the original context: refusals must not consume it.
    assert air.consume(opened["request_id"], node_key=NODE,
                       page_token=TOKEN)["state"] == "consumed"


def test_expired_request_is_refused_and_marked():
    opened = _open("ttl", ttl_seconds=1)
    with Session(db.engine) as session:
        session.execute(sa_update(db.MuseInputRequest).where(
            db.MuseInputRequest.id == opened["request_id"]).values(
            expires_at=datetime.now(timezone.utc) - timedelta(seconds=1)))
        session.commit()
    with pytest.raises(InputRequestError):
        air.consume(opened["request_id"], node_key=NODE, page_token=TOKEN)
    with Session(db.engine) as session:
        row = session.get(db.MuseInputRequest, opened["request_id"])
        assert row.state == "expired"


def test_sealed_value_is_returned_once_and_then_erased():
    opened = _open("seal")
    air.attach_value(opened["request_id"], "123456")
    with Session(db.engine) as session:
        row = session.get(db.MuseInputRequest, opened["request_id"])
        assert row.value_cipher and "123456" not in row.value_cipher
    consumed = air.consume(opened["request_id"], node_key=NODE, page_token=TOKEN)
    assert consumed["value"] == "123456"
    with Session(db.engine) as session:
        assert session.get(db.MuseInputRequest, opened["request_id"]).value_cipher == ""


def test_attach_value_after_consume_is_refused():
    opened = _open("late")
    air.consume(opened["request_id"], node_key=NODE, page_token=TOKEN)
    with pytest.raises(InputRequestError):
        air.attach_value(opened["request_id"], "123456")


def test_restart_abandons_pending_and_clears_page_token():
    opened = _open("restart")
    assert air.abandon_after_restart(task_id="task-restart") == 1
    with Session(db.engine) as session:
        row = session.get(db.MuseInputRequest, opened["request_id"])
        assert row.state == "expired"
        assert row.page_token == ""
    with pytest.raises(InputRequestError):
        air.consume(opened["request_id"], node_key=NODE, page_token=TOKEN)
    assert air.pending_for("task-restart") == []


def test_kind_and_identifiers_are_validated():
    with pytest.raises(InputRequestError):
        _open("bad-kind", kind="password")
    with pytest.raises(InputRequestError):
        _open("no-node", node_key="")
    with pytest.raises(InputRequestError):
        _open("bad-ttl", ttl_seconds=0)


def test_expire_stale_only_touches_same_task():
    expired = _open("scope-a")
    kept = _open("scope-b")
    with Session(db.engine) as session:
        session.execute(sa_update(db.MuseInputRequest).where(
            db.MuseInputRequest.id == expired["request_id"]).values(
            expires_at=datetime.now(timezone.utc) - timedelta(seconds=5)))
        session.commit()
    assert air.expire_stale(task_id="task-scope-a") == 1
    assert [item["request_id"] for item in air.pending_for("task-scope-b")] == [
        kept["request_id"]]

