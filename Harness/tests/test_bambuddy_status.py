"""Read-only status diagnostics. No printer, network or send operation."""
import time
from pathlib import Path

from fastapi.testclient import TestClient
import httpx
import pytest

from printlab import bambuddy, cli, core, monitor
from printlab.api import app
from test_prepared import ready, reg, setup
from test_queue_sender import queue_setup
from test_workflow import ready as idle


@pytest.fixture
def desk(tmp_path, monkeypatch):
    monkeypatch.setattr(core, 'ROOT', tmp_path)
    monkeypatch.setenv('PRINTLAB_STUDIO_PORT', '8018')
    core.write_json(tmp_path / 'Runtime/config.json', {'printer_id': 7, 'bambuddy_url': 'http://fixture.invalid'})
    private = tmp_path / 'Runtime/private/bambuddy.json'
    core.write_json(private, {'read_api_key': 'fixture-read', 'write_api_key': ''})
    live = idle()
    calls = []

    def respond(request):
        assert request.method == 'GET'
        assert request.headers['X-API-Key'] == 'fixture-read'
        calls.append(request.url.path)
        if request.url.path == '/api/v1/printers/7/status':
            return httpx.Response(live.get('code', 200), json=live)
        if request.url.path == '/api/v1/printers/7':
            return httpx.Response(200, json={'id': 7, 'model': 'P2S'})
        return httpx.Response(200, json=[])

    client = httpx.Client
    monkeypatch.setattr(httpx, 'Client', lambda **kw: client(transport=httpx.MockTransport(respond), **kw))
    return TestClient(app, base_url='http://127.0.0.1:8018'), live, private, calls


def deny_private_read(monkeypatch, private):
    read = Path.read_text

    def deny(path, *args, **kwargs):
        if path == private:
            raise PermissionError('private detail', str(path))
        return read(path, *args, **kwargs)

    monkeypatch.setattr(Path, 'read_text', deny)


@pytest.mark.parametrize('metadata_hidden', [False, True])
def test_private_read_denial_stays_local_and_recovers(desk, monkeypatch, capsys, metadata_hidden):
    api, _, private, calls = desk
    with monkeypatch.context() as patch:
        deny_private_read(patch, private)
        if metadata_hidden:  # Path.exists() returns False for denied metadata on Python 3.14.
            exists = Path.exists
            patch.setattr(Path, 'exists', lambda path: False if path == private else exists(path))
        for route in ('device', 'overview', 'onboarding', 'monitor'):
            response = api.get('/api/' + route)
            assert response.status_code == 200
            assert not any(s in response.text for s in ('private detail', 'fixture-read', 'bambuddy.json'))
            row = response.json()
            if route == 'monitor':
                assert row['state'] == 'UNAVAILABLE' and not row['fresh'] and not row['ticket']
                assert '账户' in row['message']
            if route in ('device', 'overview'):
                device = row.get('device', row)
                assert device['state'] == 'offline' and '账户' in device['message']
            if route == 'overview':
                assert row['inventory']['state'] == 'unavailable'
        for read in (bambuddy.device, bambuddy.inventory):
            with pytest.raises(bambuddy.PrivateConfigDenied):
                read()
        for command in (['status'], ['materials'], ['onboarding', 'status', '--refresh'], ['onboarding', 'discover']):
            assert cli.main(command) == 2
            err = capsys.readouterr().err
            assert '账户' in err and str(private) not in err and 'fixture-read' not in err
        assert not calls
    assert api.get('/api/monitor').json()['fresh']
    assert calls[0] == '/api/v1/printers/7/status'


@pytest.mark.parametrize('exists', [True, False])
def test_unconfigured_read_key_never_uses_write_key(desk, exists):
    api, _, private, calls = desk
    if exists:
        core.write_json(private, {'write_api_key': 'forbidden-fixture'})
    else:
        private.unlink()
    for route in ('device', 'monitor'):
        row = api.get('/api/' + route).json()
        assert '只读凭据' in row['message'] and not row.get('access_denied')
        assert 'forbidden-fixture' not in str(row)
    assert not calls


@pytest.mark.parametrize('content', ['[]', 'null', '"private-fixture"', '{broken',
                                     '{"read_api_key":"   "}', '{"read_api_key":"测试"}',
                                     '{"read_api_key":"private-fixture\\n"}',
                                     '{"read_api_key":["private-fixture"],"write_api_key":"forbidden"}'])
def test_invalid_private_settings_keep_the_workbench_available(desk, content):
    api, _, private, calls = desk
    private.write_text(content, encoding='utf-8')
    for route in ('device', 'monitor', 'overview', 'onboarding'):
        response = api.get('/api/' + route)
        assert response.status_code == 200
        assert not any(value in response.text for value in ('private-fixture', 'forbidden', 'bambuddy.json'))
        if route in ('device', 'monitor'):
            row = response.json()
            assert row['state'] in ('offline', 'UNAVAILABLE') and '格式' in row['message']
            assert not row.get('fresh') and not row.get('ticket') and not row.get('access_denied')
    assert not calls
    core.write_json(private, {'read_api_key': 'fixture-read'})
    assert api.get('/api/monitor').json()['fresh']


def test_invalid_write_key_does_not_prevent_read_only_status(desk):
    api, _, private, calls = desk
    core.write_json(private, {'read_api_key': 'fixture-read', 'write_api_key': '   '})
    assert api.get('/api/monitor').json()['fresh'] and calls
    with pytest.raises(bambuddy.InvalidPrivateConfig):
        bambuddy.has_write_key()


def test_directory_in_place_of_settings_keeps_controls_blocked(desk):
    api, _, private, calls = desk
    private.unlink()
    private.mkdir()
    for route in ('device', 'monitor', 'overview', 'onboarding'):
        response = api.get('/api/' + route)
        assert response.status_code == 200 and 'bambuddy.json' not in response.text
        if route in ('device', 'monitor'):
            row = response.json()
            assert row['state'] in ('offline', 'UNAVAILABLE')
            assert not row.get('ticket') and not row.get('fresh')
    assert not calls and private.is_dir()


@pytest.mark.parametrize('code', [401, 403, 503])
def test_http_failure_is_not_a_local_file_or_timestamp_failure(desk, code):
    api, live, _, _ = desk
    live.update(code=code, detail='private detail')
    for endpoint in ('device', 'monitor'):
        row = api.get('/api/' + endpoint).json()
        assert row['state'] in ('offline', 'UNAVAILABLE')
        assert not row.get('fresh') and not row.get('ticket')
        assert ('授权' in row['message']) == (code in (401, 403))
        assert 'private detail' not in str(row) and 'fixture-read' not in str(row)


@pytest.mark.parametrize('age,display,dispatch,reason', [
    (15, True, True, None), (30, True, True, None), (30.01, True, False, None),
    (45, True, False, None), (60, True, False, None), (60.01, False, False, '60'),
    (75, False, False, '60'), (None, False, False, '未知'),
    (-5, True, True, None), (-5.01, False, False, '时钟'), (-120, False, False, '时钟'),
])
def test_successful_http_read_does_not_reset_ams_time(desk, monkeypatch, age, display, dispatch, reason):
    api, live, _, _ = desk
    now = 1_800_000_000
    monkeypatch.setattr(time, 'time', lambda: now)
    if age is None:
        live.pop('last_ams_update')
    else:
        live['last_ams_update'] = now - age
    device = api.get('/api/device').json()
    row = api.get('/api/monitor').json()
    assert device['state'] == 'online' and device['stale'] is not display
    assert row['fresh'] is display and not row['ticket']
    if reason:
        assert reason in row['message'] and reason in device['message']
    mapping = {'routing_verified': True, 'use_ams': True, 'ams_mapping': [0], 'extruder_mapping': [0]}
    if dispatch:
        bambuddy.validate_ready(live, mapping, printer_model='P2S')
    else:
        with pytest.raises(core.WorkflowError, match='within 30 seconds'):
            bambuddy.validate_ready(live, mapping, printer_model='P2S')


def test_no_ams_unknown_is_distinct_from_old_and_status_fallback_is_display_only(desk):
    api, live, _, _ = desk
    live.update(ams=[], last_ams_update=0, vt_tray=[{'id': 254, 'tray_type': 'PLA'}])
    row = api.get('/api/monitor').json()
    assert '未知' in row['message'] and '无 AMS' in row['message']
    assert not row['fresh'] and not row['ticket']
    live['last_status_update'] = time.time()
    assert not api.get('/api/monitor').json()['fresh']  # An explicit zero is not a missing field.
    live.pop('last_ams_update')
    assert api.get('/api/monitor').json()['fresh']
    assert api.get('/api/device').json()['stale']
    assert bambuddy.telemetry_age(live) is None and monitor.read_controls(live, 'A1') is None
    with pytest.raises(core.WorkflowError, match='within 30 seconds'):
        bambuddy.validate_ready(live, {}, printer_model='A1')
    live['last_status_update'] -= 75
    row = api.get('/api/monitor').json()
    assert not row['fresh'] and 'AMS' not in row['message']
    live.update(last_status_update=time.time(), last_ams_update=time.time()-75)
    assert not api.get('/api/monitor').json()['fresh']
    live.update(last_ams_update=time.time(), stale=True)
    row = api.get('/api/monitor').json()
    assert not row['fresh'] and '服务' in row['message'] and not row['ticket']


@pytest.mark.parametrize('age,allowed', [(15, True), (45, False), (75, False), (None, False), (-120, False)])
def test_prepared_freshness_still_requires_ams_without_approval_or_send(setup, age, allowed):
    reg(setup)
    live = setup[3].live
    live['last_status_update'] = time.time()
    live['last_ams_update'] = None if age is None else time.time() - age
    report = ready(setup)
    assert report['ready'] is allowed
    assert ('freshness' in {c['id'] for c in report['blockers']}) is not allowed
    assert report['plate_confirmation_required'] and not report['executed']
    assert not any((setup[1] / f).exists() for f in ('approval.json', 'dispatch.json'))


@pytest.mark.parametrize('invalid,clue', [(False, '账户'), (True, '格式')])
def test_unusable_private_file_blocks_queue_check_without_a_ticket(queue_setup, monkeypatch, invalid, clue):
    client, _, folder = queue_setup
    private = core.ROOT / 'Runtime/private/bambuddy.json'
    if invalid:
        core.write_json(private, {'write_api_key': ['private detail']})
    else:
        deny_private_read(monkeypatch, private)
    monkeypatch.setenv('PRINTLAB_STUDIO_PORT', '8018')
    origin = 'http://127.0.0.1:8018'
    api = TestClient(app, base_url=origin)
    csrf = api.get('/api/prepared/session').json()['csrf_token']
    response = api.post('/api/prepared/P001/Jone/check', headers={'Origin': origin, 'X-PrintLab-CSRF': csrf})
    assert response.status_code == 200 and 'private detail' not in response.text
    report = response.json()
    assert not report['ready'] and 'check_token' not in report
    assert any(c['id'] == 'sender' and clue in c['message'] for c in report['blockers'])
    assert not client.posts and not (folder / 'approval.json').exists() and not (folder / 'dispatch.json').exists()


@pytest.mark.parametrize('cause,denied', [(PermissionError(1, 'private detail'), True),
                                           (ConnectionRefusedError(61, 'private detail'), False)])
def test_network_restriction_is_distinct_from_config_denial(desk, monkeypatch, cause, denied):
    api, _, _, _ = desk

    def fail(client, path):
        try:
            raise OSError('private detail') from cause
        except OSError as lower:
            raise httpx.ConnectError('private detail') from lower

    monkeypatch.setattr(bambuddy.Client, 'get', fail)
    for endpoint in ('device', 'monitor'):
        row = api.get('/api/' + endpoint).json()
        assert row['state'] in ('offline', 'UNAVAILABLE') and not row.get('ticket')
        assert not row.get('access_denied') and not row.get('fresh')
        assert ('网络权限' in row['message']) == denied
        assert not any(s in str(row) for s in ('private detail', 'fixture-read', 'bambuddy.json'))
