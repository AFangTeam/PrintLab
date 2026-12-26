"""Public distribution portability and first-run regressions."""
import importlib.util
import os
from pathlib import Path
import shutil
import sys
from printlab import platforms
import pytest

from printlab import core, history, native, studio_bridge

SOURCE = Path(__file__).resolve().parents[2]


def copy_setup_inputs(root):
    shutil.copytree(SOURCE / 'Templates', root / 'Templates')
    (root / 'config').mkdir()
    for example in (SOURCE / 'config').glob('*.example'):
        shutil.copy2(example, root / 'config' / example.name)


@pytest.mark.parametrize('missing', ['config/taste.md.example', 'Templates/Project/Review/team.md'])
def test_initializer_missing_template_leaves_no_partial_context(tmp_path, monkeypatch, missing):
    spec = importlib.util.spec_from_file_location('init_workspace', SOURCE / 'scripts/init_workspace.py')
    initializer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(initializer)
    monkeypatch.setattr(initializer, 'ROOT', tmp_path)
    copy_setup_inputs(tmp_path)
    (tmp_path / missing).unlink()
    with pytest.raises(FileNotFoundError, match='Missing .*template'):
        initializer.main()
    assert not (tmp_path / 'Context').exists()
    assert not (tmp_path / 'Runtime/config.json').exists()
    shutil.copy2(SOURCE / missing, tmp_path / missing)
    initializer.main()
    assert core.read_json(tmp_path / 'Context/agent-policy.json')['print_authorized'] is False
    assert str(tmp_path) in (tmp_path / 'Context/team.md').read_text(encoding='utf-8')


def test_initializer_preserves_local_data_and_uses_new_root(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location('init_workspace', SOURCE / 'scripts/init_workspace.py')
    initializer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(initializer)
    monkeypatch.setattr(initializer, 'ROOT', tmp_path)
    copy_setup_inputs(tmp_path)
    initializer.main()
    config = tmp_path / 'Runtime/config.json'
    assert core.read_json(config)['cad_python'] == str(platforms.venv_python(tmp_path / 'Runtime/venv'))
    private = tmp_path / 'Runtime/private/bambuddy.json'
    if sys.platform != 'win32':
        assert private.stat().st_mode & 0o777 == 0o600
    config.write_text('{"printer_id": 42}')
    profile = tmp_path / 'Context/profile.md'
    profile.write_text('My local choices')
    initializer.main()
    assert core.read_json(config) == {'printer_id': 42}
    assert profile.read_text() == 'My local choices'
    assert list((tmp_path / 'Project').iterdir()) == []


def test_modeling_status_never_executes_a_custom_python(tmp_path, monkeypatch):
    import importlib.util
    missing = {'cadquery', 'networkx'}
    monkeypatch.setattr(importlib.util, 'find_spec', lambda name: None if name in missing else object())
    external = tmp_path / 'external-python'
    external.touch()
    report = core.modeling_status({'cad_python': str(external)})
    assert report['missing_mesh_modules'] == ['networkx']
    assert report['cadquery_in_workspace'] is False
    assert report['build_python'] == 'external_unchecked'
    assert report['blender_found'] is False
    assert any('--models' in fix for fix in report['next_steps'])
    missing.clear()
    report = core.modeling_status({'cad_python': sys.executable, 'blender_path': str(external)})
    assert report['next_steps'] == []
    assert report['build_python'] == 'workspace'


def test_mac_app_defaults_accept_user_install_and_derive_profile_directory(tmp_path, monkeypatch):
    # Simulate the application folders, independent of the test host's installed apps.
    if sys.platform == 'win32':
        pytest.skip('POSIX application paths')
    monkeypatch.setattr(platforms.sys, 'platform', 'darwin')
    monkeypatch.setattr(Path, 'home', lambda: tmp_path)
    expected = {name: tmp_path / 'Applications' / (name + '.app') / 'Contents/MacOS' / name
                for name in ('Blender', 'BambuStudio')}
    monkeypatch.setattr(platforms, 'tool_file_status', lambda p: 'found' if p in expected.values() else 'not_found')
    defaults = platforms.tool_defaults()
    assert defaults['blender_path'] == str(expected['Blender'])
    assert defaults['slicer_path'] == str(expected['BambuStudio'])
    profiles = expected['BambuStudio'].parent.parent / 'Resources/profiles'
    assert defaults['slicer_profiles_path'] == str(profiles)
    assert platforms.profile_directory({'slicer_path': defaults['slicer_path']}) == profiles
    assert platforms.profile_directory({**defaults, 'slicer_profiles_path': str(tmp_path)}) == tmp_path


@pytest.fixture
def npm_installer():
    spec = importlib.util.spec_from_file_location('npm_install', SOURCE / 'scripts/npm_install.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize(('code', 'retry'), [
    ('EIDLETIMEOUT', True), ('ECONNRESET', True),
    ('EINTEGRITY', False), ('ERESOLVE', False), ('EACCES', False),
])
def test_npm_only_retries_transient_download_errors(tmp_path, monkeypatch, npm_installer, code, retry):
    from subprocess import CompletedProcess
    from unittest.mock import Mock
    failed = CompletedProcess([], 1, stderr=f'npm error code {code}')
    run = Mock(side_effect=[failed, CompletedProcess([], 0, stderr='')])
    monkeypatch.setattr(npm_installer.subprocess, 'run', run)
    if retry:
        npm_installer.install(['npm'], tmp_path)
        assert run.call_count == 2
        assert run.call_args_list[0] == run.call_args_list[1]
    else:
        with pytest.raises(SystemExit, match='npm ci failed'):
            npm_installer.install(['npm'], tmp_path)
        assert run.call_count == 1
    assert run.call_args.args[0] == ['npm', 'ci', '--prefer-offline']
    assert run.call_args.kwargs['cwd'] == tmp_path


def test_npm_network_retry_is_bounded(tmp_path, monkeypatch, npm_installer):
    from subprocess import CompletedProcess
    from unittest.mock import Mock
    run = Mock(return_value=CompletedProcess([], 1, stderr='npm ERR! code ETIMEDOUT'))
    monkeypatch.setattr(npm_installer.subprocess, 'run', run)
    monkeypatch.setenv('npm_config_fetch_timeout', '90000')
    with pytest.raises(SystemExit, match='npm ci failed'):
        npm_installer.install(['npm'], tmp_path)
    assert run.call_count == 2
    env_ci = {key.lower(): value for key, value in run.call_args.kwargs['env'].items()}
    assert env_ci['npm_config_fetch_timeout'] == '90000'


@pytest.mark.parametrize('folder', ['Harness/studio', 'scripts/inspector-dependencies'])
def test_package_locks_use_registry_and_verify_downloads(folder):
    from urllib.parse import urlsplit
    packages = core.read_json(SOURCE / folder / 'package-lock.json')['packages']
    fetched = [row for row in packages.values() if row.get('resolved')]
    assert fetched
    for row in fetched:
        location = urlsplit(row['resolved'])
        assert (location.scheme, location.netloc) == ('https', 'registry.npmjs.org')
        assert row.get('integrity', '').startswith('sha')


def test_release_tree_requires_first_run_templates_and_blocks_personal_data():
    spec = importlib.util.spec_from_file_location('verify_release_install', SOURCE / 'scripts/verify_release_install.py')
    release = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(release)
    names = release.REQUIRED | release.SHARED
    release.validate_source(names)
    for entry in (*release.EXAMPLES, 'Templates/Project/Review/team.md'):
        with pytest.raises(ValueError, match='Missing release'):
            release.validate_source(names - {entry})
    for entry in ('Project/P012-demo/project.json', 'Runtime/private/bambuddy.json',
                  'Context/team.md', 'Library/Devices/Local/device.json', 'config/machine.json',
                  'data/.env', 'sample/model.3mf', 'data/../config'):
        with pytest.raises(ValueError, match='private data'):
            release.validate_source(names | {entry})


def test_studio_display_name_comes_from_local_configuration(monkeypatch):
    monkeypatch.setattr(core, 'config', lambda: {'studio_printer_name': '  My Printer  '})
    assert studio_bridge.display_name() == 'My Printer'
    monkeypatch.setattr(core, 'config', lambda: {})
    with pytest.raises(core.WorkflowError, match='studio_printer_name'):
        studio_bridge.display_name()


def test_uninstalled_native_adapter_fails_before_creating_a_process(tmp_path, monkeypatch):
    monkeypatch.setattr(core, 'ROOT', tmp_path)
    def unexpected(*args, **kwargs):
        pytest.fail('An uninstalled adapter must never create a process')
    monkeypatch.setattr(native.subprocess, 'Popen', unexpected)
    with pytest.raises(core.WorkflowError, match='docs/PRINTING.md'):
        native.run_client(tmp_path, {}, 'print')


def test_unconfigured_history_has_no_connection_error_or_network_call(tmp_path, monkeypatch):
    monkeypatch.setattr(core, 'ROOT', tmp_path)
    def unexpected():
        pytest.fail('An unconfigured workspace must never contact a printer')
    result = history.view(client_factory=unexpected)
    assert result['state'] == 'unconfigured'
    assert result['stale'] is False
    assert result['items'] == []


def test_default_service_port_respects_only_loopback_preview_url(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location('serve', SOURCE / 'Harness/serve.py')
    server = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(server)
    monkeypatch.setattr(server, 'ROOT', tmp_path)
    assert server.default_port('studio') == 8018
    config = tmp_path / 'Runtime/config.json'
    core.write_json(config, {'studio_url': 'http://127.0.0.1:19071/'})
    assert server.default_port('studio') == 19071
    assert server.default_port('bambuddy') == 8017
    for invalid in ('https://example.org:19071', 'http://0.0.0.0:19071', 'http://127.0.0.1:99999',
                    'http://127.0.0.1:19071/other', 'http://user@127.0.0.1:19071', None):
        core.write_json(config, {'studio_url': invalid})
        assert server.default_port('studio') == 8018


def test_custom_port_keeps_same_origin_validation(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from printlab.api import app
    monkeypatch.setattr(core, 'ROOT', tmp_path)
    monkeypatch.setenv('PRINTLAB_STUDIO_PORT', '18018')
    client = TestClient(app, base_url='http://127.0.0.1:18018')
    assert client.get('/api/prepared/session').status_code == 200
    assert client.get('/api/prepared/session', headers={'Host': 'evil.example:18018'}).status_code == 403
    assert client.get('/api/prepared/session', headers={'Origin': 'http://localhost:18018'}).status_code == 403


@pytest.mark.skipif(sys.platform != 'darwin', reason='macOS sender adapter')
def test_missing_sender_is_reported_as_unavailable(monkeypatch):
    def missing(*args, **kwargs):
        raise core.WorkflowError('发送助手未安装')
    monkeypatch.setattr(studio_bridge, '_run', missing)
    result = studio_bridge.capability()
    assert result['available'] is False
    assert result['message'] == '发送助手未安装'


@pytest.mark.parametrize('temporary', [None, '/tmp/User Files/', '/tmp/新用户 Files/'])
def test_swift_build_env_is_scoped_to_compiler(monkeypatch, temporary):
    if temporary is None:
        monkeypatch.delenv('TMPDIR', raising=False)
    else:
        monkeypatch.setenv('TMPDIR', temporary)
    monkeypatch.setenv('HOME', '/Users/新用户')
    compiler_env = studio_bridge._swift_build_env()
    assert compiler_env.get('TMPDIR') == (temporary if temporary and temporary.isascii() else None)
    assert compiler_env['HOME'] == '/Users/新用户'
    assert os.environ.get('TMPDIR') == temporary


def test_optional_apps_in_restricted_folders_do_not_break_setup_or_doctor(tmp_path, monkeypatch):
    from printlab import inspection
    user_tools = tmp_path / 'Applications'
    user_studio = user_tools / 'BambuStudio.app/Contents/MacOS/BambuStudio'
    user_studio.parent.mkdir(parents=True)
    user_studio.touch()
    real_stat = Path.stat

    def restricted_stat(path, *args, **kwargs):
        if str(path).startswith('/Applications/') or path == tmp_path / 'restricted':
            raise PermissionError(str(path))
        return real_stat(path, *args, **kwargs)

    monkeypatch.setattr(Path, 'stat', restricted_stat)
    monkeypatch.setattr(Path, 'home', lambda: tmp_path)
    if sys.platform == 'darwin':
        assert platforms.tool_defaults()['slicer_path'] == str(user_studio)
    monkeypatch.setattr(core, 'config', lambda: {'slicer_path': str(tmp_path / 'missing'),
                                              'blender_path': str(tmp_path / 'restricted')})
    monkeypatch.setattr(core, 'context', lambda: {'loaded': [], 'missing': []})
    monkeypatch.setattr(inspection, 'self_test', lambda: {'available': True})
    report = core.doctor()
    assert report['tools']['slicer']['status'] == 'not_found'
    assert report['tools']['blender_path']['status'] == 'access_denied'
    assert not report['modeling']['blender_found'] and not report['printer_configured']
    assert report['offline_inspector']['available'] is True
    assert report['tools']['cad_python']['status'] == 'not_configured'


@pytest.mark.parametrize('source', ['workspace', 'job'])
def test_gui_sender_never_switches_to_a_different_studio_installation(tmp_path, monkeypatch, source):
    import plistlib
    helper = tmp_path / 'Studio.app'
    (helper / 'Contents').mkdir(parents=True)
    (helper / 'Contents/Info.plist').write_bytes(
        plistlib.dumps({'CFBundleShortVersionString': studio_bridge.STUDIO_VERSION}))
    expected = str(helper / 'Contents/MacOS/BambuStudio')
    alternative = str(tmp_path / 'other' / 'Studio.app/Contents/MacOS/BambuStudio')
    monkeypatch.setattr(studio_bridge, 'BUNDLE', str(helper))
    monkeypatch.setattr(studio_bridge.sys, 'platform', 'darwin')
    monkeypatch.setattr(core, 'config', lambda: {'slicer_path': alternative if source == 'workspace' else expected})
    monkeypatch.setattr(core, 'job_path', lambda *args: tmp_path)
    job = {'plate': 1, 'sliced_printer_model': 'X2D', 'curr_bed_type': 'Textured PEI Plate',
           'slicer_path': alternative if source == 'job' else expected,
           'mapping': {'transport': 'bambu_studio', 'use_ams': True, 'ams_mapping': [0],
                       'extruder_mapping': [1], 'filament_types': ['PLA']}}
    core.write_json(tmp_path / 'job.json', job)

    def forbidden(*args, **kwargs):
        pytest.fail('Mismatched Studio must be rejected before any GUI or printer access')

    monkeypatch.setattr(studio_bridge, '_run', forbidden)
    monkeypatch.setattr(studio_bridge, 'dispatch', forbidden)
    monkeypatch.setattr(studio_bridge.official, 'submit', forbidden)
    result = studio_bridge.diagnose('P1', 'J1')
    assert len(result['blockers']) == 1 and '安装路径' in result['message']
    assert not result['static_compatible'] and not result['command_sent']
    if source == 'workspace':
        assert not studio_bridge.capability()['available']
        with pytest.raises(core.WorkflowError, match='安装路径'):
            studio_bridge.open_preview_panel(42, 'test.gcode')
    with pytest.raises(studio_bridge.BeforeSendError, match='安装路径'):
        studio_bridge.send_approved('P1', 'J1', execute=True)
    with pytest.raises(core.WorkflowError, match='安装路径'):
        studio_bridge._dispatch_impl('P1', 'J1', {})


def test_release_versions_match():
    import json
    import plistlib
    from printlab import __version__

    assert __version__ == '1.1.0'
    harness = SOURCE / 'Harness'
    assert f'version = "{__version__}"' in (harness / 'pyproject.toml').read_text()
    assert plistlib.loads((harness / 'macos/Info.plist').read_bytes())['CFBundleShortVersionString'] == __version__
    for name in ('package.json', 'package-lock.json'):
        package = json.loads((harness / 'studio' / name).read_text())
        assert package['version'] == __version__
        if 'packages' in package:
            assert package['packages']['']['version'] == __version__
