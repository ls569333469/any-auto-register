"""P66：只使用隔离数据库、合成凭据及本地假响应。"""
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from unittest.mock import Mock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import SQLModel, Session, create_engine, select

from core.db import OutlookAccountModel as Row
from core import microsoft_mailbox_pool as pool
from core.base_mailbox import create_mailbox, OutlookMailbox, MailboxAccount
from services.mail_reader import config as cfg, limiter
from services.mail_reader.client import MicrosoftReaderClient, ReaderError, credential_line
from services.mail_reader.mailbox import MicrosoftReaderMailbox
from services.mail_imports.microsoft_import_rules import ReaderRowParser, MicrosoftOAuthRowParser
from core.secret_box import SecretBox

GUID = "00000000-0000-4000-8000-000000000066"
TOKEN = "M.synthetic-only"
EMAIL = "p66@example.test"


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    import core.db as db
    import core.config_store as cs
    import services.mail_imports.providers as providers
    import services.mail_reader.importer as importer
    e = create_engine(f"sqlite:///{tmp_path / 'reader.db'}")
    SQLModel.metadata.create_all(e)
    for module in (db, cs, cfg, limiter, providers, importer):
        monkeypatch.setattr(module, "engine", e)
    monkeypatch.setattr(cfg, "secret_box", SecretBox())
    monkeypatch.setenv("CREDENTIAL_ENCRYPTION_KEY_FILE", str(tmp_path / 'key'))
    yield e
    e.dispose()


def seed(e, **kwargs):
    with Session(e) as s:
        row = Row(email=EMAIL, password="actual-password-not-forwarded", client_id=GUID, refresh_token=TOKEN, **kwargs)
        s.add(row)
        s.commit()
        s.refresh(row)
        return row.id


def save_key():
    from api.config import update_config, ConfigUpdate
    return update_config(ConfigUpdate(data={"microsoft_reader_api_key": "reader-synthetic-key"}))


def client():
    return MicrosoftReaderClient(cfg.ReaderConfig(cfg.DEFAULT_URL, "reader-synthetic-key"))


class Response:
    def __init__(self, payload=None, status=200, headers=None, raw=None):
        self.status_code = status
        self.headers = headers or {}
        self.raw_bytes = raw if raw is not None else json.dumps(payload).encode()
    def __enter__(self): return self
    def __exit__(self, *_): return False
    def iter_content(self, _): yield self.raw_bytes


def mock_network(monkeypatch, responses):
    monkeypatch.setattr(limiter, "acquire", lambda *a: True)
    iterator = iter(responses)
    send = Mock(side_effect=lambda *a, **k: next(iterator))
    return send


def test_secret_write_only_atomic_and_clear(isolated):
    from api.config import get_config, update_config, ConfigUpdate
    from core.config_store import config_store
    saved = save_key()
    assert saved["microsoft_reader_api_key_configured"] is True
    raw = cfg.stored()
    assert raw[cfg.CIPHER].startswith("v1:")
    assert "reader-synthetic-key" not in json.dumps(raw)
    public = get_config()
    assert cfg.CIPHER not in public and "microsoft_reader_api_key" not in public
    assert cfg.load_config().key == "reader-synthetic-key"
    revision = public["microsoft_reader_config_revision"]
    update_config(ConfigUpdate(data={"microsoft_reader_api_key": ""}))
    assert cfg.public_config()["microsoft_reader_config_revision"] == revision
    with pytest.raises(Exception):
        update_config(ConfigUpdate(data={"mail_provider": "microsoft_reader", "microsoft_reader_base_url": "http://bad/v1"}))
    assert config_store.get("mail_provider") != "microsoft_reader"
    update_config(ConfigUpdate(data={"microsoft_reader_api_key_clear": True}))
    assert not cfg.public_config()["microsoft_reader_api_key_configured"]


def test_reader_never_uses_env_fallback(isolated, monkeypatch):
    monkeypatch.setenv("MICROSOFT_READER_API_KEY", "do-not-use")
    assert cfg.public_config()["microsoft_reader_api_key_configured"] is False
    with pytest.raises(ValueError): cfg.load_config()


@pytest.mark.parametrize("url", ["https://example.test/api/", "https://example.test/#inbox", "https://u:p@example.test/v1", "https://example.test/v1?q=x"])
def test_url_validation(url):
    with pytest.raises(ValueError): cfg.validate({"microsoft_reader_base_url": url})


def test_explicit_parsers_and_no_password_forwarding():
    a = ReaderRowParser().parse(1, f"{EMAIL}||{TOKEN}|{GUID}")
    b = ReaderRowParser("system_four_dash").parse(2, f"{EMAIL}--------{GUID}----{TOKEN}")
    assert a.refresh_token == b.refresh_token == TOKEN
    assert credential_line(EMAIL, TOKEN, GUID) == f"{EMAIL}||{TOKEN}|{GUID}"
    with pytest.raises(ValueError): ReaderRowParser().parse(1, f"{EMAIL}|pw|{GUID}|{TOKEN}")
    with pytest.raises(ValueError): MicrosoftOAuthRowParser().parse(1, f"{EMAIL}--------{GUID}----{TOKEN}")
    with pytest.raises(ReaderError): credential_line(EMAIL, "not-M-token", GUID)


@pytest.mark.parametrize("status,code", [(401,"reader_key_invalid"),(400,"reader_credential_unsupported"),(502,"reader_upstream_error"),(302,"reader_upstream_error")])
def test_http_error_classification_no_secrets(monkeypatch, status, code):
    c = client(); c.session.post = mock_network(monkeypatch, [Response(status=status)])
    with pytest.raises(ReaderError) as exc: c.request("folder", {"line": "SECRET"}, time.monotonic()+5)
    assert exc.value.code == code
    assert "SECRET" not in str(exc.value) and "reader-synthetic-key" not in str(exc.value)
    kwargs = c.session.post.call_args.kwargs
    assert kwargs["allow_redirects"] is False and c.session.trust_env is False


def test_429_budget_not_extended(monkeypatch):
    c = client(); c.session.post = mock_network(monkeypatch, [Response(status=429,headers={"Retry-After":"60"})])
    with pytest.raises(ReaderError, match="限流"):
        c.request("folder", {}, time.monotonic()+.5)
    assert c.session.post.call_count == 1


def test_503_bounded_retry(monkeypatch):
    c = client(); c.sleep = Mock(); c.session.post = mock_network(monkeypatch, [Response(status=503)]*3)
    with pytest.raises(ReaderError) as exc: c.request("folder", {}, time.monotonic()+10)
    assert exc.value.code == "reader_busy" and c.session.post.call_count == 3


@pytest.mark.parametrize("raw,code", [(b"not-json", "reader_invalid_response"), (b"x"*(2*1024*1024+1), "reader_response_too_large")])
def test_invalid_or_oversize_response(monkeypatch, raw, code):
    c = client(); c.session.post = mock_network(monkeypatch, [Response(raw=raw)])
    with pytest.raises(ReaderError) as exc: c.request("message", {}, time.monotonic()+5)
    assert exc.value.code == code


def test_nested_accounts_and_message_contract(monkeypatch):
    c = client()
    c.request = Mock(return_value={"accounts":[{"email":EMAIL,"success":True,"folder":"inbox","messages":[]}]})
    assert c.initialize("line", EMAIL, time.monotonic()+5) == []
    c.request.return_value = {"accounts":[{"email":EMAIL,"success":False,"error":"SECRET token failed"}]}
    with pytest.raises(ReaderError) as exc: c.initialize("line", EMAIL, time.monotonic()+5)
    assert "SECRET" not in str(exc.value)
    c.request.return_value = {"success":True,"message":{"id":"new","text":"code 123456"}}
    assert c.message("line", "new", time.monotonic()+5)["text"]
    with pytest.raises(ReaderError): c.message("line", "wrong", time.monotonic()+5)
    with pytest.raises(ReaderError): c.messages({"success":True,"messages":None}, "inbox")


def test_pool_contention_and_stale_owner(isolated):
    seed(isolated)
    def attempt(_):
        try: return pool.claim(wanted_type="microsoft_oauth")
        except RuntimeError: return None
    with ThreadPoolExecutor(2) as executor:
        results = list(executor.map(attempt, range(2)))
    winners = [r for r in results if r]
    assert len(winners) == 1
    owner = winners[0]
    with pytest.raises(RuntimeError): pool.remove(EMAIL)
    pool.finish(owner["id"], owner["claim_id"], "available")
    new = pool.claim(wanted_type="microsoft_oauth")
    with pytest.raises(RuntimeError): pool.finish(owner["id"], owner["claim_id"], "available")
    pool.finish(new["id"], new["claim_id"], "used")


def test_reader_and_outlook_share_pool(isolated):
    seed(isolated)
    mailbox = MicrosoftReaderMailbox(cfg.ReaderConfig(cfg.DEFAULT_URL, "key"))
    account = mailbox.get_email()
    assert account.extra["provider"] == "microsoft_reader"
    assert not {"refresh_token", "client_id", "password"} & account.extra.keys()
    with pytest.raises(RuntimeError): OutlookMailbox().get_email()
    mailbox.requeue_account(account)
    old = OutlookMailbox().get_email()
    with pytest.raises(RuntimeError): mailbox.get_email()
    OutlookMailbox().set_account_status(old, "used")


def test_probe_and_fixed_used_preserve_status(isolated):
    ident = seed(isolated, status="used")
    with pool.inspection(ident, reader=True):
        with pytest.raises(RuntimeError): pool.claim(email=EMAIL)
    with Session(isolated) as s:
        row = s.get(Row, ident)
        assert row.status == "used" and row.claim_id is None


def test_legacy_inuse_not_unlocked(isolated):
    ident = seed(isolated, status="in_use")
    with pytest.raises(RuntimeError): pool.claim(email=EMAIL)
    with pytest.raises(RuntimeError): pool.remove(EMAIL)
    with Session(isolated) as s: assert s.get(Row, ident).status == "in_use"


def test_migration_preserves_legacy_inuse(isolated):
    from core.db import _migrate_outlook_accounts_schema
    ident = seed(isolated, status="in_use")
    with isolated.begin() as c:
        c.exec_driver_sql('ALTER TABLE outlook_accounts DROP COLUMN claim_id')
        c.exec_driver_sql('ALTER TABLE outlook_accounts DROP COLUMN claimed_at')
    _migrate_outlook_accounts_schema()
    with Session(isolated) as s:
        row = s.get(Row, ident)
        assert row.status == "in_use" and row.claim_id is None


def test_locked_reader_cannot_be_matched_by_old_outlook_builder(isolated):
    import services.chatgpt_otp_mailbox as otp
    seed(isolated)
    row = pool.claim(wanted_type="microsoft_oauth")
    # 旧匹配器从当前隔离 core.db engine 查找；不能越过 Reader 的占用。
    with pytest.raises(pool.MailboxPoolBusyError):
        otp.resolve_otp_mail_provider(EMAIL, config={})
    pool.finish(row["id"], row["claim_id"], "available")


def test_android_claim_and_otp_do_not_persist_credentials(isolated, monkeypatch, tmp_path, capsys):
    import scripts.muse_mailbox_claim as claim_script
    import scripts.muse_mailbox_otp as otp_script
    import core.base_mailbox as base
    seed(isolated); save_key()
    mailbox = MicrosoftReaderMailbox()
    monkeypatch.setattr(mailbox.client, 'initialize', lambda *a, **k: [])
    monkeypatch.setattr(mailbox.client, 'folder', lambda *a, **k: [])
    monkeypatch.setattr(base, 'create_mailbox', lambda *a, **k: mailbox)
    runtime = tmp_path/'android-runtime'
    monkeypatch.setattr(sys, 'argv', ['claim','--runtime',str(runtime),'--provider','microsoft_reader'])
    claim_script.main()
    claim_text = (runtime/'mailbox-claim.json').read_text(encoding='utf-8')
    public = capsys.readouterr().out
    assert TOKEN not in claim_text+public and GUID not in claim_text+public and 'reader-synthetic-key' not in claim_text+public
    assert 'actual-password-not-forwarded' not in claim_text+public
    monkeypatch.setattr(mailbox, 'wait_for_code', lambda *a, **k: '123456')
    monkeypatch.setattr(sys, 'argv', ['otp','--runtime',str(runtime)])
    otp_script.main()
    assert (runtime/'otp-code.txt').read_text(encoding='utf-8') == '123456'
    assert TOKEN not in (runtime/'otp-fetch.json').read_text(encoding='utf-8')


def test_reader_baseline_failure_releases_without_empty_baseline(isolated):
    seed(isolated)
    mailbox = MicrosoftReaderMailbox(cfg.ReaderConfig(cfg.DEFAULT_URL, "key"))
    a = mailbox.get_email()
    mailbox.client.initialize = Mock(return_value=[])
    mailbox.client.folder = Mock(side_effect=ReaderError("reader_timeout", "fail"))
    with pytest.raises(ReaderError): mailbox.get_registration_message_ids(a)
    with pytest.raises(ReaderError): mailbox.wait_for_code(a, before_ids=set())
    with Session(isolated) as s: assert s.get(Row, int(a.account_id)).status == "available"


def test_mailbox_skips_old_moved_null_and_reads_full_body(isolated):
    seed(isolated)
    mailbox = MicrosoftReaderMailbox(cfg.ReaderConfig(cfg.DEFAULT_URL, "key", ("inbox",)))
    a = mailbox.get_email()
    mailbox.client.initialize = Mock(return_value=[{"id":"old"}])
    ids = mailbox.get_current_ids(a)
    new_date = datetime.now(timezone.utc).isoformat()
    mailbox.client.folder = Mock(return_value=[
        {"id":"old", "date":new_date}, {"id":"null-date", "date":None},
        {"id":"moved", "date":"2020-01-01T00:00:00Z"},
        {"id":"new", "date":new_date, "subject":"Security", "preview":"no keyword in preview"},
    ])
    mailbox.client.message = Mock(return_value={"id":"new", "text":"Your Muse verification code: 123456"})
    assert mailbox.wait_for_code(a, keyword="Muse", before_ids=ids) == "123456"
    assert mailbox.client.message.call_count == 1
    mailbox.set_account_status(a, "used")


def test_baseline_full_window_fails(isolated):
    seed(isolated)
    mailbox = MicrosoftReaderMailbox(cfg.ReaderConfig(cfg.DEFAULT_URL, "key", ("inbox",)))
    account = mailbox.get_email()
    mailbox.client.initialize = Mock(return_value=[{"id":str(i)} for i in range(50)])
    with pytest.raises(ReaderError, match="50"): mailbox.get_current_ids(account)


def test_stop_during_baseline_blocks_reader_request(isolated, monkeypatch):
    from core.task_runtime import StopTaskRequested
    seed(isolated)
    mailbox = MicrosoftReaderMailbox(cfg.ReaderConfig(cfg.DEFAULT_URL, "key"))
    account = mailbox.get_email()
    class Stopped:
        def checkpoint(self, **kwargs): raise StopTaskRequested()
    mailbox._task_control = Stopped()
    send = Mock(side_effect=AssertionError('must not send'))
    monkeypatch.setattr(mailbox.client.session, 'post', send)
    with pytest.raises(StopTaskRequested): mailbox.get_current_ids(account)
    assert not send.called
    with Session(isolated) as s:
        assert s.get(Row,int(account.account_id)).status == 'available'


def test_manual_task_never_loads_reader_key_or_calls_factory(isolated, monkeypatch):
    import api.tasks as tasks
    from core.base_platform import BasePlatform, Account
    from core import shifter
    from uuid import uuid4
    executed = []
    class Platform(BasePlatform):
        def __init__(self, config=None, mailbox=None):
            super().__init__(config); self.mailbox = mailbox
        def register(self, email=None, password=None):
            assert self.mailbox is None
            executed.append(True)
            return Account(platform='muse',email=EMAIL,password='test',extra={})
        def check_valid(self, account): return True
    monkeypatch.setattr('core.registry.get', lambda _: Platform)
    monkeypatch.setattr(tasks, '_apply_task_exit_snapshot', lambda _: {'use_shifter':False,'proxy_url':None,'provider':'manual','ok':True,'safe':{}})
    monkeypatch.setattr(shifter, 'check_connectivity', lambda **kw: {'status':shifter.STATUS_OK,'ip':'192.0.2.1','country':'JP'})
    load = Mock(side_effect=AssertionError('manual mode must not load Reader config'))
    factory = Mock(side_effect=AssertionError('manual mode must not initialize mailbox'))
    monkeypatch.setattr(cfg,'load_config',load)
    monkeypatch.setattr('core.base_mailbox.create_mailbox',factory)
    request = tasks.RegisterTaskRequest(platform='muse',executor_type='protocol',count=1,concurrency=1,
        email=EMAIL,proxy='http://proxy.example.test:8080',register_retry_times=0,
        extra={'mail_provider':'microsoft_reader','muse_otp_mode':'manual'})
    task_id = 'p66-manual-' + str(uuid4())
    tasks._create_task_record(task_id,request,'manual')
    tasks._run_register(task_id,request)
    assert executed and not load.called and not factory.called


def test_probe_revision_and_partial_failure_no_key_return(isolated, monkeypatch):
    from api.mail_imports import router
    ident = seed(isolated)
    save_key()
    app = FastAPI(); app.include_router(router)
    monkeypatch.setattr(MicrosoftReaderClient, "initialize", lambda *a, **k: [])
    monkeypatch.setattr(MicrosoftReaderClient, "folder", Mock(side_effect=ReaderError("reader_key_invalid", "key", 401)))
    with TestClient(app) as http:
        assert http.post('/mail-imports/microsoft-reader/probe',json={"pool_account_id":ident,"expected_config_revision":"stale"}).status_code == 409
        result = http.post('/mail-imports/microsoft-reader/probe',json={"pool_account_id":ident,"expected_config_revision":cfg.load_config().revision})
        assert result.status_code == 200 and result.json()["ok"] is False
        assert result.json()["upstream_status"] == 401
        assert "synthetic-key" not in result.text and TOKEN not in result.text
        assert http.get('/mail-imports/microsoft-reader/candidates').json()["items"][0]["id"] == ident


def test_reader_candidates_match_claim_eligibility(isolated, monkeypatch):
    from api.mail_imports import router
    import core.db as db
    monkeypatch.setattr(db, "engine", isolated)
    good = seed(isolated)
    with Session(isolated) as s:
        for suffix, changes in (
            ("url", {"mailapi_url": "https://example.test/mail"}),
            ("busy", {"status": "in_use"}),
            ("disabled", {"enabled": False}),
            ("invalid", {"refresh_token": "unsupported"}),
        ):
            fields = dict(email=f"{suffix}@example.test", password="", client_id=GUID, refresh_token=TOKEN)
            s.add(Row(**{**fields, **changes}))
        s.commit()
    app = FastAPI(); app.include_router(router)
    with TestClient(app) as http:
        items = http.get('/mail-imports/microsoft-reader/candidates').json()['items']
        assert [item['id'] for item in items] == [good]
        for item in items:
            with pool.inspection(item['id'], reader=True) as owned:
                assert owned['email'] == item['email']


def test_reader_import_duplicate_before_network_and_provider_binding(isolated, monkeypatch):
    from services.mail_imports.providers import MicrosoftMailImportStrategy
    from services.mail_imports.schemas import MailImportExecuteRequest
    from core.config_store import config_store
    save_key()
    init = Mock(return_value=[])
    monkeypatch.setattr(MicrosoftReaderClient, "initialize", init)
    strategy = MicrosoftMailImportStrategy()
    request = MailImportExecuteRequest(type="microsoft", service_provider="microsoft_reader", content=f"{EMAIL}||{TOKEN}|{GUID}")
    result = strategy.execute(request)
    assert result.summary.success == 1 and result.meta["service_provider"] == "microsoft_reader"
    assert config_store.get("mail_provider") == "microsoft_reader"
    assert strategy.execute(request).summary.failed == 1 and init.call_count == 1


def test_shared_key_budget_across_clients(isolated):
    deadline = time.monotonic()+3
    for _ in range(30): assert limiter.acquire(cfg.DEFAULT_URL, "key1", "accounts", deadline, lambda: None, lambda _: None)
    assert not limiter.acquire(cfg.DEFAULT_URL, "key2", "accounts", time.monotonic()+.001, lambda: None, lambda _: None)


def test_two_processes_share_claim(isolated):
    seed(isolated)
    script = '''import os,sys
os.environ['DATABASE_URL']=sys.argv[1]
from core.microsoft_mailbox_pool import claim
try:
 claim(wanted_type='microsoft_oauth')
 print('claimed')
except RuntimeError:
 print('busy')
'''
    commands = [subprocess.Popen([sys.executable, '-c', script, str(isolated.url)], stdout=subprocess.PIPE, stderr=subprocess.PIPE) for _ in range(2)]
    results = [p.communicate(timeout=15) for p in commands]
    assert all(p.returncode == 0 for p in commands)
    assert sorted(out.strip() for out, _ in results) == [b'busy', b'claimed']


def test_real_https_serialization_and_certificate_validation(isolated, tmp_path):
    import ssl
    import threading
    from datetime import timedelta
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from cryptography import x509
    from cryptography.x509.oid import NameOID
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'localhost')])
    now = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
        .serial_number(x509.random_serial_number()).not_valid_before(now-timedelta(minutes=1))
        .not_valid_after(now+timedelta(days=1)).add_extension(x509.SubjectAlternativeName([x509.DNSName('localhost')]), critical=False)
        .add_extension(x509.BasicConstraints(ca=True,path_length=None),critical=True).sign(key, hashes.SHA256()))
    cert_path, key_path = tmp_path/'tls.crt', tmp_path/'tls.key'
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key_path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    received = []
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            received.append((self.path, self.headers.get('Authorization'), json.loads(self.rfile.read(int(self.headers['Content-Length'])))))
            body = json.dumps({'accounts':[{'email': EMAIL,'success':True,'folder':'inbox','messages':[]}]}).encode()
            self.send_response(200); self.send_header('Content-Type','application/json'); self.send_header('Content-Length', str(len(body))); self.end_headers(); self.wfile.write(body)
        def log_message(self, *_): pass
    http = ThreadingHTTPServer(('127.0.0.1',0), Handler)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); ctx.load_cert_chain(str(cert_path),str(key_path))
    http.socket = ctx.wrap_socket(http.socket, server_side=True)
    thread = threading.Thread(target=http.serve_forever, daemon=True); thread.start()
    c = MicrosoftReaderClient(cfg.ReaderConfig(f'https://localhost:{http.server_port}/v1', 'reader-synthetic-key'))
    line = credential_line(EMAIL,TOKEN,GUID)
    try:
        with pytest.raises(ReaderError) as exc: c.initialize(line, EMAIL, time.monotonic()+5)
        assert exc.value.code == 'reader_unreachable' and not received
        c.session.verify = str(cert_path)
        assert c.initialize(line, EMAIL, time.monotonic()+5) == []
        assert received == [('/v1/accounts','Bearer reader-synthetic-key', {'lines':[line],'folder':'inbox','limit':50})]
    finally:
        c.close(); http.shutdown(); http.server_close(); thread.join(5)


def test_real_settings_ui_save_reload_import_probe(isolated, monkeypatch, tmp_path):
    """真实构建页面→真实本地 API→隔离数据库；第三方响应使用合成数据。"""
    import socket
    import threading
    import uvicorn
    from fastapi.responses import FileResponse
    from fastapi.staticfiles import StaticFiles
    from pathlib import Path
    from playwright.sync_api import sync_playwright, expect
    from api.config import router as config_router
    from api.mail_imports import router as import_router
    from core.config_store import config_store
    config_store.set("outlook_backend", "imap")
    monkeypatch.setattr(MicrosoftReaderClient, "initialize", lambda *a, **k: [])
    monkeypatch.setattr(MicrosoftReaderClient, "folder", lambda *a, **k: [])
    app = FastAPI()
    app.include_router(config_router, prefix="/api")
    app.include_router(import_router, prefix="/api")
    @app.get('/api/auth/status')
    def auth(): return {"has_password": False}
    @app.get('/api/platforms')
    def platforms(): return []
    static = Path(os.environ.get('P66_UI_STATIC', str(Path(__file__).resolve().parents[1] / 'static')))
    app.mount('/assets', StaticFiles(directory=static / 'assets'), name='assets')
    @app.get('/{path:path}')
    def index(path: str): return FileResponse(static / 'index.html')
    sock = socket.socket(); sock.bind(('127.0.0.1', 0))
    server = uvicorn.Server(uvicorn.Config(app, log_level='error', lifespan='off'))
    thread = threading.Thread(target=lambda: server.run(sockets=[sock]), daemon=True)
    thread.start()
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width":1600,"height":1100})
            page.set_default_timeout(10000)
            page.on('pageerror', lambda error: print('UI ERROR:', error))
            page.goto(f'http://127.0.0.1:{sock.getsockname()[1]}/settings')
            page.wait_for_timeout(1000)
            (tmp_path/'initial-ui.txt').write_text(page.locator('body').inner_text(), encoding='utf-8')
            page.screenshot(path=str(tmp_path/'initial-ui.png'))
            page.get_by_role('tab').filter(has_text='邮箱服务').click()
            page.locator('.ant-select:has(#mail_provider) .ant-select-selector').click()
            page.locator('#mail_provider').fill('Reader')
            page.get_by_title('Microsoft Reader（Outlook/Hotmail 收件工具）', exact=True).click()
            expect(page.get_by_text('Microsoft Reader（第三方收件工具）', exact=True)).to_be_visible()
            page.locator('#microsoft_reader_api_key').fill('reader-synthetic-key')
            page.get_by_role('button').filter(has_text='保存配置').first.click()
            expect(page.get_by_text('API Key（已配置）', exact=True)).to_be_visible()
            expect(page.locator('#microsoft_reader_api_key')).to_have_value('')
            page.reload()
            page.get_by_role('tab').filter(has_text='邮箱服务').click()
            expect(page.get_by_text('API Key（已配置）', exact=True)).to_be_visible()
            textarea = page.locator('textarea:visible').first
            textarea.fill(f'{EMAIL}||{TOKEN}|{GUID}')
            page.get_by_role('button', name='确认导入', exact=True).click()
            expect(textarea).to_have_value('')
            expect(page.get_by_text(EMAIL, exact=True)).to_be_visible()
            page.get_by_role('combobox', name='Reader 测试邮箱').click()
            page.get_by_title(EMAIL, exact=True).click()
            def slow_initialize(*a, **k):
                time.sleep(.3)
                return []
            monkeypatch.setattr(MicrosoftReaderClient, 'initialize', slow_initialize)
            with page.expect_response(lambda response: response.url.endswith('/microsoft-reader/probe')) as probe_response:
                page.get_by_role('button', name='测试收件连接', exact=True).click()
                expect(page.get_by_role('button').filter(has_text='测试收件连接')).to_have_class(__import__('re').compile('.*ant-btn-loading.*'))
            assert probe_response.value.status == 200, probe_response.value.text()
            assert probe_response.value.json()['ok'], probe_response.value.text()
            expect(page.get_by_text('测试通过', exact=False)).to_be_visible()
            monkeypatch.setattr(MicrosoftReaderClient, 'folder', Mock(side_effect=ReaderError('reader_key_invalid','bad key',401)))
            page.get_by_role('button', name='测试收件连接', exact=True).click()
            expect(page.get_by_text('测试失败', exact=False)).to_be_visible()
            assert '/settings' in page.url
            page.locator('#microsoft_reader_base_url').fill('https://changed.example.test/v1')
            expect(page.get_by_role('button', name='测试收件连接', exact=True)).to_be_disabled()
            expect(page.get_by_text('测试通过', exact=False)).not_to_be_visible()
            page.screenshot(path=str(tmp_path/'reader-settings.png'), full_page=True)
            assert config_store.get('mail_provider') == 'microsoft_reader'
            assert config_store.get('outlook_backend') == 'imap'
            # A pending test belongs to the saved configuration and selected mailbox.
            # Editing configuration while it runs must not resurrect its old success.
            page.locator('#microsoft_reader_base_url').fill(cfg.DEFAULT_URL)
            page.get_by_role('button').filter(has_text='保存配置').first.click()
            expect(page.get_by_role('button', name='测试收件连接', exact=True)).to_be_enabled()
            entered, release = threading.Event(), threading.Event()
            def pending_initialize(*a, **k):
                entered.set()
                assert release.wait(5)
                return []
            monkeypatch.setattr(MicrosoftReaderClient, 'initialize', pending_initialize)
            monkeypatch.setattr(MicrosoftReaderClient, 'folder', lambda *a, **k: [])
            with page.expect_response(lambda response: response.url.endswith('/microsoft-reader/probe')) as pending:
                page.get_by_role('button', name='测试收件连接', exact=True).click()
                assert entered.wait(3)
                page.locator('#microsoft_reader_base_url').fill('https://changed.example.test/v1')
                release.set()
            assert pending.value.json()['ok'] is True
            expect(page.get_by_role('button', name='测试收件连接', exact=True)).not_to_have_class(__import__('re').compile('.*ant-btn-loading.*'))
            expect(page.get_by_text('测试通过', exact=False)).not_to_be_visible()
            expect(page.get_by_role('button', name='测试收件连接', exact=True)).to_be_disabled()
            browser.close()
    finally:
        server.should_exit = True
        thread.join(5)
        sock.close()
