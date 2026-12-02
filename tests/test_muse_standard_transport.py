"""真实本地TLS/HTTP2/CONNECT互操作，不访问外网或运行数据库。"""
import ipaddress
import json
import select
import socket
import socketserver
import ssl
import threading
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone

import pytest
import requests
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

from platforms.muse.app_protocol import connection_evidence
from platforms.muse.app_transport import HttpxH2Transport, USER_AGENT


class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


@pytest.fixture
def tls(tmp_path):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'localhost')])
    now = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
        .serial_number(x509.random_serial_number()).not_valid_before(now - timedelta(minutes=1))
        .not_valid_after(now + timedelta(days=1))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName('localhost'),
            x509.IPAddress(ipaddress.ip_address('127.0.0.1'))]), critical=False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .sign(key, hashes.SHA256()))
    pem = tmp_path / 'test-ca.pem'; private = tmp_path / 'test-key.pem'
    pem.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    private.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                         serialization.NoEncryption()))
    context = ssl.create_default_context(cafile=str(pem))
    return str(pem), str(private), context


@contextmanager
def network(tls, protocols=('h2', 'http/1.1'), mode='ok'):
    seen = {'connects': 0, 'requests': []}
    server_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server_ctx.load_cert_chain(tls[0], tls[1]); server_ctx.set_alpn_protocols(list(protocols))

    class Origin(socketserver.BaseRequestHandler):
        def handle(self):
            try:
                with server_ctx.wrap_socket(self.request, server_side=True) as wire:
                    wire.settimeout(3)
                    if wire.selected_alpn_protocol() == 'h2':
                        from h2.config import H2Configuration
                        from h2.connection import H2Connection
                        from h2.events import RequestReceived, StreamEnded
                        conn = H2Connection(config=H2Configuration(client_side=False, header_encoding='utf-8'))
                        conn.initiate_connection(); wire.sendall(conn.data_to_send())
                        while True:
                            data = wire.recv(65536)
                            if not data: break
                            for event in conn.receive_data(data):
                                if isinstance(event, RequestReceived): seen['requests'].append(dict(event.headers))
                                if isinstance(event, StreamEnded):
                                    path = seen['requests'][-1].get(':path', '')
                                    reply = {'ok': True}; status = 201
                                    if mode.startswith('registration'):
                                        if path.endswith('/start'): reply = {'access_token': 'local-token'}
                                        elif path.endswith('/send_otp'): reply = {'flow': 'register', 'has_muse_account': False,
                                            'registration_state': 'otp_sent', 'auth_state': 'local-state'}
                                        elif path.endswith('/confirm_otp'):
                                            reply = {'registration_state': 'proceed_to_completion', 'completion_handle': 'local-handle',
                                                'tos': {'content_version': 'v1'}}; status = 200
                                        elif path.endswith('/register_completion'):
                                            if mode == 'registration_drop': return
                                            if mode == 'registration_rejected':
                                                reply = {'type': 'underageRegistration'}; status = 403
                                            else: reply = {'abra_user_id': 'local-uid', 'abra_access_token': 'local-abra',
                                                'frl_account_id': 'local-fid', 'frl_access_token': 'local-frl'}
                                    conn.send_headers(event.stream_id, [(':status', str(status)), ('content-type', 'application/json')])
                                    conn.send_data(event.stream_id, json.dumps(reply).encode(), end_stream=True)
                            wire.sendall(conn.data_to_send())
                    else:
                        data = b''
                        while b'\r\n\r\n' not in data:
                            chunk = wire.recv(65536)
                            if not chunk: return
                            data += chunk
                        head, body = data.split(b'\r\n\r\n', 1)
                        length = next((int(line.split(b':', 1)[1]) for line in head.split(b'\r\n')[1:]
                                       if line.lower().startswith(b'content-length:')), 0)
                        while len(body) < length:
                            chunk = wire.recv(65536)
                            if not chunk: return
                            body += chunk
                        seen['requests'].append(head.decode())
                        if mode == 'disconnect': return
                        if mode == 'redirect':
                            wire.sendall(b'HTTP/1.1 302 Found\r\nLocation: https://example.invalid/\r\nContent-Length: 2\r\n\r\n{}')
                        else:
                            if mode == 'registration':
                                path = data.split(b' ', 2)[1].decode().split('?')[0]
                                reply = {
                                    '/hatch/auth/start': {'access_token': 'local-token'},
                                    '/hatch/auth/send_otp': {'flow': 'register', 'has_muse_account': False,
                                        'registration_state': 'otp_sent', 'auth_state': 'local-state'},
                                    '/hatch/auth/confirm_otp': {'registration_state': 'proceed_to_completion',
                                        'completion_handle': 'local-handle', 'tos': {'content_version': 'v1'}},
                                    '/hatch/auth/register_completion': {'abra_user_id': 'local-uid',
                                        'abra_access_token': 'local-abra', 'frl_account_id': 'local-fid',
                                        'frl_access_token': 'local-frl'},
                                }.get(path, {'ok': True})
                                body = json.dumps(reply).encode()
                                status = '200 OK' if path.endswith('/confirm_otp') else '201 Created'
                                wire.sendall((f'HTTP/1.1 {status}\r\nContent-Length: {len(body)}\r\nConnection: close\r\n\r\n').encode() + body)
                            else:
                                wire.sendall(b'HTTP/1.1 201 Created\r\nContent-Length: 11\r\n\r\n{"ok":true}')
            except (OSError, ssl.SSLError):
                pass  # 证书拒绝/客户端关闭是测试场景，不产生重试。

    class Proxy(socketserver.BaseRequestHandler):
        def handle(self):
            self.request.settimeout(3)
            data = b''
            while b'\r\n\r\n' not in data:
                chunk = self.request.recv(65536)
                if not chunk: return
                data += chunk
            seen['connects'] += 1
            assert data.startswith(b'CONNECT 127.0.0.1:')
            with socket.create_connection(origin.server_address, timeout=3) as upstream:
                self.request.sendall(b'HTTP/1.1 200 Connection Established\r\n\r\n')
                try:
                    while True:
                        readable, _, _ = select.select([upstream, self.request], [], [], 3)
                        if not readable: return
                        for source in readable:
                            chunk = source.recv(65536)
                            if not chunk: return
                            (upstream if source is self.request else self.request).sendall(chunk)
                except OSError:
                    return

    with Server(('127.0.0.1', 0), Origin) as origin, Server(('127.0.0.1', 0), Proxy) as proxy:
        threads = [threading.Thread(target=s.serve_forever, daemon=True) for s in (origin, proxy)]
        for t in threads: t.start()
        try:
            yield f'https://127.0.0.1:{origin.server_address[1]}/test', {
                'http': f'http://127.0.0.1:{proxy.server_address[1]}',
                'https': f'http://127.0.0.1:{proxy.server_address[1]}'}, seen
        finally:
            origin.shutdown(); proxy.shutdown()
            for t in threads: t.join(timeout=3)


def call(transport, url, proxies):
    return transport.post(url, json={'field': 'value'}, headers={'User-Agent': USER_AGENT},
                          proxies=proxies, stream=True, timeout=(10, 30), allow_redirects=False)


@pytest.mark.parametrize('protocols,expected', [(('h2', 'http/1.1'), 'HTTP/2'), (('http/1.1',), 'HTTP/1.1')])
def test_proxy_tls_negotiation_and_real_request(tls, protocols, expected, monkeypatch):
    monkeypatch.setenv('HTTPS_PROXY', 'http://127.0.0.1:1')
    with network(tls, protocols) as (url, proxies, seen):
        transport = HttpxH2Transport(proxies, ssl_context=tls[2])
        try:
            with call(transport, url, proxies) as response:
                evidence = connection_evidence(response)
                assert evidence['http_version'] == expected
                assert evidence['tls_version'].startswith('TLSv1.')
                assert evidence['alpn'] == ('h2' if expected == 'HTTP/2' else 'http/1.1')
                assert response.json() == {'ok': True}
                assert response.request.headers['user-agent'] == USER_AGENT
                assert json.loads(response.request.body) == {'field': 'value'}
                assert 'exit_ip' not in evidence
        finally: transport.close()
        assert seen['connects'] == 1 and len(seen['requests']) == 1


def test_untrusted_certificate_is_rejected_without_retry(tls):
    with network(tls) as (url, proxies, seen):
        transport = HttpxH2Transport(proxies)
        try:
            with pytest.raises(requests.ConnectionError): call(transport, url, proxies)
        finally: transport.close()
        assert seen['connects'] == 1 and seen['requests'] == []


@pytest.mark.parametrize('mode', ['redirect', 'disconnect'])
def test_redirect_and_ambiguous_failure_never_resend(tls, mode):
    with network(tls, ('http/1.1',), mode) as (url, proxies, seen):
        transport = HttpxH2Transport(proxies, ssl_context=tls[2])
        try:
            if mode == 'redirect':
                with call(transport, url, proxies) as response:
                    assert response.status_code == 302
            else:
                with pytest.raises(requests.ConnectionError): call(transport, url, proxies)
        finally: transport.close()
        assert seen['connects'] == 1 and len(seen['requests']) == 1


def test_proxy_snapshot_change_and_disabled_tls_validation_are_refused(tls):
    context = ssl._create_unverified_context()
    with pytest.raises(ValueError, match='主机名'):
        HttpxH2Transport({'https': 'http://127.0.0.1:1'}, ssl_context=context)
    transport = HttpxH2Transport({'https': 'http://127.0.0.1:1'})
    try:
        with pytest.raises(ValueError, match='快照'):
            call(transport, 'https://example.invalid', {'https': 'http://127.0.0.1:2'})
    finally: transport.close()


@pytest.mark.parametrize('mode', ['registration', 'registration_rejected', 'registration_drop'])
def test_protocol_four_steps_over_real_h2_proxy_and_tls(tls, monkeypatch, mode):
    from platforms.muse import app_protocol
    from core.task_runtime import OfficialResultUnknownError
    from platforms.muse.app_protocol import AppContext, MuseAppClient, MuseAppError
    with network(tls, mode=mode) as (url, proxies, seen):
        transport = HttpxH2Transport(proxies, ssl_context=tls[2])
        monkeypatch.setattr(app_protocol, 'create_transport', lambda *args: transport)
        captured = []
        client = MuseAppClient(proxy_url=proxies['https'], context=AppContext('OWN', 'flow'),
                               transport='httpx_h2', capture=captured.append)
        client.base_url = url.removesuffix('/test')
        try:
            client.start(); client.send_otp('local@example.test', 'JP'); client.confirm_otp('123456')
            profile = dict(first_name='Local', last_name='User', birthday=date(1990, 1, 1), accepted_terms_version='v1')
            if mode == 'registration':
                client.complete(**profile)
                assert client.state == 'credentials_received'
                assert client.profile_validation['submitted_matches_snapshot'] is True
                assert all(r['http_version'] == 'HTTP/2' for r in captured)
            elif mode == 'registration_rejected':
                with pytest.raises(MuseAppError) as error: client.complete(**profile)
                assert error.value.server_type == 'underageRegistration'
                assert client.state == 'failed'
            else:
                with pytest.raises(OfficialResultUnknownError): client.complete(**profile)
                assert client.state == 'completion_unknown'
        finally: client.close()
        assert seen['connects'] == 1 and len(seen['requests']) == 4


@pytest.mark.parametrize('adapter', ['requests', 'httpx_h2'])
def test_ua_four_steps_and_all_status_queries_match_local_receiver(tls, monkeypatch, adapter):
    from platforms.muse import app_protocol
    from platforms.muse.app_protocol import AppContext, MuseAppClient
    from platforms.muse.app_transport import RequestsTransport
    protocols = ('h2',) if adapter == 'httpx_h2' else ('http/1.1',)
    with network(tls, protocols=protocols, mode='registration') as (url, proxies, seen):
        if adapter == 'httpx_h2':
            transport = HttpxH2Transport(proxies, ssl_context=tls[2])
        else:
            transport = RequestsTransport(proxies)
            transport.session.verify = tls[0]
        monkeypatch.setattr(app_protocol, 'create_transport', lambda *args: transport)
        captured = []
        client = MuseAppClient(proxy_url=proxies['https'], context=AppContext('OWN', 'flow'),
                               transport=adapter, capture=captured.append)
        client.base_url = url.removesuffix('/test')
        try:
            client.start(); client.send_otp('local@example.test', 'JP'); client.confirm_otp('123456')
            client.complete(first_name='Local', last_name='User', birthday=date(1990, 1, 1), accepted_terms_version='v1')
            client.read_activation_status()
            client.read_activation_status(with_device_context=True)
            client.read_age_verification_status(); client.read_terms_status(); client.read_profile()
        finally:
            client.close()
        assert len(captured) == len(seen['requests']) == len(client.user_agent_observations) == 9
        for record, received, summary in zip(captured, seen['requests'], client.user_agent_observations):
            if isinstance(received, str):
                received = dict(line.split(': ', 1) for line in received.split('\r\n')[1:])
            wire_headers = {k.lower(): v for k, v in received.items()}
            prepared_headers = {k.lower(): v for k, v in record['request_headers'].items()}
            assert wire_headers['user-agent'] == prepared_headers['user-agent'] == USER_AGENT
            assert record['user_agent_evidence'] == {
                'source': 'explicit', 'adapter': adapter, 'available': True,
                'actual_user_agent': USER_AGENT, 'matches_configured': True}
            assert summary['source'] == 'explicit' and summary['matches_configured'] is True
            assert 'actual_user_agent' not in summary and USER_AGENT not in json.dumps(summary)


@pytest.mark.parametrize('adapter', ['requests', 'httpx_h2'])
def test_library_default_ua_is_identified_at_local_receiver(tls, adapter):
    from platforms.muse.app_transport import RequestsTransport
    with network(tls, protocols=('h2', 'http/1.1')) as (url, proxies, seen):
        if adapter == 'httpx_h2':
            transport = HttpxH2Transport(proxies, ssl_context=tls[2])
        else:
            transport = RequestsTransport(proxies)
            transport.session.verify = tls[0]
        try:
            with transport.get(url, proxies=proxies, stream=True, timeout=(10, 30), allow_redirects=False) as response:
                response.content
                actual = {k.lower(): v for k, v in response.request.headers.items()}['user-agent']
            assert transport.last_user_agent_evidence['source'] == 'library_default'
            assert transport.last_user_agent_evidence['actual_user_agent'] == actual
            assert transport.last_user_agent_evidence['matches_configured'] is True
            received = seen['requests'][0]
            if isinstance(received, str):
                received = dict(line.split(': ', 1) for line in received.split('\r\n')[1:])
            assert {k.lower(): v for k, v in received.items()}['user-agent'] == actual
        finally:
            transport.close()


@pytest.mark.parametrize('adapter', ['requests', 'httpx_h2'])
def test_final_header_override_is_reported_as_mismatch(tls, monkeypatch, adapter):
    from platforms.muse.app_transport import RequestsTransport
    replacement = 'Local-Test-UA-Override'
    with network(tls) as (url, proxies, seen):
        if adapter == 'httpx_h2':
            transport = HttpxH2Transport(proxies, ssl_context=tls[2])
            transport.session.event_hooks['request'] = [lambda req: req.headers.update({'User-Agent': replacement})]
        else:
            transport = RequestsTransport(proxies)
            transport.session.verify = tls[0]
            original_send = transport.session.send
            def send(request, **kwargs):
                request.headers['User-Agent'] = replacement
                return original_send(request, **kwargs)
            monkeypatch.setattr(transport.session, 'send', send)
        try:
            with call(transport, url, proxies) as response:
                response.content
            assert transport.last_user_agent_evidence == {
                'source': 'explicit', 'adapter': adapter, 'available': True,
                'actual_user_agent': replacement, 'matches_configured': False}
            received = seen['requests'][0]
            if isinstance(received, str):
                received = dict(line.split(': ', 1) for line in received.split('\r\n')[1:])
            assert {k.lower(): v for k, v in received.items()}['user-agent'] == replacement
        finally:
            transport.close()


def test_ua_evidence_is_encrypted_and_public_summary_has_no_headers(tls, monkeypatch):
    from platforms.muse import app_protocol
    from platforms.muse.app_protocol import AppContext, MuseAppClient
    from platforms.muse.app_storage import AppJournal, public_attempts
    from core import db
    from core.secret_box import secret_box
    from sqlmodel import Session
    from uuid import uuid4
    task_id = 'local-ua-' + str(uuid4())
    journal = AppJournal(task_id=task_id, email=task_id + '@example.test')
    with network(tls, protocols=('h2',), mode='registration') as (url, proxies, seen):
        transport = HttpxH2Transport(proxies, ssl_context=tls[2])
        monkeypatch.setattr(app_protocol, 'create_transport', lambda *args: transport)
        client = MuseAppClient(proxy_url=proxies['https'], context=AppContext(journal.device_id, journal.waterfall_id),
                               transport='httpx_h2', capture=journal.capture)
        client.base_url = url.removesuffix('/test')
        try:
            client.start()
            journal.save({'user_agent_observations': client.user_agent_observations})
        finally:
            client.close()
    public = public_attempts(task_id)[0]
    assert public['user_agent_observations'][0]['matches_configured'] is True
    assert USER_AGENT not in json.dumps(public)
    assert 'request_headers' not in json.dumps(public)
    from services.account_export import _render_muse_results
    from types import SimpleNamespace
    exported = _render_muse_results([SimpleNamespace(platform='muse', email='local@example.test',
                                                     extra={'muse_result': public})])
    assert json.loads(exported)[0]['muse_result']['user_agent_observations'] == public['user_agent_observations']
    assert USER_AGENT not in exported and 'request_headers' not in exported
    with Session(db.engine) as session:
        row = session.get(db.MuseAttempt, journal.id)
        assert USER_AGENT not in row.evidence_cipher
        private = secret_box.decrypt_json(row.evidence_cipher)[0]
    assert private['user_agent_evidence']['actual_user_agent'] == USER_AGENT
    assert {k.lower(): v for k, v in private['request_headers'].items()}['user-agent'] == USER_AGENT
