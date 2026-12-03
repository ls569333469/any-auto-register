"""Android 模式账号账本：账号级结果记录、可用统计与不可用名单。"""
import json

import pytest

from platforms.muse import android_ledger as ledger
from platforms.muse.android_ledger import LedgerError


def test_record_marks_created_account_usable(tmp_path):
    path = tmp_path / "ledger.json"
    entry = ledger.record(path, email="a@example.test", profile_name="A",
                          outcome="created", mailbox_source="yyds", run_ref="run-1")
    assert entry["usable"] is True
    assert entry["email_masked"].startswith("a***")
    assert "a@example.test" not in json.dumps(entry, ensure_ascii=False)


def test_age_gated_account_is_not_counted_usable(tmp_path):
    path = tmp_path / "ledger.json"
    ledger.record(path, email="ok@example.test", outcome="created")
    ledger.record(path, email="gate@example.test", outcome="age_gated")
    summary = ledger.summary(path)
    assert summary == {"total": 2, "usable": 1, "age_gated": 1, "unknown": 0}
    assert ledger.usable(path) == ["ok@example.test"]
    assert ledger.unavailable(path) == ["gate@example.test"]


def test_same_email_overwrites_with_latest_outcome(tmp_path):
    path = tmp_path / "ledger.json"
    ledger.record(path, email="x@example.test", outcome="unknown")
    ledger.record(path, email="x@example.test", outcome="created")
    assert ledger.summary(path)["usable"] == 1
    assert json.loads(path.read_text(encoding="utf-8"))["x@example.test"]["outcome"] == "created"


def test_invalid_outcome_and_missing_email_are_refused(tmp_path):
    path = tmp_path / "ledger.json"
    with pytest.raises(LedgerError):
        ledger.record(path, email="y@example.test", outcome="blocked")
    with pytest.raises(LedgerError):
        ledger.record(path, email="", outcome="created")


def test_summary_of_missing_ledger_is_all_zero(tmp_path):
    assert ledger.summary(tmp_path / "absent.json") == {
        "total": 0, "usable": 0, "age_gated": 0, "unknown": 0}


def test_analysis_never_leaks_full_addresses(tmp_path):
    path = tmp_path / "ledger.json"
    ledger.record(path, email="private@example.test", outcome="created")
    blob = json.dumps(ledger.record(path, email="private@example.test",
                                    outcome="created"), ensure_ascii=False)
    assert "private@example.test" not in blob
