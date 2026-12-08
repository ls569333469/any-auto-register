"""P72-10 local evidence regression; no module or service connections."""
import base64
import json
from datetime import datetime, timezone
from time import monotonic

import pytest

from platforms.muse.app_protocol import AppContext, MuseAppClient
from platforms.muse.app_transport import TigonTransport
from platforms.muse.har import HarRecorder


def fake_transport(monkeypatch, result='201|{"access_token":"fixture-temp"}'):
    transport = TigonTransport({})
    monkeypatch.setattr(transport, '_call', lambda *args: {'result': result})
    return transport


def test_legacy_envelope_never_invents_native_headers_or_protocol(monkeypatch):
    transport = fake_transport(monkeypatch)
    transport._app_user_agent = 'device-snapshot'
    response = transport.post('https://example.test/start', json={'name': '中文'},
                              headers={'User-Agent': 'prepared-client'})
    assert response.raw.version is None
    assert response.headers == {}
    assert json.loads(response.request.body) == {'name': '中文'}
    assert response.request.observation_source == 'client_prepared'
    evidence = transport.last_user_agent_evidence
    assert evidence['source'] == 'client_prepared'
    assert evidence['prepared_user_agent'] == 'prepared-client'
    assert evidence['device_snapshot_user_agent'] == 'device-snapshot'
    assert evidence['actual_user_agent'] is None
    assert evidence['matches_configured'] is None
    assert evidence['available'] is False


@pytest.mark.parametrize('status', [0, 99, 600])
def test_invalid_forward_status_is_not_a_confirmed_response(monkeypatch, status):
    import requests
    transport = fake_transport(monkeypatch, f'{status}|{{}}')
    with pytest.raises(requests.ConnectionError):
        transport.get('https://example.test/status')


def test_har_keeps_snapshot_separate_and_unknown_protocol(tmp_path):
    recorder = HarRecorder(tmp_path, 'snapshot', override_headers={'User-Agent': 'snapshot'})
    recorder.add(method='POST', url='https://example.test', request_headers={'User-Agent': 'prepared'},
                 request_body='中文', status=201, response_headers={}, response_text='字',
                 response_source='legacy_module_envelope', elapsed_ms=1200)
    entry = json.loads(recorder.path.read_text(encoding='utf-8'))['log']['entries'][0]
    assert entry['request']['headers'] == [{'name': 'User-Agent', 'value': '[REDACTED]'}]
    assert entry['_deviceHeaderSnapshot']['headers'][0]['value'] == '[REDACTED]'
    assert entry['_deviceHeaderSnapshot']['native_request_observed'] is False
    assert entry['request']['httpVersion'] == entry['response']['httpVersion'] == ''
    assert entry['_observation']['http_version_available'] is False
    assert entry['request']['bodySize'] == len('[REDACTED]')
    assert entry['response']['bodySize'] == entry['response']['content']['size'] == len('[REDACTED]')
    assert entry['request']['_originalBodySize'] == 6
    assert entry['response']['_originalBodySize'] == 3
    assert entry['response']['content']['mimeType'] == ''
    assert entry['time'] == entry['timings']['wait'] == 1200
    age = (datetime.now(timezone.utc) - datetime.fromisoformat(entry['startedDateTime'])).total_seconds()
    assert 1.1 <= age < 5


def test_har_text_truncation_records_retained_and_original_utf8_sizes(tmp_path):
    recorder = HarRecorder(tmp_path, 'truncation')
    # 合法JSON先脱敏再截断，保留公开安装ID来验证Unicode字节数。
    text = json.dumps({'device_id': '中' * 20001}, ensure_ascii=False, separators=(',', ':'))
    recorder.add(method='POST', url='https://example.test', request_headers={}, request_body=text,
                 status=200, response_headers={'content-type': 'application/json'},
                 response_text=text, http_version='HTTP/2', response_source='http_client_response')
    entry = recorder.entries[0]
    for side in ('request', 'response'):
        assert entry[side]['bodySize'] == len(text[:20000].encode('utf-8'))
        assert entry[side]['_originalBodySize'] == len(text.encode('utf-8'))
        assert entry[side]['_bodyTruncated'] is True
        assert entry[side]['_redacted'] is True
        assert entry[side]['httpVersion'] == 'HTTP/2'
    assert entry['response']['content']['mimeType'] == 'application/json'


def test_tigon_capture_and_har_describe_prepared_values(monkeypatch, tmp_path):
    transport = fake_transport(monkeypatch)
    records = []
    har = HarRecorder(tmp_path, 'module')
    client = MuseAppClient(context=AppContext('fixture-device', 'fixture-flow'),
                           proxy_url=None, transport='tigon', capture=records.append, har=har)
    client.transport = transport
    client.start()
    record = records[0]
    assert record['http_version'] is None
    assert record['request_observation_source'] == 'client_prepared'
    assert record['response_observation_source'] == 'legacy_module_envelope'
    assert record['response_headers'] == {}
    assert record['response_body_encoding'] == 'module_returned_text_utf8'
    assert json.loads(base64.b64decode(record['request_body_base64']))['device_id'] == 'FIXTURE-DEVICE'
    assert har.entries[0]['request']['httpVersion'] == ''
    assert json.loads(har.entries[0]['response']['content']['text']) == {'access_token': '[REDACTED]'}


def test_har_preserves_forwarded_query_params(monkeypatch, tmp_path):
    transport = fake_transport(monkeypatch, '200|{}')
    client = MuseAppClient(context=AppContext('device', 'flow'), proxy_url=None, transport='tigon')
    client.transport = transport
    client.har = HarRecorder(tmp_path, 'query')
    status, body = client.raw_get('/hatch/activation_statuses', {'device_id': 'query-device'})
    entry = client.har.entries[0]
    assert status == 200
    assert entry['request']['url'].endswith('?device_id=query-device')
    assert entry['request']['queryString'] == [{'name': 'device_id', 'value': 'query-device'}]


def test_schema2_strings_and_old_results_remain_compatible():
    from platforms.muse.app_result import normalize_result
    old = {'registration': 'created', 'persistence': 'saved', 'execution': 'completed',
           'access': {'age_verification': 'required'}}
    result = normalize_result(old)
    for key in ('registration', 'persistence', 'execution'):
        assert result[key] == old[key]
        assert isinstance(result[key], str)
    assert 'diagnostics' not in result
    assert 'runtime_binding' not in result
    assert 'diagnostics' not in old


def test_diagnostics_project_same_access_without_inventing_queries_or_usability():
    from platforms.muse.app_result import normalize_result
    source = {'registration': 'created', 'persistence': 'saved', 'execution': 'completed',
              'diagnostics': {'schema_version': 1},
              'access': {'age_verification': 'not_required', 'vm': 'provisioned',
                         'activation_state': 'FULLY_ACTIVATED', 'next_action': 'none'}}
    result = normalize_result(source)
    diagnostic = result['diagnostics']
    assert diagnostic['schema_version'] == 1
    assert diagnostic['access'] == result['access']
    assert diagnostic['last_check'] is None
    assert diagnostic['last_valid_snapshot'] == []
    assert diagnostic['vm'] == {'allocation': 'provisioned', 'wake': 'unknown', 'connection': 'unknown'}
    assert diagnostic['usability'] == {'state': 'not_tested', 'checked_at': None}
    assert diagnostic['next_action']['executable'] is False
    assert source['diagnostics'] == {'schema_version': 1}
    assert normalize_result(result) == result


def test_failed_last_check_does_not_promote_history_to_current_success():
    from platforms.muse.app_result import normalize_result
    historical = {'path': '/hatch/activation_statuses', 'query_context': 'session',
                  'checked_at': '2026-12-07T00:00:00Z', 'stale': True,
                  'snapshot': {'activation': 'completed'}}
    failed = {'checked_at': '2026-12-08T00:00:00Z', 'endpoints': [
        {'path': '/hatch/activation_statuses', 'query_context': 'session',
         'checked_at': '2026-12-08T00:00:00Z', 'http_status': 401, 'outcome': 'authentication_failed'}]}
    result = normalize_result({'registration': 'created', 'access': {},
        'diagnostics': {'schema_version': 1, 'last_check': failed, 'last_valid_snapshot': [historical]}})
    assert result['diagnostics']['last_check'] == failed
    assert result['diagnostics']['last_valid_snapshot'] == [historical]
    assert result['diagnostics']['access']['activation'] == 'unknown'
    assert result['diagnostics']['usability']['state'] == 'not_tested'


def test_backend_capabilities_publish_optional_diagnostics_contract():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from api.muse import router
    app = FastAPI()
    app.include_router(router)
    response = TestClient(app).get('/muse/status')
    assert response.status_code == 200
    data = response.json()
    assert data['result_schema_version'] == 2
    assert data['diagnostics_schema_version'] == data['runtime_binding_schema_version'] == 1
    assert data['execution_modes'] == ['module_forwarded']
    assert data['transport_observation'] == 'legacy_module_limited'
