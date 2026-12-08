"""64 v4 diagnostic checks. All responses and credentials are synthetic/offline."""
import json

import pytest
from sqlmodel import Session

from core import db
from platforms.muse import account_state as st, live_state
from platforms.muse.app_result import ACCESS_METADATA, DIMENSIONS, normalize_result

pytestmark = pytest.mark.usefixtures('muse_bound_runtime')


def activation(**updates):
    body = dict(has_hatch_access=True, has_cleared_acquisition=True,
        invite_code_entry_available=False, waitlist_available=False,
        ccv_status="not_required", is_in_geoblocked_region=False,
        is_nda_required=False, is_tos_accepted=True, hatch_wearables_linked=True,
        requires_name=False, is_vm_type_selection_required=False,
        has_provisioned_vm=True, has_completed_hatch_activation=True)
    body.update(updates)
    return body


@pytest.mark.parametrize("body", [{"__error__": "bad_json"}, [], None, "text", {}, 7])
def test_invalid_query_never_becomes_terms_or_success(body):
    assert st.classify(body) == "QUERY_FAILED"


@pytest.mark.parametrize("status,body,expected", [
    (401, {}, "CREDENTIAL_LOST"),
    (403, {"type": "checkpointRequired"}, "CHECKPOINT_REQUIRED"),
    (403, {"type": "other"}, "QUERY_FAILED"),
    (503, {}, "QUERY_FAILED"),
])
def test_errors_are_not_business_states(status, body, expected):
    assert st.classify(body, http_status=status) == expected


def test_vm_does_not_hide_independent_blockers():
    result = st.verdict(st.build_snapshot(activation(ccv_status="BLOCKED",
        is_tos_accepted=False, is_in_geoblocked_region=True)))
    assert result["state"] == "BLOCKED"
    assert {"BLOCKED", "GEO_BLOCKED", "DISCLOSURE_ToS"} <= set(result["blockers"])
    assert result["usable"] is False
    assert result["actions"] == []


def test_e8_waitlist_precedes_access_denial():
    body = activation(has_hatch_access=False, has_cleared_acquisition=False,
        waitlist_available=True, waitlist_status="waitlisted", has_provisioned_vm=False)
    decision = st.verdict(st.build_snapshot(body))
    assert decision["state"] == "ALREADY_WAITLISTED"
    assert "NO_ACCESS" in decision["blockers"]
    assert "ALREADY_WAITLISTED" in decision["blockers"]


@pytest.mark.parametrize("changes,state", [
    ({"retos": {}}, "RETOS"),
    ({"has_cleared_acquisition": False, "waitlist_available": True,
      "waitlist_status": "limited"}, "LIMITED_WAITLIST"),
    ({"has_cleared_acquisition": False, "waitlist_available": True,
      "waitlist_status": "waitlisted"}, "ALREADY_WAITLISTED"),
    ({"has_cleared_acquisition": False, "waitlist_available": True}, "REQUEST_WAITLIST"),
    ({"has_cleared_acquisition": False, "invite_code_entry_available": True}, "REQUEST_INVITE_CODE"),
    ({"hatch_wearables_linked": False}, "WEARABLES_LINKING"),
    ({"requires_name": True}, "NAME_REQUIRED"),
    ({"has_provisioned_vm": False, "is_vm_type_selection_required": True}, "CONFIDENTIAL_VM_SETUP"),
    ({"has_provisioned_vm": False}, "VM_PROVISIONING"),
    ({"is_tos_accepted": False}, "DISCLOSURE_ToS"),
    ({"ccv_status": "ccv_required"}, "AGE_VERIFICATION"),
    ({"is_nda_required": True}, "NDA"),
])
def test_all_existing_business_branches(changes, state):
    assert st.classify(activation(**changes)) == state


def test_success_requires_complete_evidence_and_does_not_prove_chat():
    snapshot = st.build_snapshot(activation())
    assert st.verdict(snapshot)["state"] == "FULLY_ACTIVATED"
    assert snapshot["access"]["chat"] == "unknown"
    assert st.classify({"has_provisioned_vm": True}) == "LOADING"
    assert st.from_access({"vm": "provisioned"}) == "LOADING"
    assert st.from_access({**snapshot["access"], "age_verification": "blocked"}) == "BLOCKED"


@pytest.mark.parametrize("age", [{"__error__": "timeout"}, [], None, {"state": "NEW"}, {"state": []}])
def test_age_failure_or_unrecognized_value_is_unknown(age):
    snapshot = st.build_snapshot(activation(), age=age, age_supplied=True)
    assert snapshot["access"]["age_verification"] == "unknown"
    assert st.verdict(snapshot)["usable"] is False


def test_conflicting_age_evidence_is_not_cleared():
    snapshot = st.build_snapshot(activation(), age={"state": "REQUIRED"}, age_supplied=True)
    assert snapshot["access"]["age_verification"] == "conflict"
    assert st.verdict(snapshot)["usable"] is False
    assert st.verdict(snapshot)["state"] == "AGE_VERIFICATION"


def test_failed_terms_query_does_not_guess_not_accepted():
    snapshot = st.build_snapshot(activation(), tos={"__error__": "timeout"}, tos_supplied=True)
    assert snapshot["access"]["terms"] == "unknown"
    assert st.verdict(snapshot)["state"] == "QUERY_FAILED"


def test_normalization_preserves_display_whitelist_only():
    access = {key: "test" for key in ACCESS_METADATA}
    access.update(vm="provisioned", unexpected_secret="never_copy")
    normalized = normalize_result({"access": access})["access"]
    assert set(ACCESS_METADATA) <= normalized.keys()
    assert "unexpected_secret" not in normalized
    assert normalize_result({"access": []})["access"]["vm"] == "unknown"


def test_diagnostic_labels_and_plans_are_consistent():
    assert st.STATE_META.keys() == live_state.STATE_LABELS.keys()
    assert set(st.REPAIR_PLAN) <= st.STATE_META.keys()
    assert all(set(actions) <= {"recheck", "refresh_token"} for actions in st.REPAIR_PLAN.values())
    assert all(st.plan(code) == [] for code in (
        "AGE_VERIFICATION", "CHECKPOINT_REQUIRED", "ALREADY_WAITLISTED", "BLOCKED"))


@pytest.mark.parametrize("upstream", ["null", "[]", '"text"', "not-json"])
def test_module_invalid_json_shape_is_query_failure(monkeypatch, upstream):
    class Response:
        def raise_for_status(self):
            pass
        def json(self):
            return {"result": "200|" + upstream}
    monkeypatch.setattr(live_state.requests, "post", lambda *a, **kw: Response())
    code, body = live_state.call_status({}, "/offline")
    assert code == 200
    assert st.classify(body, http_status=code) == "QUERY_FAILED"


def test_refresh_persists_strings_and_updates_only_linked_muse_account(monkeypatch):
    attempt_id = "diagnostic-test-attempt"
    with Session(db.engine) as session:
        attempt = db.MuseAttempt(id=attempt_id, task_id="offline-task", email="offline@example.invalid",
            device_id="offline-device", waterfall_id="offline-flow", public_json='{"registration":"created"}')
        linked = db.AccountModel(platform="muse", email=attempt.email, password="",
            extra_json=json.dumps({"muse_attempt_id": attempt_id}))
        unrelated = db.AccountModel(platform="chatgpt", email=attempt.email, password="")
        other = db.AccountModel(platform="muse", email=attempt.email, password="",
            extra_json='{"muse_attempt_id":"different"}')
        session.add_all([attempt, linked, unrelated, other])
        session.commit()
        ids = [linked.id, unrelated.id, other.id]
    monkeypatch.setattr(live_state.app_storage, "recoverable_credentials", lambda row: {"abra_access_token": "offline"})
    def status(headers, path, query='', **kwargs):
        if path.endswith('activation_statuses'):
            return 200, activation()
        if 'age_verification' in path:
            return -1, {'__error__': 'timeout'}
        return 200, {'has_accepted_tos': True}
    monkeypatch.setattr(live_state, 'call_status', status)
    result = live_state.refresh_account(attempt_id)
    assert result["state"] == "QUERY_FAILED"
    with Session(db.engine) as session:
        access = json.loads(session.get(db.MuseAttempt, attempt_id).public_json)["access"]
        assert access["vm"] == "provisioned"
        assert access["age_verification"] == "unknown"
        assert all(isinstance(access[k], str) and access[k] in st.DIMENSION_VALUES[k] for k in DIMENSIONS)
        assert session.get(db.AccountModel, ids[0]).get_extra()["muse_result"]["access"] == access
        assert session.get(db.AccountModel, ids[1]).extra_json == "{}"
        assert "muse_result" not in session.get(db.AccountModel, ids[2]).get_extra()


def test_missing_credentials_never_contacts_remote_and_is_persisted(monkeypatch):
    attempt_id = "diagnostic-no-token"
    with Session(db.engine) as session:
        session.add(db.MuseAttempt(id=attempt_id, task_id="offline", email="missing@example.invalid",
            device_id="offline", waterfall_id="offline"))
        session.commit()
    monkeypatch.setattr(live_state.app_storage, "recoverable_credentials", lambda row: {})
    def forbidden(*a, **kw):
        pytest.fail("missing credentials must not cause a network request")
    monkeypatch.setattr(live_state, "call_status", forbidden)
    assert live_state.refresh_account(attempt_id)["state"] == "CREDENTIAL_LOST"
    with Session(db.engine) as session:
        assert json.loads(session.get(db.MuseAttempt, attempt_id).public_json)["access"]["activation_state"] == "CREDENTIAL_LOST"


@pytest.mark.parametrize("http,outcome", [(500, "failed"), (-1, "unknown")])
def test_repair_stops_on_failed_or_unknown_action_and_uses_final_query(monkeypatch, http, outcome):
    from platforms.muse import repair
    attempt_id = "diagnostic-stop-" + str(http)
    with Session(db.engine) as session:
        session.add(db.MuseAttempt(id=attempt_id, task_id="offline", email=attempt_id + "@example.invalid",
            device_id="offline", waterfall_id="offline"))
        session.commit()
    calls = []
    monkeypatch.setattr(repair, "_headers", lambda row: ({}, {}))
    monkeypatch.setattr(repair, "_read_state", lambda *a, **kw: "DISCLOSURE_ToS")
    monkeypatch.setattr(st, "plan", lambda state: ["first", "second"])
    def first(*a):
        calls.append("first")
        return {"step": "first", "ok": False, "http": http}
    def second(*a):
        pytest.fail("a later action ran despite an earlier failure")
    monkeypatch.setattr(repair, "STEP_FUNCS", {"first": first, "second": second})
    monkeypatch.setattr(repair.live_state, "refresh_account", lambda *a: {"state": "FULLY_ACTIVATED"})
    monkeypatch.setattr(repair.time, "sleep", lambda *a: None)
    record = repair.repair_account(attempt_id, max_rounds=3, allow_manual=True,
                                   dry_run=False, allowed_actions=("first", "second"))
    assert calls == ["first"]
    assert record["outcome"] == outcome
    assert record["after"] == "FULLY_ACTIVATED"
    assert record["ok"] is True


def test_terminal_restriction_does_not_run_mutations(monkeypatch):
    from platforms.muse import repair
    attempt_id = "diagnostic-checkpoint"
    with Session(db.engine) as session:
        session.add(db.MuseAttempt(id=attempt_id, task_id="offline", email="checkpoint@example.invalid",
            device_id="offline", waterfall_id="offline"))
        session.commit()
    monkeypatch.setattr(repair, "_headers", lambda row: ({"offline": "true"}, {}))
    monkeypatch.setattr(repair.live_state, "call_status", lambda *a, **kw: (403, {"type": "checkpointRequired"}))
    monkeypatch.setattr(repair.live_state, "refresh_account", lambda *a: {"state": "CHECKPOINT_REQUIRED"})
    def forbidden(*a):
        pytest.fail("restriction must be retained for manual handling")
    monkeypatch.setattr(repair, "STEP_FUNCS", {key: forbidden for key in repair.STEP_FUNCS})
    record = repair.repair_account(attempt_id)
    assert record["after"] == "CHECKPOINT_REQUIRED"
    assert record["ok"] is False
    assert record["steps"] == []


def test_changed_precondition_stops_before_action(monkeypatch):
    from platforms.muse import repair
    attempt_id = "diagnostic-fresh-precondition"
    with Session(db.engine) as session:
        session.add(db.MuseAttempt(id=attempt_id, task_id="offline", email="fresh@example.invalid",
            device_id="offline", waterfall_id="offline"))
        session.commit()
    states = iter(["DISCLOSURE_ToS", "CHECKPOINT_REQUIRED"])
    monkeypatch.setattr(repair, "_headers", lambda row: ({}, {}))
    monkeypatch.setattr(repair, "_read_state", lambda *a: next(states))
    monkeypatch.setattr(st, "plan", lambda state: ["first"] if state == "DISCLOSURE_ToS" else [])
    def forbidden(*a):
        pytest.fail("stale plan executed after checkpoint appeared")
    monkeypatch.setattr(repair, "STEP_FUNCS", {"first": forbidden})
    monkeypatch.setattr(repair.live_state, "refresh_account", lambda *a: {"state": "CHECKPOINT_REQUIRED"})
    record = repair.repair_account(attempt_id, allow_manual=True, dry_run=False, allowed_actions=("first",))
    assert record["precondition_changed"] is True
    assert record["after"] == "CHECKPOINT_REQUIRED"
    assert record["steps"] == []


def test_refresh_api_five_accounts_persists_strings_in_isolated_database(monkeypatch, tmp_path):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from sqlmodel import SQLModel, create_engine
    from api.muse import router
    engine = create_engine("sqlite:///" + (tmp_path / "api-smoke.db").as_posix())
    SQLModel.metadata.create_all(engine)
    monkeypatch.setattr(db, "engine", engine)
    monkeypatch.setattr(live_state.app_storage, "recoverable_credentials", lambda row: {"abra_access_token": "offline"})
    monkeypatch.setattr(live_state, 'call_status', lambda h, path, *a, **kw: (200,
        activation() if path.endswith('activation_statuses') else
        {'state': 'NOT_REQUIRED'} if 'age_verification' in path else {'has_accepted_tos': True}))
    try:
        with Session(engine) as session:
            accounts = []
            for n in range(5):
                session.add(db.MuseAttempt(id=f"api-{n}", task_id="offline", email=f"api-{n}@example.invalid",
                    device_id="offline", waterfall_id="offline"))
                account = db.AccountModel(platform="muse", email=f"api-{n}@example.invalid", password="",
                    extra_json=json.dumps({"muse_attempt_id": f"api-{n}"}))
                session.add(account)
                accounts.append(account)
            session.commit()
            ids = [account.id for account in accounts]
        app = FastAPI()
        app.include_router(router, prefix="/api")
        with TestClient(app) as client:
            response = client.post("/api/muse/accounts/refresh", json={"account_ids": ids})
        assert response.status_code == 200
        assert response.json()["counts"] == {"FULLY_ACTIVATED": 5}
        with Session(engine) as session:
            for n in range(5):
                access = json.loads(session.get(db.MuseAttempt, f"api-{n}").public_json)["access"]
                assert access["vm"] == "provisioned"
                assert all(isinstance(access[key], str) for key in DIMENSIONS)
    finally:
        engine.dispose()


@pytest.mark.parametrize("broken", [False, True])
def test_batch_counts_final_state_and_isolates_one_failure(monkeypatch, broken):
    from types import SimpleNamespace
    from platforms.muse import repair
    class Session:
        def __init__(self, *a):
            pass
        def __enter__(self):
            return self
        def __exit__(self, *a):
            pass
        def exec(self, *a):
            return SimpleNamespace(all=lambda: [SimpleNamespace(id="first", created_at=2),
                                               SimpleNamespace(id="second", created_at=1)])
    monkeypatch.setattr(live_state, "Session", Session)
    def refresh(attempt_id):
        if broken and attempt_id == "first":
            raise ValueError("private diagnostic text")
        return {"state": "LOADING"}
    monkeypatch.setattr(live_state, "refresh_account", refresh)
    monkeypatch.setattr(repair, "repair_account", lambda *a: {
        "after": "CHECKPOINT_REQUIRED", "need_manual": True})
    result = live_state.refresh_all(limit=2, repair=True)
    assert result["counts"] == ({"QUERY_FAILED": 1, "CHECKPOINT_REQUIRED": 1} if broken
                                else {"CHECKPOINT_REQUIRED": 2})
    assert result["need_manual"] == (1 if broken else 2)
    assert "private diagnostic text" not in json.dumps(result)
