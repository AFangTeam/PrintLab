import hashlib
import io
import json
from unittest.mock import Mock, call

import httpx
import pytest
from PIL import Image

from printlab import core, history


def archive(aid=1, **kw):
    return dict(id=aid, printer_id=1, print_name='模型', status='completed',
                started_at='2026-11-01T00:00:00', **kw)


def test_reprints_are_retained_and_archive_is_not_double_counted():
    a = archive()
    runs = [dict(id=1, archive_id=1, printer_id=1, started_at=a['started_at'], status='failed'),
            dict(id=2, archive_id=1, printer_id=1, started_at='2026-11-02T00:00:00', status='completed')]
    result = history.combine([a], runs, [])
    assert len(result) == 2
    assert {x['status'] for x in result} == {'failed', 'completed'}
    assert result[0]['started_at'].endswith('+00:00')
    assert all(x['physical_review'] == 'not_verified' for x in result)


def test_missing_archive_and_import_only_are_kept():
    a = archive(); a.update(started_at=None, status='archived')
    r = dict(id=2, archive_id=None, printer_id=1, status='failed', started_at='2026-11-01T00:00:00')
    items = history.combine([a], [r], [])
    assert len(items) == 2
    assert sum(x['is_print_event'] for x in items) == 1


def test_link_requires_device_and_exact_identity_not_similar_titles():
    job = dict(id='J20261101-123456-abcdef', printer_id=1, archive_ids={2}, project_id='P001', project_name='作品')
    a = archive(); a['print_name'] = 'checked-uuid-J20261101-123456-abcdef'
    assert history.association(a, [job])['project_id'] == 'P001'
    a['printer_id'] = 2
    assert history.association(a, [job])['project_id'] is None
    a.update(printer_id=1, print_name='作品')
    assert history.association(a, [job])['project_id'] is None
    a['id'] = 2
    assert history.association(a, [job])['project_id'] == 'P001'
    conflict = {**job, 'project_id': 'P002'}
    assert history.association(a, [job, conflict])['project_id'] is None


def test_private_telemetry_and_urls_never_escape():
    a = archive(extra_data={'_print_data': {'raw_data': {'design_id': '123', 'access_code': 'SECRET', 'ipcam': {'rtsp_url': 'SECRET'}}}},
                file_path='/private/SECRET.3mf', makerworld_url='javascript:SECRET')
    row = history.normalize(a, None, [])
    assert 'SECRET' not in json.dumps(row)
    assert row['makerworld_url'] == 'https://makerworld.com.cn/zh/models/123'
    assert row['launch_app'] is None


def test_pagination_and_identity_dedup(monkeypatch):
    monkeypatch.setattr(history, 'PAGE_SIZE', 2)
    class Client:
        def get(self, path):
            return [{'id': 1}, {'id': 2}] if 'offset=0' in path else [{'id': 3}]
    assert len(history.pages(Client(), 'archives', 1)) == 3


def test_archive_photo_is_verified_cached_and_rejects_paths(tmp_path, monkeypatch):
    monkeypatch.setattr(core, 'ROOT', tmp_path)
    image = io.BytesIO()
    Image.new('RGB', (2, 2), 'red').save(image, format='PNG')
    data = image.getvalue()
    class Http:
        def get(self, path):
            assert path == 'archives/1/photos/photo.png'
            return httpx.Response(200, content=data, request=httpx.Request('GET', 'http://localhost/'))
    class Client:
        http = Http()
    url = history.archive_photo(Client(), {'id': 1, 'photos': ['photo.png']})
    assert (tmp_path / url.removeprefix('/api/documents/')).read_bytes() == data
    class Offline:
        def get(self, path): raise AssertionError('cached image should not be fetched')
    Client.http = Offline()
    assert history.archive_photo(Client(), {'id': 1, 'photos': ['photo.png']}) == url
    assert history.archive_photo(Client(), {'id': 1, 'photos': ['../photo.png']}) is None


def test_model_preview_requires_exact_task_and_uses_requested_plate(tmp_path, monkeypatch):
    import zipfile
    monkeypatch.setattr(core, 'ROOT', tmp_path)
    pid, jid = 'P001', 'J20261107-110346-b4156a'
    project = tmp_path / 'Project/P001-example'
    core.write_json(project / 'project.json', {'id': pid})
    jd = project / 'Print' / jid
    jd.mkdir(parents=True)
    buf = io.BytesIO()
    Image.new('RGB', (3, 3), 'red').save(buf, format='PNG')
    with zipfile.ZipFile(jd / 'slice.3mf', 'w') as z:
        z.writestr('Metadata/plate_2.png', buf.getvalue())
    job = {'id': jid, 'project_id': pid, 'printer_id': 1, 'archive_ids': set(),
           'artifact': 'slice.3mf', 'plate': 2, 'revision': 'v001'}
    core.write_json(jd / 'job.json', {'id': jid})
    a = archive(); a['print_name'] = jid
    result = history.model_preview(a, [job])
    assert result['job_id'] == jid and result['revision'] == 'v001'
    assert (tmp_path / result['url'].removeprefix('/api/documents/')).read_bytes() == buf.getvalue()
    assert history.model_preview({**a, 'print_name': 'similar name'}, [job]) is None
    assert history.model_preview({**a, 'printer_id': 2}, [job]) is None


def test_cache_survives_network_failure_without_claiming_freshness(tmp_path, monkeypatch):
    monkeypatch.setattr(core, 'ROOT', tmp_path)
    core.write_json(tmp_path / 'Runtime/config.json', {'printer_id': 1})
    class Client:
        def get(self, path):
            if path.startswith('archives'):
                a = archive(); a['status'] = 'printing'
                return [a]
            if path.startswith('print-log'):
                return {'items': []}
            return {'connected': False, 'state': 'FINISH'}
        def close(self): pass
    result = history.view(force=True, client_factory=Client)
    assert result['counts']['prints'] == 1
    assert result['items'][0]['status'] == 'unresolved'
    class Offline(Client):
        def get(self, path): raise httpx.ConnectError('SECRET endpoint')
    failed = history.view(force=True, client_factory=Offline)
    assert failed['stale'] and failed['state'] == 'unavailable'
    assert failed['items'] == result['items']
    assert 'SECRET' not in json.dumps(failed)
    assert core.read_json(tmp_path / 'Runtime/history/latest.json')['state'] == 'current'


def test_live_status_requires_matching_archive_and_fresh_telemetry(tmp_path, monkeypatch):
    import time
    monkeypatch.setattr(core, 'ROOT', tmp_path)
    core.write_json(tmp_path / 'Runtime/config.json', {'printer_id': 1})
    class Client:
        def get(self, path):
            if path.startswith('archives'):
                a = archive(); a['status'] = 'printing'
                return [a]
            if path.startswith('print-log'): return {'items': []}
            return {'connected': True, 'state': 'PAUSE', 'current_archive_id': 1, 'last_ams_update': time.time(), 'progress': 86}
        def close(self): pass
    row = history.view(force=True, client_factory=Client)['items'][0]
    assert row['status'] == 'paused' and row['progress'] == 86


def test_history_api_has_no_write_route(monkeypatch):
    from fastapi.testclient import TestClient
    from printlab.api import app
    monkeypatch.setattr(history, 'view', lambda: {'items': [], 'stale': False})
    client = TestClient(app)
    assert client.get('/api/history').json() == {'items': [], 'stale': False}
    assert client.post('/api/history').status_code == 405


def test_detach_deleted_project_preserves_offline_print_history(tmp_path, monkeypatch):
    monkeypatch.setattr(core, 'ROOT', tmp_path)
    path = tmp_path / 'Runtime/history/latest.json'
    photo = '/api/documents/Library/References/PrintHistory/photo.png'
    sibling = {'project_id': 'P002', 'origin': 'linked_project', 'is_print_event': True}
    core.write_json(path, {'updated_at': 'original time', 'counts': {'prints': 2}, 'items': [
        {'project_id': 'P001', 'project_name': 'Example', 'origin': 'linked_project',
         'is_print_event': True, 'archive_photo_url': photo},
        {'project_id': 'P001', 'origin': 'linked_project', 'is_print_event': False}, sibling]})
    with core.lock('print-history'):
        history.detach_project('P001')
        history.detach_project('P001')
    result = core.read_json(path)
    assert result['counts'] == {'prints': 2, 'linked': 1, 'external': 1}
    assert result['updated_at'] == 'original time'
    event, archive, other = result['items']
    assert event['project_id'] is None and event['project_name'] is None
    assert event['origin'] == archive['origin'] == 'external'
    assert event['archive_photo_url'] == photo and other == sibling


def thumbnail_bytes(fmt='PNG'):
    buf = io.BytesIO()
    Image.new('RGB', (64, 64), 'red').save(buf, format=fmt)
    return buf.getvalue()


def test_thumbnail_skips_missing_metadata_and_invalid_ids(tmp_path, monkeypatch):
    monkeypatch.setattr(core, 'ROOT', tmp_path)
    client = Mock()
    assert history.archive_thumbnail(client, archive()) is None
    for source in (None, '', '  ', 1, []):
        assert history.archive_thumbnail(client, archive(thumbnail_path=source)) is None
    for aid in (None, 0, -1, True, '7', 1.5):
        assert history.archive_thumbnail(client, archive(aid, thumbnail_path='x')) is None
    client.http.get.assert_not_called()
    assert not list(tmp_path.iterdir())


def test_thumbnail_private_cache_and_offline_reuse(tmp_path, monkeypatch):
    monkeypatch.setattr(core, 'ROOT', tmp_path)
    source = '../../private/design.png'
    row = archive(7, thumbnail_path=source)
    data = thumbnail_bytes()
    client = Mock()
    client.http.get.return_value = httpx.Response(200, content=data)
    tag = hashlib.sha256(source.encode()).hexdigest()[:12]
    rel = f'Library/References/PrintHistory/ArchiveThumbnails/7-{tag}.png'
    expected = {'kind': 'archive_thumbnail', 'url': '/api/documents/' + rel}
    assert history.archive_thumbnail(client, row) == expected
    assert core.public_document(rel).read_bytes() == data
    client.http.get.side_effect = httpx.ConnectError('offline')
    assert history.archive_thumbnail(client, row) == expected
    client.http.get.assert_called_once_with('archives/7/thumbnail')
    assert history.archive_thumbnail(client, archive(7, thumbnail_path='new')) is None


@pytest.mark.parametrize('case', ['corrupt', 'jpeg', 'oversize', '404', '206'])
def test_thumbnail_rejects_bad_responses(tmp_path, monkeypatch, case):
    monkeypatch.setattr(core, 'ROOT', tmp_path)
    data = thumbnail_bytes('JPEG' if case == 'jpeg' else 'PNG')
    if case == 'corrupt':
        data = data[:-16]
    if case == 'oversize':
        data = data.ljust(8 * 1024 * 1024 + 1, b'x')
    client = Mock()
    client.http.get.return_value = httpx.Response(int(case) if case.isdigit() else 200, content=data)
    assert history.archive_thumbnail(client, archive(thumbnail_path='x')) is None
    client.http.get.assert_called_once_with('archives/1/thumbnail')
    assert not list(tmp_path.iterdir())


def test_history_preview_priority(tmp_path, monkeypatch):
    from printlab import preview_recovery
    monkeypatch.setattr(core, 'ROOT', tmp_path)
    core.write_json(tmp_path / 'Runtime/config.json', {'printer_id': 1})
    rows = [archive(i, thumbnail_path='private') for i in range(1, 4)]
    client = Mock()
    client.get.side_effect = [rows, []]
    client.http.get.return_value = httpx.Response(200, content=thumbnail_bytes())
    monkeypatch.setattr(history, 'model_preview',
                        lambda a, jobs: {'kind': 'sliced_plate'} if a['id'] == 1 else None)
    saved = Mock(side_effect=lambda index, a: {'kind': 'reference_model'} if a['id'] <= 2 else None)
    monkeypatch.setattr(preview_recovery, 'saved_preview', saved)
    result = history.view(force=True, client_factory=lambda: client)
    assert {r['archive_id']: r['model_preview']['kind'] for r in result['items']} == {
        1: 'sliced_plate', 2: 'reference_model', 3: 'archive_thumbnail'}
    assert saved.call_args_list == [call({}, rows[1]), call({}, rows[2])]
    client.http.get.assert_called_once_with('archives/3/thumbnail')


def test_failure_reason_priority_and_completed_reprint():
    a = dict(archive(), status='failed', failure_reason='  archive reason ')
    run = dict(id=45, archive_id=1, status='failed', failure_reason=' run reason ', error_message='fallback')
    assert history.normalize(a, run, [])['failure_reason'] == 'run reason'
    run['failure_reason'] = '  '
    assert history.normalize(a, run, [])['failure_reason'] == 'archive reason'
    assert history.normalize(a, dict(run, status='completed'), [])['failure_reason'] is None
    a['failure_reason'] = []
    assert history.normalize(a, run, [])['failure_reason'] == 'fallback'
    assert history.normalize(a, None, [])['failure_reason'] is None


@pytest.mark.parametrize('queue', [None, {}, httpx.TimeoutException('timeout'), PermissionError(),
    httpx.HTTPStatusError('missing', request=httpx.Request('GET', 'https://example.org'), response=httpx.Response(404)),
    [dict(id=51, print_name='模型', error_message='same name'), dict(archive_id=True, error_message='invalid')]])
def test_history_queue_optional(tmp_path, monkeypatch, queue):
    monkeypatch.setattr(core, 'ROOT', tmp_path)
    core.write_json(tmp_path / 'Runtime/config.json', {'printer_id': 1})
    client = Mock()
    client.get.side_effect = [[dict(archive(), status='archived')], [], queue]
    data = history.view(force=True, client_factory=lambda: client)
    assert data['state'] == 'current' and data['items'][0]['failure_reason'] is None
    client.get.assert_called_with('queue/')


def test_queue_errors_exact_ids_only():
    rows = history.combine([dict(archive(44), status='archived', started_at=None), archive(46)],
                           [dict(id=45, status='failed', archive_id=47),
                            dict(id=48, status='failed', archive_id=47)], [])
    client = Mock()
    client.get.return_value = [
        dict(id=49, archive_id=44, error_message=' nozzle mismatch '),
        dict(id=40, archive_id=44, error_message='nozzle mismatch'),
        dict(id=50, print_log_id=45, error_message='[0500-0200-0003-000A]'),
        dict(id=51, archive_id=46, error_message='completed'),
        dict(id=52, archive_id=47, error_message='ambiguous'),
        dict(id=53, log_id=48, archive_id=44, error_message='conflict'),
        dict(id=54, printer_id=2, archive_id=44, error_message='other printer')]
    history.add_queue_errors(client, rows, 1)
    assert {r['id']: r['failure_reason'] for r in rows} == {
        'archive-44': 'nozzle mismatch', 'run-45': '[0500-0200-0003-000A]',
        'archive-46': None, 'run-48': None}
    archived = next(r for r in rows if r['id'] == 'archive-44')
    assert archived['status'] == 'archived' and not archived['is_print_event']


@pytest.mark.parametrize('key', ['print_log_id', 'log_id', None])
@pytest.mark.parametrize('reverse', [False, True])
def test_queue_specificity_and_conflicting_messages(key, reverse):
    rows = history.combine([], [dict(id=2, archive_id=1, status='failed')], [])
    client = Mock()
    queue = [dict(id=9, archive_id=1, error_message='archive'),
             dict(id=4, archive_id=1, error_message='other')]
    if key:
        queue[1][key] = 2
    client.get.return_value = queue[::-1] if reverse else queue
    history.add_queue_errors(client, rows, 1)
    assert rows[0]['failure_reason'] == ('other' if key else None)


def test_completed_sources_ignore_stale_errors():
    a = archive(failure_reason='old', error_message='old')
    run = dict(id=2, archive_id=1, status='completed', failure_reason='old', error_message='old')
    assert history.normalize(a, None, [])['failure_reason'] is None
    assert history.normalize(a, run, [])['failure_reason'] is None


def test_failure_reason_cleaning_and_fallback_edges():
    a = dict(archive(), status='failed', failure_reason='  archive\n  reason  ')
    assert history.normalize(a, None, [])['failure_reason'] == 'archive reason'
    a['failure_reason'] = ['not', 'text']
    run = dict(id=45, archive_id=1, status='failed', failure_reason=['not', 'text'],
               error_message='run fallback')
    assert history.normalize(a, run, [])['failure_reason'] == 'run fallback'
    a['failure_reason'] = 'archive fallback'
    assert history.normalize(a, dict(run, error_message='   '), [])['failure_reason'] == 'archive fallback'
    archived = dict(archive(2), status='archived', failure_reason='archived reason')
    assert history.normalize(archived, None, [])['failure_reason'] == 'archived reason'
    long_reason = 'x' * 1500
    long_archive = dict(archive(3), status='failed', failure_reason=long_reason)
    assert len(history.normalize(long_archive, None, [])['failure_reason']) == 1024


def test_queue_errors_keep_existing_reason_and_reject_invalid_links():
    rows = history.combine([], [dict(id=2, archive_id=1, status='failed', failure_reason='recorded'),
                                dict(id=3, archive_id=1, status='failed')], [])
    client = Mock()
    client.get.return_value = [
        dict(id=7, print_log_id=2, error_message='queue should not overwrite'),
        dict(id=8, print_log_id=3, log_id=4, error_message='conflicting log ids'),
        dict(id=9, print_log_id=True, error_message='invalid log id'),
        dict(id=10, archive_id=0, error_message='invalid archive id'),
    ]
    history.add_queue_errors(client, rows, 1)
    assert {r['id']: r['failure_reason'] for r in rows} == {
        'run-2': 'recorded',
        'run-3': None,
    }


def test_history_view_attaches_unique_queue_error(tmp_path, monkeypatch):
    monkeypatch.setattr(core, 'ROOT', tmp_path)
    core.write_json(tmp_path / 'Runtime/config.json', {'printer_id': 1})
    client = Mock()
    client.get.side_effect = [
        [dict(archive(44), status='archived', started_at=None)],
        [],
        [dict(id=49, archive_id=44, printer_id=1,
              error_message='File sliced for a 0.4mm nozzle, but the printer has 0.6mm installed.')],
    ]
    data = history.view(force=True, client_factory=lambda: client)
    assert data['items'][0]['failure_reason'] == (
        'File sliced for a 0.4mm nozzle, but the printer has 0.6mm installed.')
