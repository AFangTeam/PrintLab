from pathlib import Path
import pytest
from printlab import core, inspection


def test_install_uses_packaged_script_and_selected_workspace(tmp_path, monkeypatch):
    from subprocess import CompletedProcess
    workspace = tmp_path / 'Workspace 中文'
    monkeypatch.setattr(core, 'ROOT', workspace)
    calls = []

    def run(command, **kwargs):
        calls.append(command)
        return CompletedProcess(command, 0)

    monkeypatch.setattr(inspection.subprocess, 'run', run)
    monkeypatch.setattr(inspection, 'self_test', lambda: {'available': True, 'executed': False})
    assert inspection.install() == {'available': True, 'executed': False}
    command, = calls
    assert command[1:3] == ['-I', '-B']
    assert Path(command[-3]).samefile(Path(__file__).parents[2] / 'scripts/install_inspector.py')
    assert command[-2:] == ['--workspace', str(workspace)]


def test_failed_inspector_install_does_not_report_a_previous_success(monkeypatch):
    from subprocess import CompletedProcess
    monkeypatch.setattr(inspection.subprocess, 'run', lambda cmd, **kwargs: CompletedProcess(cmd, 1))
    monkeypatch.setattr(inspection, 'self_test', lambda: pytest.fail('old inspector should not be used'))
    with pytest.raises(core.WorkflowError, match='Could not install'):
        inspection.install()


def test_hash_bound_runtime_wins_over_launchd_path(tmp_path, monkeypatch):
    node=tmp_path/'node';node.write_text('synthetic executable');node.chmod(0o700)
    core.write_json(tmp_path/'native-toolchain.json',{'node':{'path':str(node),'sha256':core.digest(node)}})
    monkeypatch.setattr(inspection.shutil,'which',lambda _:pytest.fail('must not use broken PATH runtime'))
    assert inspection._find_node(tmp_path)==str(node)


@pytest.mark.parametrize('digest',['incorrect',None])
def test_changed_or_unbound_pinned_runtime_fails_closed(tmp_path, monkeypatch, digest):
    node=tmp_path/'node';node.write_text('synthetic executable');node.chmod(0o700)
    core.write_json(tmp_path/'native-toolchain.json',{'node':{'path':str(node),'sha256':digest}})
    monkeypatch.setattr(inspection.shutil,'which',lambda _:pytest.fail('must not hide changed pinned binary'))
    with pytest.raises(core.WorkflowError,match='binary changed'):inspection._find_node(tmp_path)


def test_no_pinned_runtime_keeps_portable_path_lookup(tmp_path, monkeypatch):
    monkeypatch.setattr(inspection.shutil,'which',lambda _:'/portable/node')
    assert inspection._find_node(tmp_path)=='/portable/node'


def test_missing_pinned_runtime_does_not_fall_back(tmp_path, monkeypatch):
    core.write_json(tmp_path/'native-toolchain.json', {'node': {'path': str(tmp_path/'missing'), 'sha256': 'missing'}})
    monkeypatch.setattr(inspection.shutil, 'which', lambda _: pytest.fail('must not fall back'))
    with pytest.raises(core.WorkflowError, match='unavailable'):
        inspection._find_node(tmp_path)
