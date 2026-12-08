"""P72-12公开边界回归：只用临时DB/假数据，不操作真实设备。"""
from copy import deepcopy
import json
from uuid import uuid4

from sqlmodel import Session

from core import db
from platforms.muse.app_storage import AppJournal, private_result
from platforms.muse.evidence_redaction import public_projection, redact_url


def sensitive_result():
    return {
        'schema_version': 2, 'registration': 'created', 'device_id': 'installation',
        'unknown_field': 'private-top',
        'access': {'age_verification': 'required', 'unknown_server_object': {'secret': 'private-access'}},
        'client_context': {'transport': 'tigon', 'user_agent_source': 'device_snapshot',
                           'user_agent': 'private-ua', 'unknown': 'private-context'},
        'access_observations': [{'path': '/hatch/activation_statuses', 'http_status': 200,
            'snapshot': {'age_verification': 'required', 'unknown': 'private-observation'},
            'connection': {'available': False, 'headers': {'hidden': 'private-connection'}}}],
        'diagnostics': {'schema_version': 1, 'last_check': {'checked_at': '2026-12-08T00:00:00Z',
            'endpoints': [{'path': '/hatch/activation_statuses', 'http_status': 401,
                          'outcome': 'authentication_failed', 'detail': 'private-last-check'}]},
            'last_valid_snapshot': [{'path': '/hatch/activation_statuses', 'stale': True,
                                    'snapshot': {'activation': 'completed', 'unknown': 'private-history'}}]},
        'activation_snapshot': {'has_hatch_access': False, 'waitlist_available': True,
            'retos': {'handle': 'private-retos'}, 'unknown': 'private-activation'},
    }


def test_nested_allowlist_preserves_contract_and_omits_unknowns():
    original = sensitive_result()
    untouched = deepcopy(original)
    output = public_projection(original)
    assert 'private-' not in json.dumps(output)
    assert output['device_id'] == 'installation'
    assert output['access']['age_verification'] == 'required'
    assert output['client_context']['user_agent_source'] == 'device_snapshot'
    assert output['diagnostics']['last_check']['endpoints'][0]['http_status'] == 401
    assert output['diagnostics']['last_valid_snapshot'][0]['snapshot'] == {'activation': 'completed'}
    assert output['activation_snapshot']['retos'] is not None
    assert output == public_projection(output)
    assert original == untouched


def test_hidden_nested_fields_remain_private_and_new_state_wins():
    journal = AppJournal(task_id='boundary', email=f'{uuid4()}@example.test')
    original = sensitive_result()
    journal.save(original)
    with Session(db.engine) as session:
        row = session.get(db.MuseAttempt, journal.id)
        assert 'private-' not in row.public_json
        public = json.loads(row.public_json)
        public['access']['age_verification'] = 'not_required'
        row.public_json = json.dumps(public)
        session.add(row)
        session.commit()
        restored = private_result(row)
    assert restored['unknown_field'] == 'private-top'
    assert restored['access']['unknown_server_object']['secret'] == 'private-access'
    assert restored['access']['age_verification'] == 'not_required'
    assert restored['client_context']['user_agent'] == 'private-ua'


def test_muse_export_applies_nested_allowlist_without_altering_other_exports():
    from services.account_export import render_accounts
    account = db.AccountModel(platform='muse', email='owned@example.test', password='')
    account.set_extra({'muse_result': sensitive_result()})
    before = account.extra_json
    content = render_accounts([account], 'muse_result_json')
    assert 'private-' not in content
    result = json.loads(content)[0]['muse_result']
    assert result['device_id'] == 'installation'
    assert result['access_observations'][0]['snapshot']['age_verification'] == 'required'
    assert account.extra_json == before
    account.platform = 'chatgpt'
    account.token = 'intentional-export-token'
    assert 'intentional-export-token' in render_accounts([account], 'json')


def test_task_meta_and_error_details_use_same_projection():
    from api.tasks import _public_snapshot
    snapshot = {'id': 'boundary-task', 'platform': 'muse', 'status': 'failed',
                'meta': {'muse_result': sensitive_result(), 'unrelated': 'keep'},
                'errors': [{'detail': {'muse_result': sensitive_result()}}]}
    before = deepcopy(snapshot)
    result = _public_snapshot(snapshot)
    assert 'private-' not in json.dumps(result)
    assert result['meta']['unrelated'] == 'keep'
    assert result['errors'][0]['detail']['muse_result']['device_id'] == 'installation'
    assert snapshot == before


def test_short_and_encoded_unknown_url_paths_are_hidden():
    for path in ('/s3cr3t', '/hatch/auth/s3cr3t', '/%73%33cr3t'):
        output = redact_url('https://example.test' + path + '?auth=s3cr3t')
        assert 's3cr3t' not in output
        assert '%73%33cr3t' not in output
    assert redact_url('https://example.test/hatch/activation_statuses?device_id=install').endswith(
        '/hatch/activation_statuses?device_id=install')
