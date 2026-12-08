"""P72 selected-refresh feedback; temporary DB, fake status responses only."""
import pytest
from platforms.muse import live_state
from test_muse_selected_refresh import selected_accounts

@pytest.mark.parametrize('status,outcome', [(401,'authentication_failed'), (429,'rate_limited'), (None,'transport_failed')])
def test_failed_endpoint_visible_and_private_fields_filtered(selected_accounts,monkeypatch,status,outcome):
    ids,_=selected_accounts
    monkeypatch.setattr(live_state,'refresh_account',lambda _: {
        'state':'QUERY_FAILED','account_sync':'updated',
        'diagnostics':{'schema_version':1,'last_check':{'checked_at':'2026-12-08T00:00:00Z',
            'endpoints':[{'path':'/hatch/activation_statuses','query_context':'session',
                'http_status':status,'outcome':outcome,'raw_token':'secret-not-public'}]}}})
    detail=live_state.refresh_selected([ids[0]])['details'][0]
    assert detail['outcome']=='failed'
    assert '/hatch/activation_statuses [session]' in detail['error']
    assert outcome in detail['error']
    assert ('HTTP '+str(status) in detail['error']) if status else ('HTTP' not in detail['error'])
    assert 'secret-not-public' not in str(detail)
    assert detail['duration_ms']>=0


def test_binding_error_not_replaced_by_endpoint_error(selected_accounts,monkeypatch):
    ids,_=selected_accounts
    monkeypatch.setattr(live_state,'refresh_account',lambda _: {'error':'identity_changed','ok':False})
    detail=live_state.refresh_selected([ids[0]])['details'][0]
    assert '安装身份已变化' in detail['error']
    assert detail['endpoints']==[]
    assert detail['duration_ms']>=0


def test_skipped_has_duration_without_queries(selected_accounts):
    ids,calls=selected_accounts
    detail=live_state.refresh_selected([ids[2]])['details'][0]
    assert detail['outcome']=='skipped'
    assert detail['duration_ms']>=0
    assert calls==[]
