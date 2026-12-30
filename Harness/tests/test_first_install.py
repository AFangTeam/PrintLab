"""First-run entry points. Use a recorder in place of the installer, never download in tests."""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from types import SimpleNamespace

import pytest

from printlab import core, inspection, native

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize('suffix', ['sh', 'ps1'])
def test_setup_wrappers_preserve_arguments(tmp_path, suffix):
    folder = tmp_path / 'PrintLab 中文' / 'scripts'
    folder.mkdir(parents=True)
    wrapper = shutil.copy2(ROOT / 'scripts' / ('setup.' + suffix), folder)
    (folder / 'setup.py').write_text('import json, sys\nprint(json.dumps(sys.argv[1:]))\n', encoding='utf-8')
    if suffix == 'ps1':
        shell = shutil.which('powershell') or shutil.which('pwsh')
        if not shell:
            pytest.skip('PowerShell not installed')
        command = [shell, '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File', wrapper]
    else:
        if sys.platform == 'win32':
            pytest.skip('Windows uses setup.ps1')
        command = ['bash', wrapper]
    env = {**os.environ, 'PRINTLAB_PYTHON': sys.executable, 'POWERSHELL_TELEMETRY_OPTOUT': '1',
           'POWERSHELL_UPDATECHECK': 'Off'}
    for arguments in (['--help'], ['--workbench-only', '--models'], []):
        data = subprocess.check_output([*command, *arguments], env=env, cwd=tmp_path, timeout=30)
        assert json.loads(data) == arguments


def load_script(path):
    spec = importlib.util.spec_from_file_location('entry_point', ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def installer(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / 'scripts'))
    setup = load_script('scripts/setup.py')
    setup.ROOT = tmp_path
    setup.os = SimpleNamespace(name=os.name, environ={})
    setup.shutil = SimpleNamespace(which=lambda name: name)
    commands = []
    monkeypatch.setattr(setup.npm_install, 'install', lambda cmd, directory: commands.append(['npm-ci']))
    setup.run = lambda command, *rest: commands.append(command)
    return setup, commands


@pytest.mark.parametrize('args', [[], ['--workbench-only'], ['--workbench-only', '--models']])
def test_install_stages(installer, monkeypatch, args):
    setup, commands = installer
    monkeypatch.setattr(sys, 'argv', ['setup.py', *args])
    setup.main()
    assert ['npm-ci'] in commands
    assert any(c[-2:] == ['run', 'build'] for c in commands)
    assert any('--require-hashes' in c for c in commands)
    assert any('scripts/init_workspace.py' in c for c in commands)
    assert any('scripts/install_inspector.py' in c for c in commands) == ('--workbench-only' not in args)
    assert any('./Harness[models]' in c for c in commands) == ('--models' in args)


@pytest.mark.parametrize('stage, clue', [('scripts/requirements.lock', 'PyPI'),
                                        ('./Harness[models]', 'without --models'),
                                        ('scripts/install_inspector.py', 'scripts/install_inspector.py')])
def test_install_failure_names_the_recovery_step(installer, monkeypatch, stage, clue):
    setup, commands = installer
    args = ['--models'] if stage == './Harness[models]' else []
    monkeypatch.setattr(sys, 'argv', ['setup.py', *args])

    def fail_at(command, *rest):
        commands.append(command)
        if stage in command:
            raise subprocess.CalledProcessError(1, command)

    setup.run = fail_at
    with pytest.raises(SystemExit) as error:
        setup.main()
    assert clue in str(error.value)
    assert (['npm-ci'] in commands) == (stage == 'scripts/install_inspector.py')


def test_workbench_without_inspector_still_blocks_inspection(tmp_path, monkeypatch):
    monkeypatch.setattr(inspection, '__file__', str(tmp_path / 'Harness/printlab/inspection.py'))
    with pytest.raises(core.WorkflowError, match='install_inspector'):
        native.run_client(tmp_path, {}, 'inspect')


@pytest.mark.parametrize('error', [PermissionError(1, 'denied'), OSError(48, 'address in use')])
def test_listener_guidance_is_specific_to_permission_failures(tmp_path, monkeypatch, capsys, error):
    server = load_script('Harness/serve.py')
    monkeypatch.setattr(server, 'ROOT', tmp_path)
    monkeypatch.setattr(sys, 'argv', ['serve.py', 'studio', '--port', '54321'])
    monkeypatch.setenv('PRINTLAB_STUDIO_PORT', '8018')

    def refuse(host, port):
        raise error

    monkeypatch.setattr(server, 'listening_socket', refuse)
    with pytest.raises(SystemExit) as exit_status:
        server.main()
    assert exit_status.value.code == 1
    reason = capsys.readouterr().err
    assert ('network permissions' in reason) == isinstance(error, PermissionError)
    assert '--port' in reason
