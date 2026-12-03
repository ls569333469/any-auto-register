"""Completion consent at the UI/API/engine boundary; no external service calls."""
import json
import time

import pytest
from sqlmodel import Session, select

from core import db
from core.secret_box import secret_box
from platforms.muse import app_interaction
from platforms.muse.app_protocol import MuseAppError
from platforms.muse.app_storage import AppJournal
from platforms.muse.app_terms import completion_itemized_terms, validate_confirmation
from test_muse_app_protocol import setup_client, ready, PROFILE
from test_muse_app_deployment import isolated, execute, Response  # noqa: F401


def disclosure():
    return {"registration_state": "proceed_to_completion", "completion_handle": "private-handle",
            "disclosure_presentation": "itemized_consent_screen", "requires_consent": True,
            "tos": {"content_version": "v1", "clause": [{"text": "Full terms"}]},
            "tos_consent_screen": dict(title="Terms", subtitle="Read before proceeding", footer="Footer",
                agree_to_all_label="All", confirm_label="Accept", decline_label="Decline"),
            "tos_consent_items": [dict(title="Required", mandatory=True, subtitle_runs=[{"text": "Required text"}]),
                                  dict(title="Optional", mandatory=False, subtitle_runs=[])]}


def answer(terms, **updates):
    return {"action": "accept", "version": "v1", "digest": terms["confirmation_digest"],
            "accepted_items": [True, False], **updates}


def test_itemized_completion_checks_without_inventing_network_fields():
    client, wire = setup_client(confirm=disclosure())
    ready(client)
    terms = client.terms_for_confirmation()
    with pytest.raises(MuseAppError):
        client.complete(**PROFILE)  # A bare version must not confirm mandatory selections.
    client.complete(**{**PROFILE, "accepted_terms_version": json.dumps(answer(terms))})
    payload = wire.calls[-1][1]["json"]
    assert payload["tos_content_version"] == "v1"
    assert not {"accepted_items", "digest", "confirmation_id", "selected_consents"}.intersection(payload)
    assert len(wire.calls) == 4


@pytest.mark.parametrize("updates", [
    {"version": "old"}, {"digest": "old"}, {"accepted_items": [False, True]},
    {"accepted_items": [True]}, {"accepted_items": [1, False]}, {"accepted_items": "true"},
    {"action": []}, {"action": "other"},
])
def test_malformed_or_missing_mandatory_confirmation_rejected(updates):
    terms = completion_itemized_terms(disclosure())
    with pytest.raises(ValueError):
        validate_confirmation(terms, answer(terms, **updates))


@pytest.mark.parametrize("field,value", [
    ("os_age_collection", {}), ("attestation_request", {}), ("ntp_upsell", {}),
    ("account_selection_required", True), ("requires_consent", {}),
])
def test_itemized_does_not_bypass_other_challenges(field, value):
    client, wire = setup_client(confirm={**disclosure(), field: value})
    with pytest.raises(MuseAppError, match="unsupported_challenge"):
        ready(client)
    assert len(wire.calls) == 3


@pytest.mark.parametrize("change", ["missing_screen", "linking", "unresolved_link", "bad_items"])
def test_incomplete_or_linking_disclosure_still_stops(change):
    data = disclosure()
    if change == "missing_screen": data.pop("tos_consent_screen")
    if change == "linking": data["registration_state"] = "linking"
    if change == "unresolved_link": data["tos_consent_items"][0]["subtitle_runs"][0]["token"] = "tos_link"
    if change == "bad_items": data["tos_consent_items"][0]["mandatory"] = "true"
    client, wire = setup_client(confirm=data)
    with pytest.raises(MuseAppError): ready(client)
    assert len(wire.calls) == 3


def test_nonce_binding_duplicate_input_and_public_slot_copy(monkeypatch):
    terms = completion_itemized_terms(disclosure())
    key = ("test-terms-task", "test-terms-attempt")
    slot = {"public": {"kind": "terms", "version": "v1", "terms": terms, "confirmation_id": "current"},
            "deadline": time.monotonic() + 20, "value": None}
    monkeypatch.setitem(app_interaction._pending, key, slot)
    view = app_interaction.pending(key[0]); view[0]["terms"]["content_version"] = "tampered"
    assert slot["public"]["terms"]["content_version"] == "v1"
    for nonce in (None, "old"):
        with pytest.raises(ValueError):
            app_interaction.submit(*key, "terms", json.dumps(answer(terms, confirmation_id=nonce)))
    good = json.dumps(answer(terms, confirmation_id="current"))
    app_interaction.submit(*key, "terms", good)
    with pytest.raises(ValueError): app_interaction.submit(*key, "terms", good)
    assert app_interaction.pending(key[0]) == []


@pytest.mark.parametrize("action", ["accept", "decline", "capture_failed"])
def test_engine_seals_receipt_before_completion_and_stops_on_decline_or_storage_failure(isolated, monkeypatch, action):
    platform, wire = execute(monkeypatch)
    # 本条专测人工确认路径：关掉自动确认，才轮到 app_interaction.wait。
    platform.config.extra["muse_auto_terms"] = False
    wire.replies[2] = Response(disclosure())
    def confirm(task, attempt, public, checkpoint, timeout):
        if public["kind"] == "otp": return "123456"
        return json.dumps(answer(public["terms"], action="decline" if action == "decline" else "accept",
                                 confirmation_id=public["confirmation_id"]))
    monkeypatch.setattr(app_interaction, "wait", confirm)
    original = AppJournal.capture
    def capture(self, record):
        if action == "capture_failed" and record["stage"] == "terms_confirmation":
            raise OSError("fixture write failure")
        return original(self, record)
    monkeypatch.setattr(AppJournal, "capture", capture)
    if action != "accept":
        expected = "terms_declined" if action == "decline" else "terms_evidence_unavailable"
        with pytest.raises(MuseAppError, match=expected): platform.register(email="new@example.test")
        assert len(wire.posts) == 3
        assert platform._muse_result["result_code"] == ("terms_declined" if action == "decline" else "terms_evidence_unavailable")
        if action == "capture_failed": assert platform._muse_result["evidence_storage"] == "incomplete"
    else:
        account = platform.register(email="new@example.test")
        assert account.extra["muse_result"]["terms_confirmation"]["accepted_count"] == 1
        assert len(wire.posts) == 4
        from services.account_export import _render_muse_results
        exported = _render_muse_results([account])
        assert json.loads(exported)[0]["muse_result"]["terms_confirmation"]["accepted_count"] == 1
        assert "Required text" not in exported and "confirmation_digest" not in exported
    with Session(isolated) as session:
        row = session.exec(select(db.MuseAttempt)).one()
        assert row.completion_submitted is (action == "accept")
        records = secret_box.decrypt_json(row.evidence_cipher)
        receipts = [r for r in records if r["stage"] == "terms_confirmation"]
        assert bool(receipts) is (action != "capture_failed")
        if receipts:
            assert receipts[0]["confirmation"]["accepted_items"] == [True, False]
            assert "Required text" not in row.public_json
            assert "confirmation_digest" not in row.public_json
            assert "Required text" not in row.evidence_cipher


def test_terms_slot_expiry_and_stop_remove_pending_input():
    from core.task_runtime import NonRetryableRegisterError
    public = {"kind": "terms", "version": "v1", "terms": {"content_version": "v1"}}
    for checkpoint, timeout in [(lambda: None, 0),
            (lambda: (_ for _ in ()).throw(NonRetryableRegisterError("fixture stopped")), 10)]:
        with pytest.raises(NonRetryableRegisterError):
            app_interaction.wait("terms-stop", "terms-attempt", public, checkpoint, timeout)
        assert app_interaction.pending("terms-stop") == []
        with pytest.raises(ValueError): app_interaction.submit("terms-stop", "terms-attempt", "terms", "v1")


def test_http_input_checks_current_flow_nonce_and_mandatory_items(isolated, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from api import tasks
    from api.muse import router
    # Isolated API exercise without the production worker's orphan reconciliation.
    monkeypatch.setattr(tasks, "engine", object())
    journal = AppJournal(task_id="consent-api", email="fixture@example.test")
    with Session(isolated) as session:
        session.add(db.TaskRunModel(id="consent-api", platform="muse", status="running")); session.commit()
    terms = completion_itemized_terms(disclosure())
    slot = {"public": {"kind": "terms", "version": "v1", "terms": terms, "confirmation_id": "current"},
            "deadline": time.monotonic() + 30, "value": None}
    monkeypatch.setitem(app_interaction._pending, ("consent-api", journal.id), slot)
    app = FastAPI(); app.include_router(router); client = TestClient(app)
    for update in ({"confirmation_id": "old"}, {"accepted_items": [False, False]}):
        value = answer(terms, **{"confirmation_id": "current", **update})
        response = client.post("/muse/tasks/consent-api/input", json={"attempt_id": journal.id, "kind": "terms",
            "value": json.dumps(value)})
        assert response.status_code == 409 and slot["value"] is None
    good = {"attempt_id": journal.id, "kind": "terms", "value": json.dumps(answer(terms, confirmation_id="current"))}
    assert client.post("/muse/tasks/consent-api/input", json=good).status_code == 200
    assert client.post("/muse/tasks/consent-api/input", json=good).status_code == 409
