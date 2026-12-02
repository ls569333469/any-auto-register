"""注册凭证与准入维度解耦；使用已归档真实快照，不请求官网。"""
import json
from pathlib import Path

import pytest

from platforms.muse.account_status import (
    CREDENTIAL_FIELDS, classify_admission_status, classify_completion_response, classify_page_observation,
    classify_age_verification_status,
)


def test_actual_completion_field_set_cannot_prove_access():
    evidence = json.loads((Path(__file__).parents[1] / 'docs/evidence/muse-app-client-live-20261202T035000Z.json').read_text(encoding='utf-8'))
    event = evidence['events'][-1]
    # 脱敏事件中仅有字段名；用占位字符串代表已确认存在的凭证。
    data = {key: 'placeholder' for key in event['response_field_names']}
    result = classify_completion_response(data, http_status=event['http_status'])
    assert result['registration'] == 'created'
    assert result['credentials'] == 'received'
    assert result['refresh_token_present'] is True
    assert result['access']['age_verification'] == 'unknown'
    assert result['access']['waitlist'] == 'unknown'
    assert result['access']['activation'] == 'unknown'
    assert result['access']['chat'] == 'unknown'
    assert 'placeholder' not in json.dumps(result)


def test_real_ssr_waitlist_and_age_gate_coexist():
    evidence = json.loads((Path(__file__).parents[1] / 'docs/evidence/muse-registration-admission-findings-2026-12-01.json').read_text(encoding='utf-8'))
    result = classify_admission_status(evidence['status'])
    assert result['waitlist'] == 'joined'
    assert result['age_verification'] == 'required'
    assert result['geo_access'] == 'not_geo_gated'
    assert result['activation'] == 'incomplete'
    assert result['hatch_access'] == 'granted'
    assert result['vm'] == 'not_provisioned'
    assert result['terms'] == 'not_accepted'
    assert result['chat'] == 'unknown'


@pytest.mark.parametrize('value', [None, '', 'new_server_value', False, [], {}])
def test_unknown_age_values_do_not_become_passed(value):
    assert classify_admission_status({'ccvStatus': value})['age_verification'] == 'unknown'


@pytest.mark.parametrize('value', ['false', 'true', 0, 1, None])
def test_only_real_booleans_are_accepted(value):
    result = classify_admission_status({'isGeoGated':value, 'hasCompletedActivation':value})
    assert result['geo_access'] == result['activation'] == 'unknown'


def test_available_false_does_not_negate_joined_waitlist():
    assert classify_admission_status({'waitlistStatus':'waitlisted', 'waitlistAvailable':False})['waitlist'] == 'joined'


def test_screenshot_invitation_and_joined_are_distinct():
    assert classify_page_observation('waitlist_invitation')['waitlist'] == 'invited_to_join'
    assert classify_page_observation('waitlist_joined')['waitlist'] == 'joined'
    result = classify_page_observation('age_verification_required')
    assert result['age_verification'] == 'required'
    assert result['activation'] == 'unknown'
    assert result['source'] == 'page_observation'
    assert result['observed_at'] is None


def test_activation_and_vm_are_not_chat_test():
    result = classify_admission_status({'hasCompletedActivation':True,'hasProvisionedVm':True,'hasHatchAccess':True})
    assert result['activation'] == 'completed'
    assert result['chat'] == 'unknown'


def test_independent_snapshots_never_merge_other_session_or_account():
    old = classify_admission_status({'waitlistStatus':'waitlisted'}, context={'account_ref':'old','egress_ip':'192.0.2.1'})
    current = classify_page_observation('age_verification_required', context={'account_ref':'new','egress_ip':'192.0.2.2','proxy_url':'secret'})
    assert old['waitlist'] == 'joined'
    assert current['waitlist'] == 'unknown'
    assert current['context']['account_ref'] == 'new'
    assert 'proxy_url' not in current['context']


def test_missing_credential_and_http_error_do_not_confirm_creation():
    creds = dict.fromkeys(CREDENTIAL_FIELDS, 'secret')
    assert classify_completion_response(creds,http_status=403)['registration'] == 'unknown'
    creds['abra_access_token'] = ' '
    assert classify_completion_response(creds,http_status=201)['registration'] == 'unknown'


def test_required_blocked_and_not_required_are_distinct():
    assert classify_admission_status({'ccvStatus':'blocked'})['age_verification'] == 'blocked'
    assert classify_admission_status({'ccvStatus':'not_required'})['age_verification'] == 'not_required'


@pytest.mark.parametrize('state,expected', [('REQUIRED','required'), ('CONFIRMED','confirmed'),
    ('PENDING','pending'), ('NOT_REQUIRED','not_required'), ('FAILED_RETRYABLE','failed_retryable'),
    ('FAILED_FINAL','failed_final'), ('NOT_SUPPORTED','not_supported'), ('new_value','unknown')])
def test_native_age_states_are_not_confused_with_web_ccv(state, expected):
    result = classify_age_verification_status({'state':state,'methods':['SELFIE','ID','future'], 'retries_left':2})
    assert result['age_verification'] == expected
    assert result['age_methods'] == ['SELFIE','ID']
    assert result['age_retries_left'] == 2
    assert result['chat'] == 'unknown'
    assert classify_admission_status({'ccvStatus':state})['age_verification'] == 'unknown'
