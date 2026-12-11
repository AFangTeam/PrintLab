"""Start the packaged workbench without a source checkout or system Python."""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import sys
import threading
import uuid


BUNDLE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(BUNDLE / "Harness"), str(BUNDLE / "scripts")]


def link_workspace_cli(root):
    """Make the AGENTS.md command work even after moving the app in Finder."""
    cli = BUNDLE.parent / "bin/printlab"
    if not cli.is_file():
        return
    launcher = root / "Harness/bin/printlab"
    launcher.parent.mkdir(parents=True, exist_ok=True)
    try:
        launcher.symlink_to(cli)
    except FileExistsError:
        # A checkout or custom launcher belongs to the user. Retarget only
        # links previously created for the desktop bundle.
        if not launcher.is_symlink():
            return
        old = launcher.readlink()
        if old == cli or old.parts[-4:] != ("Contents", "Resources", "bin", "printlab"):
            return
        temp = launcher.with_name(f".printlab-{uuid.uuid4().hex}")
        try:
            temp.symlink_to(cli)
            temp.replace(launcher)
        finally:
            temp.unlink(missing_ok=True)


def initialize(root):
    from init_workspace import main as init_workspace, write_new
    from printlab.core import lock

    with lock("desktop-initialize"):
        template = BUNDLE / "WorkspaceTemplate"
        for source in template.rglob("*"):
            if source.is_file():
                destination = root / source.relative_to(template)
                destination.parent.mkdir(parents=True, exist_ok=True)
                try:
                    with destination.open("xb") as output, source.open("rb") as input_file:
                        shutil.copyfileobj(input_file, output)
                except FileExistsError:
                    continue
        init_workspace(root, quiet=True)
        link_workspace_cli(root)
        write_new(root / "Library/References/favorites.json", {"items": []})


def desktop_url(root):
    """Only use the advertised loopback port while this workspace has a live server lock."""
    import portalocker

    try:
        with (root / "Runtime/locks/desktop-server.lock").open("r", encoding="ascii") as handle:
            try:
                portalocker.lock(handle, portalocker.LOCK_SH | portalocker.LOCK_NB)
            except portalocker.exceptions.AlreadyLocked:
                port = int(handle.read(16))
                if 0 < port <= 65535:
                    return f"http://127.0.0.1:{port}"
    except (OSError, ValueError, portalocker.exceptions.LockException):
        pass
    return ""


def serve(root, port_file):
    import portalocker
    import uvicorn
    from serve import listening_socket

    lock_path = root / "Runtime/locks/desktop-server.lock"
    with portalocker.Lock(lock_path, timeout=0, fail_when_locked=True) as lock:
        with listening_socket("127.0.0.1", 0) as listener:
            port = listener.getsockname()[1]
            os.environ["PRINTLAB_STUDIO_PORT"] = str(port)
            os.environ["PRINTLAB_STUDIO_DIST"] = str(BUNDLE / "Harness/studio/dist")
            server = uvicorn.Server(uvicorn.Config(
                "printlab.api:app", host="127.0.0.1", port=port, loop="asyncio", proxy_headers=False
            ))

            def monitor_parent():
                os.read(sys.stdin.fileno(), 1)
                server.should_exit = True

            threading.Thread(target=monitor_parent, daemon=True).start()
            ready = port_file.with_suffix(".tmp")
            ready.write_text(str(port), encoding="ascii")
            ready.replace(port_file)
            lock.truncate(0)
            lock.write(str(port))
            lock.flush()
            server.run(sockets=[listener])
        # Hold the workspace lock until a submission already in progress has
        # finished recording its outcome, even when the window has been quit.
        for worker in threading.enumerate():
            if worker.name == "printlab-workbench-send":
                worker.join()


def main():
    mode, directory, *arguments = sys.argv[1:]
    root = Path(directory).resolve()
    os.environ["PRINTLAB_ROOT"] = str(root)
    initialize(root)
    if mode == "serve":
        serve(root, Path(arguments[0]))
    elif mode == "cli":
        from printlab.cli import main as cli

        return cli(arguments, studio_url=desktop_url(root))
    else:
        raise SystemExit("Unknown PrintLab desktop mode")


if __name__ == "__main__":
    sys.exit(main())
