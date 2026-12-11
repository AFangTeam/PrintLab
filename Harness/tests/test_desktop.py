"""Check the desktop workspace launcher without starting a GUI or a printer."""
import importlib.util
import json
from pathlib import Path
import sys

import portalocker
import pytest

from printlab import cli, core


@pytest.fixture
def desktop(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "path", sys.path.copy())
    spec = importlib.util.spec_from_file_location("desktop", Path(__file__).parents[1] / "macos/desktop.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.BUNDLE = tmp_path / "Applications/PrintLab.app/Contents/Resources/Workbench"
    return module


def test_cli_preview_uses_the_workbench_project_route(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(core, "ROOT", tmp_path)
    core.new_project("Studio preview")
    core.write_json(tmp_path / "Runtime/config.json", {"studio_url": "http://localhost:18018/"})
    assert cli.main(["preview", "P001"]) == 0
    assert json.loads(capsys.readouterr().out)["studio_url"] == "http://localhost:18018/#/projects/P001"
    assert cli.main(["preview", "P001"], studio_url="") == 0
    assert json.loads(capsys.readouterr().out)["studio_url"] is None


@pytest.mark.skipif(sys.platform == "win32", reason="The desktop launcher uses macOS links and POSIX locks")
def test_desktop_preview_never_uses_a_stale_port(desktop, tmp_path):
    path = tmp_path / "Runtime/locks/desktop-server.lock"
    path.parent.mkdir(parents=True)
    assert desktop.desktop_url(tmp_path) == ""
    with portalocker.Lock(path, timeout=0) as handle:
        for text, expected in [("wrong", ""), ("65536", ""), ("43210", "http://127.0.0.1:43210")]:
            handle.truncate(0)
            handle.write(text)
            handle.flush()
            assert desktop.desktop_url(tmp_path) == expected
    assert desktop.desktop_url(tmp_path) == ""


@pytest.mark.skipif(sys.platform == "win32", reason="The desktop launcher uses macOS symbolic links")
def test_desktop_link_follows_moves_and_preserves_custom_launchers(desktop, tmp_path):
    cli = desktop.BUNDLE.parent / "bin/printlab"
    cli.parent.mkdir(parents=True)
    cli.touch()
    root = tmp_path / "PrintLab 工作空间"
    link = root / "Harness/bin/printlab"
    desktop.link_workspace_cli(root)
    assert link.samefile(cli)
    link.unlink()
    link.symlink_to(tmp_path / "Old Copy.app/Contents/Resources/bin/printlab")
    desktop.link_workspace_cli(root)
    assert link.samefile(cli)
    link.unlink()
    link.symlink_to(tmp_path / "custom")
    desktop.link_workspace_cli(root)
    assert link.readlink() == tmp_path / "custom"
    link.unlink()
    link.write_text("custom launcher")
    desktop.link_workspace_cli(root)
    assert link.read_text() == "custom launcher"
