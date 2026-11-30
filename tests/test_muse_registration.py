from unittest.mock import patch
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import Session, select
from api import tasks
from core.registry import load_all
from core.plugin_catalog import load_catalog
from core.base_platform import Account, AccountStatus
from core.db import AccountModel, engine
from core.task_runtime import NonRetryableRegisterError
from platforms.muse.registration_engine import validate_profile

PROFILE = {'muse_first_name':'Haruto','muse_last_name':'Tanaka','muse_birthdate':'1990-01-01','muse_accept_terms':True}

@pytest.mark.parametrize('accepted', [False, 'true', None])
def test_terms_require_explicit_confirmation(accepted):
    with pytest.raises(NonRetryableRegisterError):
        validate_profile({**PROFILE,'muse_accept_terms':accepted})

@pytest.mark.parametrize('failure', [False, True])
def test_muse_uses_real_task_lifecycle_and_persistence(failure):
    load_all()
    load_catalog()
    app=FastAPI()
    app.include_router(tasks.router, prefix='/api')
    email=f'muse-lifecycle-{failure}@example.test'
    result=Account(platform='muse',email=email,password='',status=AccountStatus.WAITLISTED)
    with patch('core.shifter.prepare_task_exit', return_value={'ok':True,'provider':'manual','use_shifter':False,'proxy_url':None,'safe':{}}), patch('core.base_mailbox.create_mailbox'), patch('core.proxy_pool.proxy_pool.get_next', return_value=None), patch('platforms.muse.registration_engine.MuseRegistrationEngine.run', side_effect=NonRetryableRegisterError('Muse register-completion HTTP 403') if failure else None, return_value=result) as run, patch('api.tasks._auto_upload_integrations') as upload:
        response=TestClient(app).post('/api/tasks/register',json={'platform':'muse','executor_type':'headed','extra':PROFILE,'register_retry_times':2})
        assert response.status_code==200
        task_id=response.json()['task_id']
        snapshot=TestClient(app).get(f'/api/tasks/{task_id}').json()
        assert snapshot['status']=='done'
        assert snapshot['success']==(0 if failure else 1)
        assert run.call_count==1
        assert upload.call_count==(0 if failure else 1)
    with Session(engine) as session:
        saved=session.exec(select(AccountModel).where(AccountModel.email==email)).first()
        assert (saved is None) if failure else saved.status=='waitlisted'
    assert tasks._get_persisted_task(task_id)['success']==snapshot['success']
