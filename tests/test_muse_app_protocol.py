"""App 契约隔离回归：不访问官网、不发码、不使用运行数据库。"""
from datetime import date
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
import requests

from core.task_runtime import OfficialResultUnknownError, ProxySessionExpiredError
from platforms.muse.app_protocol import AppContext, MuseAppClient, MuseAppError, encode_payload, request_diagnostic


class Response:
    def __init__(self, data, status=200, broken_diagnostic=False):
        self.data, self.status_code, self.closed = data, status, False
        self.broken_diagnostic = broken_diagnostic

    @property
    def raw(self):
        assert not self.closed
        if self.broken_diagnostic:
            raise RuntimeError("private connection API changed")
        def peer():
            assert not self.closed
            return ("192.0.2.10", 443)
        return SimpleNamespace(_connection=SimpleNamespace(
            host="proxy.example", _tunnel_host="hatch-api.meta.ai",
            proxy=SimpleNamespace(host="proxy.example"), sock=SimpleNamespace(getpeername=peer)))

    def json(self):
        if isinstance(self.data, Exception):
            raise self.data
        return self.data

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.closed = True


class Session:
    def __init__(self, replies):
        self.replies, self.calls, self.closed = list(replies), [], False
        self.gets = []

    def post(self, url, **kwargs):
        self.calls.append((url, kwargs))
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    def close(self):
        self.closed = True

    def get(self, url, **kwargs):
        self.gets.append((url, kwargs))
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


CREDS = {"abra_access_token": "secret-abra", "abra_user_id": "uid",
         "frl_access_token": "secret-frl", "frl_account_id": "fid", "refresh_token": "  "}
PROFILE = dict(first_name="Test", last_name="User", birthday=date(1990, 1, 1), accepted_terms_version="v1")


def setup_client(final=None, confirm=None, send=None, checkpoint=None, **client_options):
    replies = [Response({"access_token": "secret-temp"}, 201),
               Response(send if send is not None else {
                   "flow": "register", "has_muse_account": False,
                   "registration_state": "otp_sent", "auth_state": "secret-state"}, 201),
               Response(confirm if confirm is not None else {
                   "registration_state": "proceed_to_completion", "completion_handle": "secret-handle",
                   "tos": {"content_version": "v1", "clause": [{"text": "terms"}]}}),
               final if final is not None else Response(CREDS)]
    session = Session(replies)
    client = MuseAppClient(proxy_url="http://proxy-user:proxy-secret@proxy.example:443",
                           context=AppContext("own-install", "own-flow"), session=session,
                           checkpoint=checkpoint, **client_options)
    return client, session


def ready(client):
    client.start()
    client.send_otp("test@example.com", "JP")
    client.confirm_otp("123456")


def test_four_step_contract_and_business_connection_evidence():
    client, session = setup_client()
    ready(client)
    result = client.complete(**PROFILE)
    assert client.state == "credentials_received"
    assert client.registration_result["registration"] == "created"
    assert client.registration_result["access"]["age_verification"] == "unknown"
    assert client.registration_result["access"]["chat"] == "unknown"
    assert result == {**CREDS, "refresh_token": None}
    # requests 传输已删除，不再有 trust_env / adapter 概念；改为确认传输类型。
    assert client.transport.name == "test_injected"
    assert [url.rsplit("/", 1)[1] for url, _ in session.calls] == [
        "start", "send_otp", "confirm_otp", "register_completion"]
    for url, call in session.calls:
        assert url.startswith("https://hatch-api.meta.ai/hatch/auth/")
        assert call["json"]["device_id"] == "OWN-INSTALL"
        assert call["json"]["waterfall_id"] == "own-flow"
        assert call["stream"] is True and call["allow_redirects"] is False
        assert call["proxies"] == {} or isinstance(call["proxies"], dict)
        assert call["timeout"] == (10, 30)
    assert "Authorization" not in session.calls[0][1]["headers"]
    assert all(c[1]["headers"]["Authorization"] == "Bearer secret-temp" for c in session.calls[1:])
    assert session.calls[1][1]["json"]["supported_landing_presentations"] == ["neutral"]
    confirm = session.calls[2][1]["json"]
    assert confirm["auth_state"] == "secret-state" and confirm["otp_code"] == "123456"
    assert confirm["supports_account_selection"] is False
    assert confirm["supported_disclosure_presentations"] == []
    final = session.calls[3][1]["json"]
    # 目标18版新用户完成调用方传region=null，网络序列化省略。
    assert "region" not in final
    assert final["completion_handle"] == "secret-handle"
    assert final["tos_content_version"] == "v1" and final["date_of_birth"] == "1990-01-01"
    for event in client.events:
        assert event["connection"]["socket_peer"] == ["192.0.2.10", 443]
        assert event["connection"]["tunnel_host"] == "hatch-api.meta.ai"
        assert event["time_utc"] and event["request_header_names"]
    diagnostic = json.dumps(client.events)
    for secret in ["secret-temp", "secret-state", "secret-handle", "123456", "test@example.com", "proxy-secret", "secret-abra"]:
        assert secret not in diagnostic
    client.close()
    assert session.closed and client.state == "closed" and not client._credentials


def test_null_omission_preserves_defaults():
    assert encode_payload({"a": None, "b": False, "c": [], "d": ""}) == {"b": False, "c": [], "d": ""}


@pytest.mark.parametrize("legacy_flag", [None, False, True, "false", "true", 1])
def test_no_system_age_claim_without_real_source_even_with_legacy_config(legacy_flag):
    options = {} if legacy_flag is None else {"os_age_range": legacy_flag}
    client, session = setup_client(**options)
    ready(client)
    # 即便旧调用方仍设置这个兼容属性，也不能重新开启生日构造声明。
    client.os_age_range = True
    client.complete(**PROFILE)
    body = session.calls[-1][1]["json"]
    assert "os_age_range" not in body
    assert body["date_of_birth"] == "1990-01-01"


def test_truthful_ua_used_by_registration_and_status():
    from platforms.muse.app_transport import USER_AGENT
    client, session = setup_client()
    ready(client)
    client.complete(**PROFILE)
    session.replies.append(Response({'state': 'REQUIRED'}))
    client.read_age_verification_status()
    for _, kwargs in session.calls + session.gets:
        assert kwargs['headers']['User-Agent'] == USER_AGENT
        assert 'Android' not in USER_AGENT and 'Dalvik' not in USER_AGENT


@pytest.mark.parametrize('kind', ['two_factor_decline', 'two_factor_linking', 'two_factor_meta_account', 'show_muse_transparency'])
def test_additional_apk_interactions_are_not_silently_ignored(kind):
    client, session = setup_client(confirm={'registration_state': 'proceed_to_completion',
        'completion_handle': 'private-handle', kind: True if kind == 'show_muse_transparency' else {}})
    client.start(); client.send_otp('test@example.test', 'JP')
    with pytest.raises(MuseAppError) as error: client.confirm_otp('123456')
    assert error.value.required_interactions == [kind]
    assert error.value.interaction_details[0]['phase'] == 'before_completion'
    assert 'private-handle' not in json.dumps(error.value.interaction_details)
    assert len(session.calls) == 3


def test_selection_state_context_does_not_override_completion_branch():
    client, session = setup_client(confirm={'registration_state': 'proceed_to_completion',
        'completion_handle': 'handle', 'selection_state': 'context',
        'requires_name': True, 'requires_birthday': True, 'tos': {'content_version': 'v1'}})
    ready(client)
    client.complete(**PROFILE)
    assert len(session.calls) == 4 and client.state == 'credentials_received'


def test_system_age_requirement_distinct_from_post_creation_age():
    client, session = setup_client(confirm={'registration_state': 'proceed_to_completion',
        'completion_handle': 'handle', 'os_age_collection': {}})
    client.start(); client.send_otp('test@example.test', 'JP')
    with pytest.raises(MuseAppError) as error: client.confirm_otp('123456')
    assert error.value.interaction_details == [{'kind': 'os_age_collection', 'phase': 'before_completion',
        'status': 'runtime_required', 'reason': 'android_os_age_integration_unavailable'}]
    assert len(session.calls) == 3 and not client._credentials


def test_diagnostic_captures_wire_shape_without_personal_or_secret_values():
    client, session = setup_client()
    ready(client)
    client.complete(**PROFILE)
    for event, (_, call) in zip(client.events, session.calls):
        assert event["request_diagnostic"] == request_diagnostic(call["json"])
        assert set(event["request_diagnostic"]) == set(call["json"])
    send = client.events[1]["request_diagnostic"]
    assert send["supports_meta_two_factor"] is True
    assert send["supported_landing_presentations"] == {"count": 1, "item_types": ["str"]}
    assert client.events[3]["request_diagnostic"]["date_of_birth"]["canonical_iso_date"] is True
    diagnostic = json.dumps(client.events)
    for value in ["1990-01-01", "Test", "User", "OWN-INSTALL", "own-flow"]:
        # 精确身份值，不将标准头名User-Agent误认为姓氏User。
        assert json.dumps(value) not in diagnostic
    unusual = request_diagnostic({"supports_future": "private-value", "supported_future": ["private-value"],
                                  "date_of_birth": "invalid-private-date", "nested": {"token": "private-value"}})
    assert "private-value" not in json.dumps(unusual)
    assert unusual["date_of_birth"]["canonical_iso_date"] is False


def test_request_fields_match_archived_apk_contract():
    """验证非空输入与已知字段范围；nullable region不等于线上必发。

    目标18版nullable/调用方证据见P72契约表；历史字段fixture只做集合检查。
    """
    fixture = json.loads((Path(__file__).parents[1] / "docs/evidence/muse-app-request-shape-fixtures-2026-12-02.json").read_text(encoding="utf-8"))
    client, session = setup_client()
    ready(client)
    client.complete(**PROFILE)
    REQUIRED = {
        "send_otp": {"contact_point"},
        "confirm_otp": {"auth_state", "otp_code"},
        "register_completion": {"completion_handle", "contact_point",
                                "date_of_birth", "tos_content_version"},
    }
    for index, stage in [(1, "send_otp"), (2, "confirm_otp"), (3, "register_completion")]:
        body = set(session.calls[index][1]["json"])
        assert REQUIRED[stage] <= body, f"{stage} 缺必填: {REQUIRED[stage] - body}"
        # 不能发送 APK 模型里不存在的字段（fixture 记录的是 APK 已知字段全集）
        unknown = body - set(fixture[stage])
        assert not unknown, f"{stage} 发送了未知字段: {unknown}"


def test_send_otp_carries_explicit_opted_in_region():
    """显式开启时OTP带任务地区提示，不能推断其为服务端必填。"""
    client, session = setup_client(send_region=True)
    ready(client)
    body = session.calls[1][1]["json"]
    assert "region" in body and str(body["region"]).strip()
    send = session.calls[1][1]["json"]
    assert send["supports_meta_two_factor"] is True
    assert send["supports_ntp_upsell_account_choice"] is True
    assert send["supports_xapp_two_factor_ntp_upsell"] is True
    assert send["region"] == "JP"


def test_native_requires_proxy_while_tigon_does_not():
    """native 在本机出网，必须有出口代理；tigon 由设备内 App 发请求，不需要。

    旧的 requests / httpx_h2 传输已物理删除，传入必须在构造阶段被拒绝。
    """
    client = MuseAppClient(proxy_url=None, context=AppContext("own", "flow"), transport="tigon")
    assert client.transport.name == "tigon"
    client.close()
    with pytest.raises(ValueError):
        MuseAppClient(proxy_url=None, context=AppContext("own", "flow"), transport="native")
    for removed in ("requests", "httpx_h2"):
        with pytest.raises(ValueError):
            MuseAppClient(proxy_url="http://proxy.example:443",
                          context=AppContext("own", "flow"), transport=removed)


def test_current_terms_required_and_returned_copy_cannot_change_version():
    client, session = setup_client()
    ready(client)
    copy = client.terms_for_confirmation()
    copy["content_version"] = "fake"
    copy["clause"][0]["text"] = "changed"
    assert client.terms_for_confirmation()["clause"][0]["text"] == "terms"
    with pytest.raises(MuseAppError, match="current_terms_confirmation_required"):
        client.complete(**{**PROFILE, "accepted_terms_version": "fake"})
    assert len(session.calls) == 3 and client.state == "ready_to_complete"
    client.complete(**PROFILE)


def test_blocked_completion_is_terminal_and_not_retried():
    client, session = setup_client(final=Response({"type": "registrationBlocked", "detail": "private"}, 403))
    ready(client)
    with pytest.raises(MuseAppError, match="registrationBlocked"):
        client.complete(**PROFILE)
    assert client.state == "failed"
    with pytest.raises(MuseAppError, match="unexpected_state"):
        client.complete(**PROFILE)
    assert len(session.calls) == 4 and "private" not in json.dumps(client.events)


@pytest.mark.parametrize("reply", [requests.Timeout("secret transport"), Response(ValueError("bad JSON")),
    Response({}, 503), Response({}, 429), Response({}, 302), Response({}),
    Response({**CREDS, "abra_access_token": " "}), Response(["invalid"]), Response(ValueError(), 403)])
def test_unknown_completion_never_resubmits(reply):
    client, session = setup_client(final=reply)
    ready(client)
    with pytest.raises(OfficialResultUnknownError):
        client.complete(**PROFILE)
    assert client.state == "completion_unknown"
    with pytest.raises(MuseAppError, match="unexpected_state"):
        client.complete(**PROFILE)
    assert len(session.calls) == 4


@pytest.mark.parametrize("challenge", ["os_age_collection", "checkpoint_required", "requires_consent", "account_selection_required", "ntp_upsell", "tos_consent_items", "tos_consent_screen", "selection_state"])
def test_server_challenges_stop_before_completion(challenge):
    client, session = setup_client(confirm={"registration_state": "proceed_to_completion",
                                           "completion_handle": "handle", challenge: {"needed": True}})
    client.start()
    client.send_otp("test@example.com", "JP")
    with pytest.raises(MuseAppError, match="unsupported_challenge"):
        client.confirm_otp("123456")
    assert client.state == "requires_interaction" and len(session.calls) == 3
    with pytest.raises(MuseAppError):
        client.complete(**PROFILE)


@pytest.mark.parametrize('mode', ['local', 'module'])
@pytest.mark.parametrize('attest_request', [{}, {'challenge': 'server-challenge', 'request_id': 'server-request'}])
def test_server_attestation_request_requires_official_runtime(mode, attest_request, monkeypatch):
    from platforms.muse import attestation_local
    from platforms.muse.attestation_client import AttestationClient
    def forbidden(*args, **kwargs):
        pytest.fail('未接官方attestor时不得生成或请求证明')
    monkeypatch.setattr(attestation_local, 'build', forbidden)
    monkeypatch.setattr(AttestationClient, 'generate', forbidden)
    client, session = setup_client(confirm={
        'registration_state': 'proceed_to_completion', 'completion_handle': 'secret-handle',
        'tos': {'content_version': 'v1', 'clause': [{'text': 'terms'}]},
        'attestation_request': attest_request}, attestation_mode=mode,
        attestation_url='http://127.0.0.1:18081')
    client.start(); client.send_otp('test@example.com', 'JP')
    with pytest.raises(MuseAppError, match='unsupported_challenge') as caught:
        client.confirm_otp('123456')
    assert caught.value.required_interactions == ['attestation_request']
    assert caught.value.interaction_details[0]['reason'] == 'device_attestation_unavailable'
    assert client.state == 'requires_interaction' and len(session.calls) == 3
    with pytest.raises(MuseAppError):
        client.complete(**PROFILE)
    assert len(session.calls) == 3


@pytest.mark.parametrize('mode', ['local', 'module'])
def test_force_cannot_fabricate_challenge_or_submit_completion(mode, monkeypatch):
    from platforms.muse.attestation_client import AttestationError
    client, session = setup_client(attestation_mode=mode, attestation_force=True)
    ready(client)
    with pytest.raises(AttestationError, match='device_attestation_unavailable'):
        client.complete(**PROFILE)
    assert len(session.calls) == 3



def test_existing_account_does_not_become_new_registration():
    client, session = setup_client(send={"flow": "login", "has_muse_account": True})
    client.start()
    with pytest.raises(MuseAppError, match="not_new_registration"):
        client.send_otp("test@example.com", "JP")
    assert client.state == "requires_interaction" and len(session.calls) == 2


@pytest.mark.parametrize("field", ["os_age_collection", "ntp_upsell",
                                   "ntp_upsell_choice", "ntp_upsell_pending", "tos_consent_screen"])
def test_empty_apk_interaction_marker_is_not_ignored(field):
    client, session = setup_client(confirm={"registration_state": "proceed_to_completion",
        "completion_handle": "handle", field: {}})
    client.start()
    client.send_otp("marker@example.test", "JP")
    with pytest.raises(MuseAppError) as error:
        client.confirm_otp("123456")
    assert error.value.required_interactions == [field]
    assert client.state == "requires_interaction"
    assert len(session.calls) == 3
    with pytest.raises(MuseAppError, match="unexpected_state"):
        client.complete(**PROFILE)


def test_null_object_challenges_do_not_block_normal_completion():
    client, session = setup_client(confirm={"registration_state": "proceed_to_completion",
        "completion_handle": "handle", "tos": {"content_version": "v1"},
        "os_age_collection": None, "attestation_request": None, "ntp_upsell_choice": None})
    ready(client)
    client.complete(**PROFILE)
    assert len(session.calls) == 4


def test_connection_diagnostic_failure_does_not_erase_credentials():
    client, _ = setup_client(final=Response(CREDS, broken_diagnostic=True))
    ready(client)
    assert client.complete(**PROFILE)["abra_user_id"] == "uid"
    assert client.state == "credentials_received"
    assert client.events[-1]["connection"]["diagnostic_failed"] is True


def test_expired_checkpoint_prevents_submission():
    client, session = setup_client()
    ready(client)
    def expired():
        raise ProxySessionExpiredError("TTL expired")
    client.checkpoint = expired
    with pytest.raises(ProxySessionExpiredError):
        client.complete(**PROFILE)
    assert len(session.calls) == 3


def test_default_transport_is_tigon():
    """默认传输必须是 tigon。

    设备身份只能由模块从 App 真实读取；本地伪造设备头的 native 路径已移除，
    因为伪造值与设备真实值不一致，本身就是可识别的异常信号。
    """
    client = MuseAppClient(proxy_url="http://proxy.example:443",
                           context=AppContext("own", "flow"))
    assert client.transport.name == "tigon"
    client.close()


def test_native_transport_is_rejected():
    with pytest.raises(ValueError):
        MuseAppClient(proxy_url="http://proxy.example:443",
                      context=AppContext("own", "flow"),
                      transport="native")


def test_live_native_status_fixture_uses_abra_and_preserves_registration():
    fixture = json.loads((Path(__file__).parents[1] / 'docs/evidence/muse-app-native-status-fixture-2026-12-02.json').read_text(encoding='utf-8'))
    client, session = setup_client()
    ready(client)
    client.complete(**PROFILE)
    session.replies.extend([Response(fixture['activation']),Response(fixture['age_verification'])])
    activation = client.read_activation_status()
    age = client.read_age_verification_status()
    assert activation['snapshot']['age_verification'] == age['snapshot']['age_verification'] == 'required'
    assert activation['snapshot']['geo_access'] == 'not_geo_gated'
    assert activation['snapshot']['activation'] == 'incomplete'
    assert activation['snapshot']['waitlist'] == 'unknown'
    assert activation['snapshot']['age_methods'] == ['CREDIT_CARD','FACEBOOK','INSTAGRAM']
    assert age['snapshot']['age_retries_left'] == 3
    assert client.state == 'credentials_received'
    assert client.registration_result['registration'] == 'created'
    assert len(session.calls) == 4 and len(session.gets) == 2
    for url, call in session.gets:
        assert call['headers']['Authorization'] == 'Bearer secret-abra'
        assert call['proxies'] == {} or isinstance(call['proxies'], dict)
        assert call['stream'] is True and call['allow_redirects'] is False
    assert 'secret-abra' not in json.dumps(client.registration_result)


@pytest.mark.parametrize('reply,outcome', [(Response({'detail':'secret'},401),'authentication_failed'),
    (Response(ValueError(),200),'invalid_response'), (requests.Timeout('secret'),'transport_failed')])
def test_failed_status_query_never_turns_created_account_into_failure(reply,outcome):
    client,session = setup_client()
    ready(client)
    client.complete(**PROFILE)
    session.replies.append(reply)
    assert client.read_activation_status()['outcome'] == outcome
    assert client.registration_result['registration'] == 'created'
    assert client.state == 'credentials_received'
    assert len(session.calls) == 4 and len(session.gets) == 1


def test_status_lookup_before_credentials_does_not_make_request():
    client,session = setup_client()
    with pytest.raises(MuseAppError,match='unexpected_state'):
        client.read_activation_status()
    assert not session.gets and not session.calls


def test_capture_records_actual_prepared_request_and_stream_timing():
    from datetime import datetime
    from io import BytesIO

    # 与requests真实响应一致：读取正文后连接引用被释放。
    class Raw(BytesIO):
        version = 11
        def __init__(self):
            super().__init__(b'{"access_token":"temporary"}')
            self._connection = SimpleNamespace(host="proxy.example", _tunnel_host="hatch-api.meta.ai",
                proxy=None, sock=None)
        def stream(self, size, decode_content=True):
            while data := self.read(size):
                yield data
            self._connection = None

    response = requests.Response()
    response.status_code = 201
    response.raw = Raw()
    prepared = requests.Request("POST", "https://hatch-api.meta.ai/hatch/auth/start",
        json={"device_id": "OWN-INSTALL", "waterfall_id": "own-flow"}).prepare()
    response.request = prepared
    session = Session([response])
    records = []
    client = MuseAppClient(proxy_url="http://proxy.example:443", context=AppContext("own-install", "own-flow"),
        session=session, capture=records.append)
    client.start()
    record = records[0]
    assert record["request_url"] == prepared.url and record["request_method"] == prepared.method
    assert record["http_version"] == "HTTP/1.1" and record["duration_ms"] >= 0
    assert datetime.fromisoformat(record["request_started_at"]) <= datetime.fromisoformat(record["response_received_at"]) <= datetime.fromisoformat(record["request_finished_at"])
    assert response.raw._connection is None
    assert record["connection"]["tunnel_host"] == "hatch-api.meta.ai"
    import base64
    assert base64.b64decode(record["request_body_base64"]) == prepared.body
    assert record["response_body_encoding"] == "decoded_http_entity"
    client.close()


def test_post_creation_queries_use_own_context_and_do_not_expose_profile():
    client, session = setup_client()
    ready(client)
    client.complete(**PROFILE)
    session.replies.extend([Response({"waitlist_status": "waitlisted"}),
        Response({"has_accepted_tos": False}), Response({"first_name": "PrivateName", "date_of_birth": "1990-01-01"})])
    activation = client.read_activation_status(with_device_context=True)
    terms = client.read_terms_status()
    profile = client.read_profile()
    assert session.gets[0][1]["params"] == {"device_id": "OWN-INSTALL"}
    assert activation["query_context"] == "installation"
    assert terms["snapshot"]["terms"] == "not_accepted"
    assert profile["outcome"] == "received" and "snapshot" not in profile
    public = json.dumps(client.registration_result)
    assert "PrivateName" not in public and "1990-01-01" not in public and "secret-abra" not in public
    assert len(session.calls) == 4


def test_transport_failure_has_durable_diagnostic_without_exception_secrets():
    client, session = setup_client()
    session.replies = [requests.Timeout("proxy-user:proxy-secret token=secret")]
    records = []
    client.capture = records.append
    with pytest.raises(MuseAppError):
        client.start()
    assert records[0]["outcome"] == "transport_failed"
    assert records[0]["duration_ms"] >= 0
    assert "proxy-secret" not in json.dumps(records) and "token=" not in json.dumps(records)


def test_capture_failure_does_not_erase_created_credentials():
    client, session = setup_client()
    # 使用完整的HTTP响应以实际到达密文写入回调。
    response = requests.Response()
    response.status_code = 201
    response._content = json.dumps(CREDS).encode()
    session.replies[-1] = response
    ready(client)
    def fail(record):
        raise OSError("storage unavailable")
    client.capture = fail
    assert client.complete(**PROFILE)["abra_user_id"] == "uid"
    assert client.capture_failed and client.registration_result["registration"] == "created"
