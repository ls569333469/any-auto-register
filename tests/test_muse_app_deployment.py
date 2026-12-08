"""产品链路故障注入；仅假 HTTP 与临时 SQLite，不发码。"""
import json
from uuid import uuid4

import pytest
import requests
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine, select

from core import db
from core.base_platform import RegisterConfig
from core.secret_box import secret_box
from core.task_runtime import NonRetryableRegisterError, OfficialResultUnknownError
from platforms.muse import app_interaction
from platforms.muse import app_registration_engine as implementation
from platforms.muse.app_protocol import MuseAppClient, MuseAppError
from platforms.muse.app_storage import AppJournal, public_attempts
from platforms.muse.plugin import MusePlatform
from api.muse import router


PROFILE = {"muse_first_name": "Test", "muse_last_name": "User", "muse_birthdate": "1990-01-01",
           "muse_accept_terms": True, "muse_otp_mode": "manual",
           # 本文件的用例只验证「建号/封存/展示」，不验证激活链。
           # 激活默认已开启（只有开 VM 才算成功），这里显式关掉以保持关注点单一。
           "muse_activate": 0}
CREDS = {"abra_access_token": "secret-abra", "abra_user_id": "uid", "frl_access_token": "secret-frl",
         "frl_account_id": "fid", "account_id": "server-id", "expires_in": 3600}


class Response:
    def __init__(self, data, status=200):
        self.status_code = status
        self.content = json.dumps(data).encode()
        self.data = data
    def json(self):
        return self.data
    def __enter__(self):
        return self
    def __exit__(self, *args):
        pass


class Wire:
    def __init__(self, final, status_failure=False):
        self.replies = [Response({"access_token": "secret-temp"}, 201),
            Response({"flow": "register", "has_muse_account": False, "registration_state": "otp_sent", "auth_state": "state"}, 201),
            Response({"registration_state": "proceed_to_completion", "completion_handle": "handle", "tos": {"content_version": "v1"}}), final]
        self.posts = []
        self.gets = []
        self.status_failure = status_failure
    def post(self, url, **kwargs):
        self.posts.append((url, kwargs))
        result = self.replies.pop(0)
        if isinstance(result, Exception):
            raise result
        return result
    def get(self, url, **kwargs):
        self.gets.append((url, kwargs))
        if self.status_failure:
            raise requests.Timeout()
        if url.endswith("activation_statuses"):
            return Response({"waitlist_status": "waitlisted", "ccv_status": "not_required"})
        if url.endswith("tos_status"):
            return Response({"has_accepted_tos": False})
        if url.endswith("viewer/profile"):
            return Response({"id": "uid", "first_name": "Test"})
        return Response({"state": "NOT_REQUIRED"})
    def close(self):
        pass


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'app.db'}", connect_args={"check_same_thread": False})
    monkeypatch.setattr(db, "engine", engine)
    SQLModel.metadata.create_all(engine)
    monkeypatch.setattr(implementation, "protocol_enabled", lambda: True)
    monkeypatch.setattr(app_interaction, "wait", lambda task, attempt, public, checkpoint, timeout: "123456" if public["kind"] == "otp" else "v1")
    yield engine
    engine.dispose()


def execute(monkeypatch, final=None, status_failure=False):
    wire = Wire(final if final is not None else Response(CREDS, 201), status_failure)
    monkeypatch.setattr(implementation, "MuseAppClient", lambda **kwargs: MuseAppClient(session=wire, **kwargs))
    # tigon身份与模块读取全部使用桩；固定App身份独立于journal本地值。
    # 预检发生在 journal 创建之前，因此桩不能引用 self.journal。
    monkeypatch.setattr(implementation.MuseAppRegistrationEngine, "_tigon_identity",
                        lambda self: ("TEST-DEVICE-ID", None), raising=False)
    from platforms.muse.runtime_binding import RuntimeBinding
    from contextlib import nullcontext
    monkeypatch.setattr(implementation.MuseAppRegistrationEngine, '_binding_context',
        lambda self: nullcontext(RuntimeBinding(node_key='mumu:fixture', endpoint='http://127.0.0.1:18081',
            adb_serial='127.0.0.1:16416', installation_id='TEST-DEVICE-ID', android_user_id=0,
            app_version='18.0.0.8.161', identity_observed_at='2026-12-08T00:00:00Z')))
    monkeypatch.setattr(implementation.MuseAppRegistrationEngine, '_tigon_headers',
                        lambda self, *_: {})
    _extra = PROFILE.copy()
    # 单测不连真实设备：跳过设备出口探测，改用下面注入的 _registration_exit
    _extra["muse_skip_device_exit_probe"] = True
    platform = MusePlatform(config=RegisterConfig(executor_type="protocol", proxy="http://proxy.test:8080", extra=_extra))
    platform._task_id = "task-" + str(uuid4())
    platform._registration_exit = {"ip": "192.0.2.100", "country": "JP", "source": "shifter_attempt_probe"}
    return platform, wire


def test_binding_failure_precedes_exit_probe_mailbox_and_posts(isolated, monkeypatch):
    from platforms.muse.runtime_binding import BindingError
    platform, wire = execute(monkeypatch)
    platform.config.extra['muse_skip_device_exit_probe'] = False
    def reject(self):
        raise BindingError('configuration_conflict', '实例不唯一')
    monkeypatch.setattr(implementation.MuseAppRegistrationEngine, '_binding_context', reject)
    monkeypatch.setattr(implementation, 'probe_device_exit', lambda: pytest.fail('probed before binding'))
    monkeypatch.setattr(implementation, 'resolve_mailbox_account', lambda *args: pytest.fail('mailbox claimed'))
    with pytest.raises(NonRetryableRegisterError, match='绑定未通过'):
        platform.register(email='binding-failure@example.test')
    assert not wire.posts
    with Session(isolated) as session:
        assert not session.exec(select(db.MuseAttempt)).all()


def test_registration_binding_is_persisted_privately(isolated, monkeypatch):
    from platforms.muse.app_storage import private_result
    platform, wire = execute(monkeypatch)
    platform.register(email='binding-persistence@example.test')
    result = public_attempts(platform._task_id)[0]
    assert result['runtime_binding']['node_key'] == 'mumu:fixture'
    assert result['installation_id'] == result['device_id'] == 'TEST-DEVICE-ID'
    assert result['journal_installation_id'] != result['installation_id']
    assert 'runtime_binding_private' not in result
    with Session(isolated) as session:
        row = session.exec(select(db.MuseAttempt)).one()
        assert private_result(row)['runtime_binding_private']['adb_serial'] == '127.0.0.1:16416'


@pytest.mark.parametrize('rejected', [False, True])
def test_node_lock_covers_registration_wait_and_queries(isolated, monkeypatch, muse_bound_runtime, rejected):
    from platforms.muse import runtime_binding as runtime
    from platforms.muse.node_guard import held_node, node_guard, NodeBusy
    from concurrent.futures import ThreadPoolExecutor
    platform, wire = execute(monkeypatch, final=Response({'type': 'registrationBlocked'}, 403) if rejected else None)
    monkeypatch.setattr(implementation.MuseAppRegistrationEngine, '_binding_context',
                        lambda self: runtime.locked_binding(muse_bound_runtime.endpoint))
    monkeypatch.setattr(implementation.MuseAppRegistrationEngine, '_tigon_identity',
                        lambda self: (runtime.current_binding().installation_id, None))
    def competing():
        try:
            with node_guard(muse_bound_runtime.node_key):
                return 'acquired'
        except NodeBusy:
            return 'busy'
    def wait(*args, **kwargs):
        assert held_node() == muse_bound_runtime.node_key
        with ThreadPoolExecutor(max_workers=1) as pool:
            assert pool.submit(competing).result(timeout=5) == 'busy'
        return '123456'
    monkeypatch.setattr(app_interaction, 'wait', wait)
    original_post, original_get = wire.post, wire.get
    def post(*args, **kwargs):
        assert held_node() == muse_bound_runtime.node_key
        return original_post(*args, **kwargs)
    def get(*args, **kwargs):
        assert held_node() == muse_bound_runtime.node_key
        return original_get(*args, **kwargs)
    wire.post, wire.get = post, get
    if rejected:
        with pytest.raises(MuseAppError):
            platform.register(email='locked-rejected@example.test')
    else:
        platform.register(email='locked-created@example.test')
    assert held_node() is None and runtime.current_binding() is None
    assert competing() == 'acquired'


@pytest.mark.parametrize('birthdate', ['19900101', '1990-W01-1', '1990-02-30', '2026-12-02T00:00:00', None])
def test_profile_requires_canonical_date_without_default(birthdate):
    from platforms.muse.registration_engine import validate_profile
    with pytest.raises(NonRetryableRegisterError):
        validate_profile({**PROFILE, 'muse_birthdate': birthdate})


def test_profile_valid_leap_day_keeps_actual_year():
    from platforms.muse.registration_engine import validate_profile
    assert validate_profile({**PROFILE, 'muse_birthdate': '2000-02-29'})[2].isoformat() == '2000-02-29'


def test_underage_error_and_profile_match_saved_without_exposing_birthday(isolated, monkeypatch):
    platform, wire = execute(monkeypatch, final=Response({'type': 'underageRegistration'}, 403))
    # 本条要用任务里固定的生日验证「未成年人拒绝」，必须先关掉自动资料轮换。
    platform.config.extra["muse_auto_profile"] = False
    original = wire.post
    def with_actual_request(url, **kwargs):
        response = original(url, **kwargs)
        response.request = requests.Request('POST', url, json=kwargs['json'], headers=kwargs['headers']).prepare()
        response.headers = {}
        return response
    wire.post = with_actual_request
    engine = implementation.MuseAppRegistrationEngine(platform)
    platform.config.extra['muse_birthdate'] = '2020-12-09'
    with pytest.raises(MuseAppError) as error:
        engine.run(email='underage@example.test')
    result = platform._muse_result
    assert error.value.result_code == 'underageRegistration'
    assert result['registration'] == 'rejected'
    assert result['credentials'] == 'not_received'
    assert '年龄' in result['error']['message']
    assert wire.posts[-1][1]['json']['date_of_birth'] == '1990-01-01'
    assert result['profile_validation']['submitted_matches_snapshot'] is True
    assert result['access']['age_verification'] == 'unknown'
    assert '1990-01-01' not in json.dumps(result)
    with Session(isolated) as session:
        saved = json.loads(session.exec(select(db.MuseAttempt)).one().public_json)
        assert saved['profile_validation'] == result['profile_validation']


def test_new_diagnostics_exported_without_challenge_tokens(isolated, monkeypatch):
    from services.account_export import _render_muse_results
    from types import SimpleNamespace
    platform, wire = execute(monkeypatch)
    wire.replies[2] = Response({'registration_state': 'proceed_to_completion',
        'completion_handle': 'private-handle', 'os_age_collection': {}})
    with pytest.raises(MuseAppError): platform.register(email='system-age@example.test')
    result = platform._muse_result
    output = json.loads(_render_muse_results([SimpleNamespace(platform='muse', email='system-age@example.test',
        extra_json=json.dumps({'muse_result': result}))]))[0]['muse_result']
    assert output['interaction_requirements'][0]['phase'] == 'before_completion'
    # 模块转发标记不能证明官方证明能力或免年龄核验。
    assert output['client_context']['runtime'] == 'python_in_app_forwarder'
    assert output['client_context']['native_tigon'] is True
    assert output['client_context']['transport'] == 'tigon'
    assert output['client_context']['attestation_mode'] == 'local'
    assert output['client_context']['attestation_available'] is False
    assert output['client_context']['attestation_provenance'] == 'local_template'
    assert output['client_context']['supported_interactions'] == ['otp', 'terms']
    assert 'private-handle' not in json.dumps(output)


def test_invalid_transport_fails_before_claiming_mailbox(isolated, monkeypatch):
    platform, wire = execute(monkeypatch)
    platform.config.extra['muse_transport'] = 'native_tigon'
    with pytest.raises(ValueError, match='传输'): platform.register(email='unused@example.test')
    assert wire.posts == []
    with Session(isolated) as session:
        assert session.exec(select(db.MuseAttempt)).all() == []


@pytest.mark.parametrize("ip,country,expected", [
    ("192.0.2.100", "JP", "same_at_observed_times"),
    ("192.0.2.101", "JP", "changed"), ("192.0.2.100", "DE", "changed")])
def test_final_exit_observation_persisted_and_exported(isolated, monkeypatch, ip, country, expected):
    from services.account_export import _render_muse_results
    from types import SimpleNamespace
    platform, wire = execute(monkeypatch)
    seen = []
    def observe():
        seen.append(True)
        return {"ok": True, "ip": ip, "country": country, "checked_at": "2026-12-02T13:00:00Z",
                "connection_redacted": "must-not-be-copied"}
    platform._registration_exit_observer = observe
    account = platform.register(email="exit@example.test")
    result = account.extra["muse_result"]
    assert seen == [True] and len(wire.posts) == 4
    assert result["exit_consistency"] == expected
    assert result["exit_observations"][-1]["ip"] == ip
    output = _render_muse_results([SimpleNamespace(platform="muse", email=account.email, extra_json=json.dumps(account.extra))])
    assert json.loads(output)[0]["muse_result"]["exit_consistency"] == expected
    assert "must-not-be-copied" not in output
    with Session(isolated) as session:
        saved = json.loads(session.exec(select(db.MuseAttempt)).one().public_json)
        assert saved["exit_consistency"] == expected


@pytest.mark.parametrize("mode", ["failure", "invalid", "ttl", "stopped"])
def test_final_exit_observation_cannot_erase_creation(isolated, monkeypatch, mode):
    platform, wire = execute(monkeypatch)
    seen = []
    def observe():
        seen.append(True)
        if mode == "failure":
            raise RuntimeError("private-proxy-password")
        return {"ok": True, "ip": "invalid", "country": "JP"}
    platform._registration_exit_observer = observe
    if mode == "ttl":
        platform._proxy_deadline = 110
        platform._ttl_clock = lambda: 100
    if mode == "stopped":
        original = implementation.MuseAppRegistrationEngine.observe_final_exit
        monkeypatch.setattr(implementation.MuseAppRegistrationEngine, "observe_final_exit",
            lambda self: original(self, interrupted=True))
    account = platform.register(email="exit-failure@example.test")
    result = account.extra["muse_result"]
    assert result["registration"] == "created" and result["credentials"] == "stored"
    assert result["exit_consistency"] == "unknown"
    assert result["exit_observations"][-1]["outcome"] in {"failed", "not_executed"}
    assert len(seen) == (0 if mode in {"ttl", "stopped"} else 1)
    assert "private-proxy-password" not in json.dumps(result)


def test_final_exit_failure_preserves_registration_blocked(isolated, monkeypatch):
    platform, wire = execute(monkeypatch, final=Response({"type": "registrationBlocked"}, 403))
    platform._registration_exit_observer = lambda: {"ok": False}
    with pytest.raises(MuseAppError):
        platform.register(email="blocked-exit@example.test")
    assert platform._muse_result["registration"] == "rejected"
    assert platform._muse_result["http_status"] == 403
    assert platform._muse_result["exit_observations"][-1]["outcome"] == "failed"
    assert len(wire.posts) == 4


def test_apk_empty_age_marker_visible_in_task_result(isolated, monkeypatch):
    platform, wire = execute(monkeypatch)
    wire.replies[2] = Response({"registration_state": "proceed_to_completion",
        "completion_handle": "private-handle", "os_age_collection": {}})
    with pytest.raises(MuseAppError, match="unsupported_challenge"):
        platform.register(email="age-marker@example.test")
    assert len(wire.posts) == 3
    result = public_attempts(platform._task_id)[0]
    assert result["required_interactions"] == ["os_age_collection"]
    assert result["credentials"] == "not_received"
    assert "private-handle" not in json.dumps(result)


def test_created_sealed_and_displayed(isolated, monkeypatch):
    platform, wire = execute(monkeypatch)
    account = platform.register(email="new@example.test")
    assert len(wire.posts) == 4
    assert account.status.value == "waitlisted"
    assert not account.token
    result = account.extra["muse_result"]
    assert result["registration"] == "created"
    assert result["access"]["age_verification"] == "not_required"
    assert result["access"]["chat"] == "unknown"
    assert result["server_account_id"] == "server-id"
    assert "secret-abra" not in json.dumps(account.extra)
    with Session(isolated) as session:
        row = session.exec(select(db.MuseAttempt)).one()
        assert row.completion_submitted
        assert secret_box.decrypt_json(row.credentials_cipher)["expires_in"] == 3600
        records = secret_box.decrypt_json(row.evidence_cipher)
        # 原有九条协议响应仍完整；HAR原文和私有摘要现在也进入同一密文容器。
        responses = [r for r in records if r.get("capture_schema_version") == 2]
        assert len(responses) == 9
        assert next(r for r in records if r["stage"] == "terms_confirmation")["confirmation"]["action"] == "accept"
        assert [record["stage"] for record in responses[-3:]] == [
            "/hatch/activation_statuses", "/hatch/tos_status", "/hatch/viewer/profile"]
        assert "secret-abra" not in row.evidence_cipher
    app = FastAPI(); app.include_router(router)
    client = TestClient(app)
    output = client.get(f"/muse/tasks/{platform._task_id}")
    assert "secret-abra" not in output.text and "credentials_cipher" not in output.text
    assert output.json()["attempts"][0]["device_id"] == result["device_id"]
    restored = client.post(f"/muse/attempts/{result['attempt_id']}/recover")
    assert restored.status_code == 200
    assert "secret-abra" not in restored.text
    with Session(isolated) as session:
        saved = session.exec(select(db.AccountModel)).one()
        assert saved.token == "" and "secret-abra" not in saved.extra_json


def test_read_failures_do_not_erase_creation(isolated, monkeypatch):
    platform, wire = execute(monkeypatch, status_failure=True)
    account = platform.register(email="queryfail@example.test")
    result = account.extra["muse_result"]
    assert result["registration"] == "created"
    assert result["access"]["age_verification"] == "unknown"
    assert account.status.value == "registered"
    assert len(wire.posts) == 4


def test_null_waitlist_gets_one_bounded_recheck_and_keeps_observations(isolated, monkeypatch):
    platform, wire = execute(monkeypatch)
    original = wire.get
    activation_calls = []
    def get(url, **kwargs):
        if url.endswith("activation_statuses"):
            activation_calls.append(kwargs.get("params"))
            wire.gets.append((url, kwargs))
            return Response({"waitlist_status": "waitlisted" if len(activation_calls) == 3 else None,
                             "ccv_status": "not_required"})
        return original(url, **kwargs)
    wire.get = get
    waits = []
    monkeypatch.setattr(implementation.MuseAppRegistrationEngine, "wait_for_status", lambda self: waits.append(1))
    account = platform.register(email="initial-null@example.test")
    result = account.extra["muse_result"]
    assert activation_calls == [None, {"device_id": result["device_id"]}, {"device_id": result["device_id"]}]
    assert waits == [1] and len(wire.posts) == 4
    # 账号维度只认 session 作用域：设备级 waitlisted 不再把账号标成候补。
    assert result["registration"] == "created" and result["access"]["waitlist"] == "unknown"
    assert result["access"]["waitlist_device"] == "joined"
    assert len(result["access_observations"]) == 6
    assert result["access_observations"][0]["snapshot"]["waitlist"] == "unknown"
    assert result["access_observations"][-1]["snapshot"]["waitlist"] == "joined"
    assert result["access"]["terms"] == "not_accepted"
    assert result["access"]["chat"] == "unknown"


def test_persistent_null_remains_unknown_after_single_recheck(isolated, monkeypatch):
    platform, wire = execute(monkeypatch)
    original = wire.get
    calls = []
    def get(url, **kwargs):
        if url.endswith("activation_statuses"):
            calls.append(url)
            return Response({"waitlist_status": None})
        return original(url, **kwargs)
    wire.get = get
    monkeypatch.setattr(implementation.MuseAppRegistrationEngine, "wait_for_status", lambda self: None)
    account = platform.register(email="persistent-null@example.test")
    assert len(calls) == 3 and len(wire.posts) == 4
    assert account.extra["muse_result"]["access"]["waitlist"] == "unknown"


def test_stop_during_recheck_retains_creation_and_prior_queries(isolated, monkeypatch):
    from core.task_runtime import StopTaskRequested, LocalPostSuccessError
    platform, wire = execute(monkeypatch)
    original = wire.get
    def get(url, **kwargs):
        if url.endswith("activation_statuses"):
            wire.gets.append((url, kwargs))
            return Response({"waitlist_status": None})
        return original(url, **kwargs)
    wire.get = get
    def stop(self):
        raise StopTaskRequested()
    monkeypatch.setattr(implementation.MuseAppRegistrationEngine, "wait_for_status", stop)
    with pytest.raises(LocalPostSuccessError) as error:
        platform.register(email="stop-recheck@example.test")
    result = error.value.account.extra["muse_result"]
    assert result["registration"] == "created" and result["execution"] == "stopped"
    assert len(result["access_observations"]) == 5
    assert len(wire.posts) == 4 and len(wire.gets) == 5
    with Session(isolated) as session:
        row = session.exec(select(db.MuseAttempt)).one()
        assert secret_box.decrypt_json(row.credentials_cipher)["abra_user_id"] == "uid"


@pytest.mark.parametrize("final,exception,code,registration", [
    (Response({"type": "registrationBlocked"}, 403), MuseAppError, "registrationBlocked", "rejected"),
    (requests.Timeout(), OfficialResultUnknownError, "completion_result_unknown", "unknown"),
    (Response({}, 201), OfficialResultUnknownError, "completion_result_unknown", "unknown"),
    (Response({}, 429), OfficialResultUnknownError, "completion_result_unknown", "unknown"),
    (Response({}, 500), OfficialResultUnknownError, "completion_result_unknown", "unknown"),
])
def test_failures_never_retry(isolated, monkeypatch, final, exception, code, registration):
    platform, wire = execute(monkeypatch, final)
    with pytest.raises(exception):
        platform.register(email="failure@example.test")
    assert len(wire.posts) == 4
    result = public_attempts(platform._task_id)[0]
    assert result["result_code"] == code and result["registration"] == registration
    assert result["email"] == "failure@example.test" and result["waterfall_id"]
    with pytest.raises(NonRetryableRegisterError, match="已有协议尝试"):
        platform.register(email="FAILURE@example.test")
    assert len(wire.posts) == 4


def test_restart_submission_lock_and_installation(isolated):
    first = AppJournal(task_id="one", email="one@example.test")
    first.before_request("register_completion")
    resumed = AppJournal.__new__(AppJournal); resumed.id = first.id
    with pytest.raises(NonRetryableRegisterError):
        resumed.before_request("register_completion")
    second = AppJournal(task_id="two", email="two@example.test")
    assert second.device_id == first.device_id
    assert second.waterfall_id != first.waterfall_id
    assert public_attempts("one")[0]["registration"] == "unknown"


def test_manual_input_binding_and_no_duplicate(monkeypatch):
    import time
    key = ("test-task", "test-attempt")
    app_interaction._pending[key] = {"public": {"kind": "otp", "email": "one@example.test"}, "deadline": time.monotonic() + 10, "value": None}
    try:
        with pytest.raises(ValueError):
            app_interaction.submit("other-task", key[1], "otp", "123456")
        with pytest.raises(ValueError):
            app_interaction.submit(*key, "terms", "123456")
        app_interaction.submit(*key, "otp", "123456")
        with pytest.raises(ValueError):
            app_interaction.submit(*key, "otp", "654321")
        assert "123456" not in json.dumps(app_interaction.pending(key[0]))
    finally:
        app_interaction._pending.pop(key, None)


def test_closed_switch_before_any_attempt(isolated, monkeypatch):
    platform, wire = execute(monkeypatch)
    monkeypatch.setattr(implementation, "protocol_enabled", lambda: False)
    with pytest.raises(NonRetryableRegisterError, match="开关"):
        platform.register(email="disabled@example.test")
    assert not wire.posts


@pytest.mark.parametrize("rejected", [False, True])
def test_public_task_entry_and_history(isolated, monkeypatch, rejected):
    from api import tasks
    from core import config_store
    from core import shifter
    from core.registry import load_all
    from core.plugin_catalog import load_catalog
    load_all(); load_catalog()
    monkeypatch.setattr(tasks, "engine", isolated)
    monkeypatch.setattr(config_store, "engine", isolated)
    monkeypatch.setattr(shifter, "prepare_task_exit", lambda: {
        "ok": True, "provider": "manual", "use_shifter": False, "proxy_url": None, "safe": {}})
    monkeypatch.setattr(shifter, "check_connectivity", lambda **kwargs: {
        "status": shifter.STATUS_OK, "ip": "192.0.2.100", "country": "JP"})
    wire = Wire(Response({"type": "registrationBlocked"}, 403) if rejected else Response(CREDS, 201))
    monkeypatch.setattr(implementation, "MuseAppClient", lambda **kwargs: MuseAppClient(session=wire, **kwargs))
    uploads = []
    monkeypatch.setattr(tasks, "_auto_upload_integrations", lambda *args: uploads.append(args))
    app = FastAPI(); app.include_router(tasks.router, prefix="/api")
    app.include_router(router, prefix="/api")
    client = TestClient(app)
    response = client.post("/api/tasks/register", json={
        "platform": "muse", "executor_type": "protocol", "email": "api@example.test",
        "proxy": "http://proxy.test:8080", "count": 1, "concurrency": 1,
        "register_retry_times": 0, "extra": PROFILE})
    assert response.status_code == 200, response.text
    task_id = response.json()["task_id"]
    snapshot = client.get(f"/api/tasks/{task_id}")
    assert snapshot.status_code == 200
    result = snapshot.json()["meta"]["muse_attempts"][0]
    assert result["registration"] == ("rejected" if rejected else "created")
    # 用户 2026-12-08 定义：只有开通 VM 才算成功。
    # 这里的模拟响应没有 VM，所以无论建号还是被拒，success 都必须是 0。
    assert snapshot.json()["success"] == 0
    # 建号但无 VM 要单独计入「未完成」，不能悄悄消失
    if not rejected:
        assert snapshot.json()["incomplete"] == 1
        assert snapshot.json()["registered"] == 1
    assert len(wire.posts) == 4 and not uploads
    with Session(isolated) as session:
        history = session.exec(select(db.TaskLog)).one()
        assert json.loads(history.detail_json)["muse_result"]["waterfall_id"] == result["waterfall_id"]
        assert "secret-abra" not in history.detail_json
        if rejected:
            assert json.loads(history.detail_json)["result_code"] == "registrationBlocked"


def test_preflight_single_attempt_policy(isolated, monkeypatch):
    from api.tasks import _prepare_register_request, RegisterTaskRequest
    from fastapi import HTTPException
    from core.registry import load_all
    from core.plugin_catalog import load_catalog
    load_all(); load_catalog()
    for fields in ({"count": 2}, {"concurrency": 2}, {"register_retry_times": 1}):
        payload = {"platform": "muse", "executor_type": "protocol", "email": "one@example.test",
                   "register_retry_times": 0, "extra": PROFILE, **fields}
        with pytest.raises(HTTPException, match="1.*1.*0"):
            _prepare_register_request(RegisterTaskRequest(**payload))


def test_recover_credentials_from_sealed_response_after_save_failure(isolated, monkeypatch):
    from core.task_runtime import LocalPostSuccessError
    platform, wire = execute(monkeypatch)
    original = AppJournal.save
    def failed_credentials(self, public, *, credentials=None):
        if credentials is not None:
            raise OSError("disk full")
        return original(self, public)
    monkeypatch.setattr(AppJournal, "save", failed_credentials)
    with pytest.raises(LocalPostSuccessError):
        platform.register(email="recover@example.test")
    app = FastAPI(); app.include_router(router)
    with Session(isolated) as session:
        attempt = session.exec(select(db.MuseAttempt)).one()
        assert not attempt.credentials_cipher
        attempt_id = attempt.id
    response = TestClient(app).post(f"/muse/attempts/{attempt_id}/recover")
    assert response.status_code == 200
    assert response.json()["result"]["registration"] == "created"
    assert "secret-abra" not in response.text and len(wire.posts) == 4
    from api.accounts import get_stats
    with Session(isolated) as session:
        stats = get_stats(session)
    assert stats["muse_dimensions"]["registration"]["created"] == 1
    assert "context" not in stats["muse_dimensions"]


def test_safe_export_keeps_ids_without_tokens(isolated, monkeypatch):
    from services.account_export import render_accounts
    platform, _ = execute(monkeypatch)
    account = platform.register(email="export@example.test")
    output = render_accounts([account], "muse_result_json")
    result = json.loads(output)[0]["muse_result"]
    assert result["device_id"] == account.extra["muse_result"]["device_id"]
    assert result["access"]["age_verification"] == "not_required"
    assert "secret-abra" not in output


def test_global_mailbox_contract_not_vendor_specific(isolated, monkeypatch):
    from core.base_mailbox import BaseMailbox, MailboxAccount
    class Mailbox(BaseMailbox):
        def get_email(self):
            return MailboxAccount(email="global@example.test")
        def get_current_ids(self, account):
            return {"old-message"}
        def wait_for_code(self, account, **kwargs):
            assert kwargs["before_ids"] == {"old-message"}
            return "123456"
    platform, wire = execute(monkeypatch)
    platform.config.extra["muse_otp_mode"] = "auto"
    platform.mailbox = Mailbox()
    account = platform.register()
    assert account.email == "global@example.test" and len(wire.posts) == 4


def test_explicit_region_hint_is_independent_of_network_and_completion(isolated, monkeypatch):
    """目标18版OTP提示来自任务，开户region=null，不用代理国家覆盖资料。"""
    platform, wire = execute(monkeypatch)
    platform.config.extra.update(muse_region="JP", muse_send_region=True)
    platform._registration_exit = {"ip": "192.0.2.100", "country": "DE", "source": "shifter_attempt_probe"}
    account = platform.register(email="germany@example.test")
    assert wire.posts[1][1]["json"]["region"] == "JP"
    assert "region" not in wire.posts[3][1]["json"]
    assert account.region == "JP"
    result = account.extra["muse_result"]
    assert result["send_otp_region"] == "JP"
    assert result["registration_exit"]["country"] == "DE"
    assert result["region_sources"]["send_otp"] == "task"


@pytest.mark.parametrize("exit_info", [None, {"ip": "192.0.2.1"}, {"ip": "invalid", "country": "JP"}])
def test_missing_exit_country_stops_before_send(isolated, monkeypatch, exit_info):
    platform, wire = execute(monkeypatch)
    platform._registration_exit = exit_info
    with pytest.raises(NonRetryableRegisterError):
        platform.register(email="no-exit@example.test")
    assert not wire.posts


def test_shifter_round_preserves_actual_probe_country(isolated, monkeypatch):
    from core import shifter
    monkeypatch.setattr(shifter, "check_connectivity", lambda **kwargs: {
        "status": shifter.STATUS_OK, "ip": "192.0.2.20", "country": "FR", "checked_at": "test-observation"})
    result = shifter.prepare_attempt_exit(
        "http://customer-demoUser-country-fr-sid-baseSid001-ttl-180:proxy-pass@p.shifter.io:443")
    assert result["ok"]
    assert result["country"] == "FR" and result["safe"]["country"] == "FR"
    assert result["checked_at"] == "test-observation"


def test_v2_save_and_recover_are_atomic_and_preserve_user_changes(isolated, monkeypatch):
    from services.registration_persistence import save_registered_account
    platform, wire = execute(monkeypatch)
    account = platform.register(email="preserved@example.test")
    assert account.extra["muse_result"]["persistence"] == "pending"
    saved = save_registered_account(account)
    result = public_attempts(platform._task_id)[0]
    assert result["schema_version"] == 2
    assert result["account_id"] == saved.id and result["persistence"] == "saved"
    assert not result["recoverable"] and result["credentials"] == "stored"
    with Session(isolated) as session:
        row = session.get(db.AccountModel, saved.id)
        row.password = "user-password"
        row.status = "subscribed"
        extra = row.get_extra(); extra["note"] = "user-note"
        extra["muse_result"]["access"]["chat"] = "verified"
        row.set_extra(extra); session.add(row); session.commit()
    app = FastAPI(); app.include_router(router)
    client = TestClient(app)
    attempt_id = result["attempt_id"]
    for _ in range(2):
        response = client.post(f"/muse/attempts/{attempt_id}/recover")
        assert response.status_code == 200, response.text
        assert response.json()["account_id"] == saved.id
    with Session(isolated) as session:
        row = session.exec(select(db.AccountModel)).one()
        assert row.password == "user-password" and row.status == "subscribed"
        assert row.get_extra()["note"] == "user-note"
        assert row.get_extra()["muse_result"]["access"]["chat"] == "verified"
    assert len(wire.posts) == 4


@pytest.mark.parametrize("control", ["stop", "skip", "ttl"])
def test_post_creation_control_stops_further_get_and_preserves_account(isolated, monkeypatch, control):
    from core.task_runtime import (LocalPostSuccessError, StopTaskRequested,
                                  SkipCurrentAttemptRequested, ProxySessionExpiredError)
    from services.registration_persistence import save_registered_account
    platform, wire = execute(monkeypatch)
    gets = []
    exception = {"stop": StopTaskRequested, "skip": SkipCurrentAttemptRequested,
                 "ttl": ProxySessionExpiredError}[control]
    def interrupted_get(url, **kwargs):
        gets.append(url)
        raise exception("control")
    wire.get = interrupted_get
    with pytest.raises(LocalPostSuccessError) as error:
        platform.register(email=f"{control}@example.test")
    assert len(gets) == 1, "停止不能被query_failed吞掉再执行第二个GET"
    account = error.value.account
    assert account.extra["muse_result"]["registration"] == "created"
    expected = {"stop": "stopped", "skip": "skipped", "ttl": "failed"}[control]
    assert account.extra["muse_result"]["execution"] == expected
    assert account.extra["muse_result"]["http_status"] == 201
    assert account.extra["muse_result"]["error"]["stage"] == "activation_status"
    assert account.extra["muse_result"]["error"]["http_status"] is None
    saved = save_registered_account(account)
    assert saved.id and public_attempts(platform._task_id)[0]["persistence"] == "saved"
    assert len(wire.posts) == 4


@pytest.mark.parametrize("control", ["stop", "skip", "ttl"])
def test_explicit_activation_interruption_preserves_credentials(isolated, monkeypatch, control):
    from core.task_runtime import (LocalPostSuccessError, StopTaskRequested,
                                  SkipCurrentAttemptRequested, ProxySessionExpiredError)
    platform, wire = execute(monkeypatch)
    platform.config.extra["muse_activate"] = True
    exception = {"stop": StopTaskRequested, "skip": SkipCurrentAttemptRequested,
                 "ttl": ProxySessionExpiredError}[control]
    calls = []
    def interrupted_get(url, **kwargs):
        calls.append(url)
        raise exception("control")
    wire.get = interrupted_get
    with pytest.raises(LocalPostSuccessError) as error:
        platform.register(email=f"activation-{control}@example.test")
    assert len(calls) == 1
    assert len(wire.posts) == 4
    assert error.value.account.extra["muse_result"]["registration"] == "created"
    with Session(isolated) as session:
        attempt = session.exec(select(db.MuseAttempt)).one()
        assert secret_box.decrypt_json(attempt.credentials_cipher)["abra_user_id"] == "uid"


def test_restart_coordinated_by_public_task_layer(isolated, monkeypatch):
    from api import tasks
    monkeypatch.setattr(tasks, "engine", isolated)
    journal = AppJournal(task_id="orphan-test", email="orphan@example.test")
    journal.save({"stage": "awaiting_otp", "execution": "waiting_input", "registration": "in_progress", "result_code": "pending"})
    with Session(isolated) as session:
        session.add(db.TaskRunModel(id="orphan-test", platform="muse", status="running"))
        session.commit()
    tasks._finalize_orphan_tasks()
    result = public_attempts("orphan-test")[0]
    assert result["execution"] == "interrupted" and result["result_code"] == "task_interrupted"
    assert app_interaction.pending("orphan-test") == []
    app = FastAPI(); app.include_router(router)
    assert TestClient(app).post("/muse/tasks/orphan-test/input", json={
        "attempt_id": journal.id, "kind": "otp", "value": "123456"}).status_code == 409


def test_key_preflight_happens_before_mailbox_acquisition(isolated, monkeypatch):
    platform, wire = execute(monkeypatch)
    platform.config.extra["muse_otp_mode"] = "auto"
    class Mailbox:
        def get_email(self):
            pytest.fail("密钥预检失败后不能领邮箱")
    platform.mailbox = Mailbox()
    monkeypatch.setattr(implementation, "storage_preflight", lambda: (_ for _ in ()).throw(OSError("storage")))
    with pytest.raises(OSError):
        platform.register()
    assert not wire.posts


def test_missing_or_replaced_key_never_silently_creates_new_key(isolated, tmp_path, monkeypatch):
    from core.secret_box import SecretBox, CredentialKeyError
    key_path = tmp_path / "key"
    monkeypatch.setenv("CREDENTIAL_ENCRYPTION_KEY_FILE", str(key_path))
    box = SecretBox(); cipher = box.encrypt_json({"fixture": True})
    key_path.unlink()
    with pytest.raises(CredentialKeyError, match="缺失"):
        box.preflight([cipher])
    assert not key_path.exists()
    # 缓存也不能掩盖磁盘密钥被替换。
    SecretBox().encrypt_json({})
    with pytest.raises(Exception):
        box.preflight([cipher])


def test_stream_connection_is_captured_before_response_is_consumed(isolated):
    from io import BytesIO
    from platforms.muse.app_protocol import AppContext
    class Raw(BytesIO):
        def __init__(self):
            super().__init__(b'{"access_token":"fixture"}')
            self._connection = type("Connection", (), {"host": "proxy.test", "_tunnel_host": "hatch-api.meta.ai", "proxy": None, "sock": None})()
        def stream(self, size, decode_content=True):
            while data := self.read(size):
                yield data
            self._connection = None
    response = requests.Response(); response.status_code = 201; response.raw = Raw()
    wire = Wire(response); wire.replies = [response]
    captured = []
    client = MuseAppClient(proxy_url="http://proxy.test:8080", context=AppContext("own", "flow"), session=wire, capture=captured.append)
    client.start()
    assert captured and response.raw._connection is None
    assert client.events[0]["connection"]["available"] is True
    assert client.events[0]["connection"]["tunnel_host"] == "hatch-api.meta.ai"
    assert captured[0]["connection"]["tunnel_host"] == "hatch-api.meta.ai"
    client.close()


def test_muse_api_refuses_gpt_task_and_running_recovery(isolated, monkeypatch):
    from api import tasks
    monkeypatch.setattr(tasks, "engine", isolated)
    with Session(isolated) as session:
        session.add(db.TaskRunModel(id="gpt-task", platform="chatgpt", status="done")); session.commit()
    app = FastAPI(); app.include_router(router); client = TestClient(app)
    assert client.get("/muse/tasks/gpt-task").status_code == 404
    platform, _ = execute(monkeypatch)
    account = platform.register(email="active@example.test")
    with Session(isolated) as session:
        session.add(db.TaskRunModel(id=platform._task_id, platform="muse", status="running")); session.commit()
    monkeypatch.setattr(tasks._task_store, "exists", lambda task: task == platform._task_id)
    response = client.post(f"/muse/attempts/{account.extra['muse_attempt_id']}/recover")
    assert response.status_code == 409


def test_muse_account_filters_stats_details_and_export_agree(isolated):
    from api.accounts import router as accounts_router
    app = FastAPI(); app.include_router(accounts_router)
    client = TestClient(app)
    with Session(isolated) as session:
        ids = []
        for platform, email, result in [
            ("muse", "one@example.test", {"device_id": "DEVICE-ONE", "waterfall_id": "FLOW-ONE", "registration": "created",
                "access": {"waitlist": "joined", "age_verification": "required"}}),
            ("muse", "two@example.test", {"device_id": "DEVICE-TWO", "registration": "created", "access": {"age_verification": "not_required"}}),
            ("chatgpt", "gpt@example.test", {}),
            ("muse", "old@example.test", "legacy-invalid-result"),
        ]:
            row = db.AccountModel(platform=platform, email=email, password="PRIVATE-PASSWORD",
                extra_json=json.dumps({"muse_result": result}))
            session.add(row); session.flush(); ids.append(row.id)
        session.commit()
    for query in ("one@", "device-one", "flow-one"):
        search = {"platform": "muse", "query": query, "muse_state": "age"}
        rows = client.get('/accounts', params=search).json()
        stats = client.get('/accounts/stats', params=search).json()
        exported = client.post('/accounts/export-text', json={**search, "format": "muse_result_json"}).json()
        assert rows["total"] == stats["total"] == exported["total"] == 1
        assert rows['items'][0]['id'] == ids[0]
        assert stats['muse_dimensions']['waitlist']['joined'] == 1
        assert "DEVICE-ONE" in exported['content'] and "PRIVATE-PASSWORD" not in exported['content']
        assert "gpt@example.test" not in exported['content']
    assert client.get('/accounts', params={"platform": "muse"}).json()['total'] == 3
    assert client.get('/accounts/stats').json()['total'] == 4
    assert client.get(f'/accounts/{ids[2]}?platform=muse').status_code == 404
    assert client.post('/accounts/export-text', json={"platform": "muse", "format": "muse_result_json",
        "account_ids": [ids[0], ids[2]]}).status_code == 400


def test_public_task_filter_snapshot_and_sse_share_muse_result(isolated, monkeypatch):
    from api import tasks
    from core.registry import load_all
    load_all(); monkeypatch.setattr(tasks, 'engine', isolated)
    platform, _ = execute(monkeypatch)
    account = platform.register(email='task-view@example.test')
    with Session(isolated) as session:
        session.add(db.TaskRunModel(id=platform._task_id, platform='muse', status='done'))
        session.add(db.TaskRunModel(id='other-platform', platform='chatgpt', status='done'))
        session.commit()
    app = FastAPI(); app.include_router(tasks.router)
    client = TestClient(app)
    all_tasks = client.get('/tasks').json()
    assert {task['platform'] for task in all_tasks} == {'muse', 'chatgpt'}
    listed = client.get('/tasks?platform=muse').json()
    assert len(listed) == 1 and listed[0]['platform'] == 'muse'
    snapshot = client.get(f'/tasks/{platform._task_id}').json()
    assert listed[0]['meta']['muse_attempts'] == snapshot['meta']['muse_attempts']
    assert snapshot['meta']['muse_attempts'][0]['attempt_id'] == account.extra['muse_attempt_id']
    stream = client.get(f'/tasks/{platform._task_id}/logs/stream')
    frames = [json.loads(line[6:]) for line in stream.text.splitlines() if line.startswith('data: ')]
    assert frames[0]['meta']['muse_attempts'] == snapshot['meta']['muse_attempts']
    assert frames[-1]['done'] is True
    other = client.get('/tasks/other-platform').json()
    assert 'muse_attempts' not in other.get('meta', {})


def test_account_callback_failure_rolls_back_account_and_attempt(isolated, monkeypatch):
    from services.registration_persistence import save_registered_account
    platform, _ = execute(monkeypatch)
    account = platform.register(email='rollback@example.test')
    original = MusePlatform.registration_saved
    def fail_after_callback(session, saved, source):
        original(session, saved, source)
        raise OSError('fixture commit failure')
    monkeypatch.setattr(MusePlatform, 'registration_saved', staticmethod(fail_after_callback))
    with pytest.raises(OSError):
        save_registered_account(account)
    with Session(isolated) as session:
        assert session.exec(select(db.AccountModel)).first() is None
    result = public_attempts(platform._task_id)[0]
    assert result['account_id'] is None and result['persistence'] == 'pending'
    assert account.extra['muse_result']['account_id'] is None
    assert account.extra['muse_result']['persistence'] == 'pending'


def test_completion_http_status_uses_actual_response(isolated, monkeypatch):
    platform, _ = execute(monkeypatch, Response(CREDS, 200))
    account = platform.register(email='http200@example.test')
    assert account.extra['muse_result']['http_status'] == 200


def test_recovery_storage_failure_is_safe_and_does_not_register_again(isolated, monkeypatch):
    platform, wire = execute(monkeypatch)
    account = platform.register(email='key-error@example.test')
    monkeypatch.setattr(secret_box, 'decrypt_json', lambda value: (_ for _ in ()).throw(RuntimeError('PRIVATE-KEY-MATERIAL')))
    app = FastAPI(); app.include_router(router)
    response = TestClient(app).post(f"/muse/attempts/{account.extra['muse_attempt_id']}/recover")
    assert response.status_code == 503
    assert 'PRIVATE-KEY-MATERIAL' not in response.text
    assert len(wire.posts) == 4


def test_public_preflight_fails_before_any_proxy_or_mailbox_call(isolated, monkeypatch):
    from api import tasks
    from core import shifter
    from platforms.muse import app_storage
    from core.registry import load_all
    load_all(); monkeypatch.setattr(tasks, 'engine', isolated)
    monkeypatch.setattr(app_storage, 'storage_preflight', lambda: (_ for _ in ()).throw(OSError('PRIVATE-STORAGE-PATH')))
    monkeypatch.setattr(shifter, 'prepare_task_exit', lambda: pytest.fail('preflight failure must precede proxy preparation'))
    history = []
    monkeypatch.setattr(tasks, '_save_task_log', lambda *args, **kwargs: history.append(kwargs))
    request = tasks.RegisterTaskRequest(platform='muse', executor_type='protocol', register_retry_times=0, extra=PROFILE)
    task_id = 'preflight-' + str(uuid4())
    tasks._create_task_record(task_id, request, 'manual')
    tasks._run_register(task_id, request)
    snapshot = tasks._get_task_snapshot(task_id)
    assert snapshot['status'] == 'failed' and snapshot['success'] == 0
    assert 'PRIVATE-STORAGE-PATH' not in json.dumps(snapshot)
    assert history[0]['detail']['stage'] == 'registration_preflight'


def test_muse_preflight_also_protects_existing_public_task_cipher(isolated, tmp_path, monkeypatch):
    from core.secret_box import SecretBox, CredentialKeyError
    from platforms.muse import app_storage
    path = tmp_path / 'public-task-key'
    monkeypatch.setenv('CREDENTIAL_ENCRYPTION_KEY_FILE', str(path))
    box = SecretBox(); cipher = box.encrypt_json({'fixture_recovery': True})
    with Session(isolated) as session:
        session.add(db.TaskRunModel(id='existing-gpt-recovery', platform='chatgpt', status='failed',
            meta_json=json.dumps({'recoverable_account_cipher': cipher})))
        session.commit()
    path.unlink()
    monkeypatch.setattr(app_storage, 'secret_box', box)
    with pytest.raises(CredentialKeyError, match='缺失'):
        app_storage.storage_preflight()
    assert not path.exists()


def test_terminal_task_rejects_input_even_if_slot_is_still_in_memory(isolated, monkeypatch):
    import time
    from api import tasks
    monkeypatch.setattr(tasks, 'engine', isolated)
    journal = AppJournal(task_id='terminal-with-slot', email='stale-slot@example.test')
    with Session(isolated) as session:
        session.add(db.TaskRunModel(id='terminal-with-slot', platform='muse', status='stopped'))
        session.commit()
    slot = {'public': {'kind': 'otp'}, 'deadline': time.monotonic() + 60, 'value': None}
    monkeypatch.setitem(app_interaction._pending, ('terminal-with-slot', journal.id), slot)
    app = FastAPI(); app.include_router(router)
    response = TestClient(app).post('/muse/tasks/terminal-with-slot/input', json={
        'attempt_id': journal.id, 'kind': 'otp', 'value': '123456'})
    assert response.status_code == 409 and slot['value'] is None


@pytest.mark.parametrize('stop_at,expected', [('baseline', 'available'), ('code', 'in_use'), ('none', 'used')])
def test_app_mailbox_lifecycle_uses_real_shared_outlook_record(isolated, monkeypatch, stop_at, expected):
    from core.base_mailbox import MailboxAccount, OutlookMailbox
    from core.task_runtime import StopTaskRequested
    platform, wire = execute(monkeypatch)
    email = 'lifecycle@example.test'
    with Session(isolated) as session:
        row = db.OutlookAccountModel(email=email, password='fixture', client_id='fixture', refresh_token='fixture', status='in_use', claim_id='fixture-claim-id')
        session.add(row); session.commit(); session.refresh(row); row_id = row.id
    mailbox = OutlookMailbox()
    # 生产 get_email() 一定带 claim_id（core/base_mailbox.py:3926），夹具必须一致，
    # 否则 finish() 的『缺少持有者』守卫会拒绝释放，测出的是夹具缺陷而非产品行为。
    _claim = 'fixture-claim-id'
    mailbox.get_email = lambda: MailboxAccount(email=email, account_id=str(row_id),
                                               extra={'claim_id': _claim})
    def baseline(account):
        if stop_at == 'baseline': raise StopTaskRequested('fixture stop')
        return set()
    def code(*args, **kwargs):
        if stop_at == 'code': raise StopTaskRequested('fixture stop')
        return '123456'
    mailbox.get_registration_message_ids = baseline
    mailbox.wait_for_code = code
    platform.mailbox = mailbox; platform.config.extra['muse_otp_mode'] = 'auto'
    if stop_at == 'none':
        platform.register()
    else:
        with pytest.raises(StopTaskRequested): platform.register()
    with Session(isolated) as session:
        assert session.get(db.OutlookAccountModel, row_id).status == expected
    assert len(wire.posts) == (0 if stop_at == 'baseline' else 2 if stop_at == 'code' else 4)


@pytest.mark.parametrize('control', ['stop', 'skip', 'ttl'])
def test_public_control_history_keeps_identity_and_does_not_borrow_previous_http(isolated, monkeypatch, control):
    from api import tasks
    from core import shifter
    from core.registry import load_all
    from core.plugin_catalog import load_catalog
    from core.task_runtime import StopTaskRequested, SkipCurrentAttemptRequested, ProxySessionExpiredError
    load_all(); load_catalog(); monkeypatch.setattr(tasks, 'engine', isolated)
    monkeypatch.setattr(shifter, 'prepare_task_exit', lambda: {'ok': True, 'provider': 'manual', 'use_shifter': False, 'safe': {}})
    monkeypatch.setattr(shifter, 'check_connectivity', lambda **kwargs: {'status': shifter.STATUS_OK, 'ip': '192.0.2.1', 'country': 'DE'})
    wire = Wire(Response(CREDS, 201))
    monkeypatch.setattr(implementation, 'MuseAppClient', lambda **kwargs: MuseAppClient(session=wire, **kwargs))
    exception = {'stop': StopTaskRequested, 'skip': SkipCurrentAttemptRequested, 'ttl': ProxySessionExpiredError}[control]
    monkeypatch.setattr(app_interaction, 'wait', lambda *args, **kwargs: (_ for _ in ()).throw(exception('fixture control')))
    history = []
    monkeypatch.setattr(tasks, '_save_task_log', lambda *args, **kwargs: history.append(kwargs))
    app = FastAPI(); app.include_router(tasks.router)
    client = TestClient(app)
    response = client.post('/tasks/register', json={'platform': 'muse', 'executor_type': 'protocol',
        'email': 'controlled@example.test', 'proxy': 'http://fixture:8080', 'register_retry_times': 0, 'extra': PROFILE})
    assert response.status_code == 200
    result = history[0]['detail']['muse_result']
    assert result['execution'] == {'stop': 'stopped', 'skip': 'skipped', 'ttl': 'failed'}[control]
    assert result['email'] == 'controlled@example.test' and result['device_id'] and result['waterfall_id']
    assert result['http_status'] is None and result['error']['http_status'] is None
    assert len(wire.posts) == 2


def test_exit_consistency_unknown_when_source_missing(isolated, monkeypatch):
    """P100.4 第 2 条：初始合法 IP 但来源未知时，不得声称与末尾同链路一致。"""
    platform, wire = execute(monkeypatch)
    platform._registration_exit = {"ip": "192.0.2.100", "country": "JP"}
    platform._registration_exit_observer = lambda: {"ok": True, "ip": "192.0.2.100",
        "country": "JP", "checked_at": "2026-12-02T13:00:00Z"}
    account = platform.register(email="nosource@example.test")
    result = account.extra["muse_result"]
    assert result["exit_consistency"] == "unknown"
    after = [o for o in result["exit_observations"] if o["phase"] == "after_registration"][0]
    assert after["outcome"] == "observed"
    assert after.get("reason") == "incomparable_unknown_source"
