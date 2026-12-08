"""P72证明来源门槛：不联系设备或官网，不用模板解除运行时要求。"""
from platforms.muse import advance, attestation_local
from platforms.muse.evidence_redaction import public_projection


def test_vm_proof_handoff_never_requests_challenge_or_resubmits(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError('不得发challenge/lease或生成本地证明')
    monkeypatch.setattr(advance, '_call', forbidden)
    monkeypatch.setattr(attestation_local, 'build', forbidden)
    original = {'vm_lease_attestation_requested': True, 'private': 'server-material'}
    code, body = advance._lease_with_attestation({}, 'device', original)
    assert code == -1 and body['need_manual'] is True
    assert body['type'] == 'device_attestation_unavailable'
    assert 'private' not in body
    assert original['private'] == 'server-material'


def test_public_projection_preserves_honest_capability_only():
    context = {'attestation_mode': 'local', 'attestation_available': False,
               'attestation_provenance': 'local_template',
               'supported_interactions': ['otp', 'terms'], 'proof': 'secret'}
    result = public_projection({'client_context': context})['client_context']
    assert result['attestation_available'] is False
    assert result['attestation_provenance'] == 'local_template'
    assert result['supported_interactions'] == ['otp', 'terms']
    assert 'proof' not in result


def test_advance_default_has_no_implicit_action_grant(monkeypatch, muse_bound_runtime):
    from types import SimpleNamespace
    from platforms.muse import app_storage, runtime_binding, action_contract
    row = SimpleNamespace(email='offline@example.test')
    class LocalSession:
        def __init__(self, *args): pass
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def get(self, *args): return row
    monkeypatch.setattr(advance, 'Session', LocalSession)
    monkeypatch.setattr(app_storage, 'recoverable_credentials', lambda row: {'abra_access_token': 'private'})
    monkeypatch.setattr(app_storage, 'private_result', lambda row: {})
    monkeypatch.setattr(runtime_binding, 'current_binding', lambda: muse_bound_runtime)
    monkeypatch.setattr(runtime_binding, 'request_headers', lambda token: {})
    monkeypatch.setattr(advance.live_state, 'refresh_account', lambda attempt: {'state': 'VM_PROVISIONING'})
    grants = []
    def plan(attempt_id, **kwargs):
        grants.append(kwargs['allowed_actions'])
        return {'steps': []}
    monkeypatch.setattr(action_contract, 'execute_plan', plan)
    result = advance.advance.__wrapped__('offline-attempt')
    assert grants == [()] and result['steps'] == []
