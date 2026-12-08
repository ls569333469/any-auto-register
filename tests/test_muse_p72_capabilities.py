"""能力摘要是代码配置，不把未执行的设备检查宣称为通过。"""
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.muse import router
from platforms.muse import app_registration_engine as registration
from platforms.muse import runtime_binding, app_transport


@pytest.mark.parametrize('enabled', [False, True])
def test_status_describes_code_capabilities_without_reading_device(monkeypatch, enabled):
    monkeypatch.setattr(registration, 'protocol_enabled', lambda: enabled)
    monkeypatch.setattr(runtime_binding, 'collect_binding', lambda *a: pytest.fail('status cannot probe device'))
    monkeypatch.setattr(runtime_binding, '_read', lambda *a: pytest.fail('status cannot call ADB'))
    monkeypatch.setattr(app_transport.TigonTransport, '_call', lambda *a: pytest.fail('status cannot call module'))
    app = FastAPI()
    app.include_router(router)
    result = TestClient(app).get('/muse/status')
    assert result.status_code == 200
    data = result.json()
    assert data['app_protocol_enabled'] is enabled
    assert data['result_schema_version'] == 2
    assert data['native_tigon'] is data['android_runtime_integrations'] is None
    caps = data['capabilities']
    assert caps['schema_version'] == 1 and caps['source'] == 'code_configuration'
    assert caps['device_checked'] is False
    assert caps['runtime_binding_required'] is True
    assert caps['supported_interactions'] == ['otp', 'terms']
    assert caps['manual_takeover'] is True  # Local controller exists; device_checked remains false.
    for key in ('official_attestation', 'vm_wake', 'restart_auth_resume',
                'automatic_runtime_start', 'final_network_observation',
                'windows_proxy_controls_muse'):
        assert caps[key] is False
    assert caps['send_otp_region'] == 'explicit_task_or_omitted'
    assert caps['completion_region'] == 'omitted_app_email_branch'
