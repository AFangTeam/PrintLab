"""Exercise an installed DMG and the macOS WebKit bridge in disposable workspaces."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import hashlib
from http.cookiejar import CookieJar
import json
import os
from pathlib import Path
import plistlib
import re
import signal
import subprocess
import tempfile
import time
from urllib.request import build_opener, HTTPCookieProcessor, ProxyHandler, Request
import uuid


ROOT = Path(__file__).resolve().parents[1]


def run(*args, **kwargs):
    return subprocess.check_output(args, **kwargs)


def wait_for(check, label, seconds=30):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        value = check()
        if value:
            return value
        time.sleep(.1)
    raise AssertionError(f"Timed out waiting for {label}")


def install(dmg, temp):
    mount = temp / "Mounted Image"
    mount.mkdir()
    run("hdiutil", "verify", dmg)
    attached = plistlib.loads(run("hdiutil", "attach", dmg, "-readonly", "-nobrowse",
                                  "-mountpoint", mount, "-plist"))
    device = next(item["dev-entry"] for item in attached["system-entities"] if item.get("mount-point"))
    app = temp / "Fresh Installation" / "PrintLab.app"
    try:
        assert (mount / "Applications").readlink() == Path("/Applications")
        assert (mount / "Read Me.txt").is_file()
        app.parent.mkdir()
        run("ditto", mount / "PrintLab.app", app)
    finally:
        run("hdiutil", "detach", device)
    run("codesign", "--verify", "--deep", "--strict", app)
    info = plistlib.loads((app / "Contents/Info.plist").read_bytes())
    assert "PrintLabWorkspace" not in info
    resources = app / "Contents/Resources"
    seed = resources / "Workbench/WorkspaceTemplate"
    for name in ("Project", "Runtime", "Context/profile.md", "Library/Devices"):
        assert not (seed / name).exists()
    assert all(path.name.endswith(".example") for path in (seed / "config").iterdir())
    for name in ("AGENTS.md", "README.zh-CN.md", ".agents/skills/printlab/SKILL.md", "Harness/macos/README.md"):
        assert (seed / name).is_file(), name
    assert (resources / "Notices/LICENSE.md").is_file()
    assert (resources / "Notices/Codex/LICENSE").is_file()
    for name in ("three", "@xterm/xterm", "@xterm/addon-fit"):
        assert any((resources / "Notices/web" / name).glob("*/LICENSE*")), name
    print("Verified disk image, application signature, workspace seed and notices.", flush=True)
    return app, info


def isolated_environment(temp, workspace):
    scratch = temp / "Scratch"
    scratch.mkdir(exist_ok=True)
    codex_home = temp / "Test Codex Home"
    codex_home.mkdir(exist_ok=True)
    (codex_home / "config.toml").write_text('cli_auth_credentials_store = "file"\n')
    env = {k: os.environ[k] for k in ("HOME", "USER", "LOGNAME", "LANG") if k in os.environ}
    return {**env, "PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "TMPDIR": str(scratch) + "/",
            "PRINTLAB_DESKTOP_WORKSPACE": str(workspace), "CODEX_HOME": str(codex_home)}


@contextmanager
def launched(executable, env, temp):
    log = Path(env["PRINTLAB_DESKTOP_WORKSPACE"]) / "Runtime/logs/desktop.log"
    offset = log.stat().st_size if log.is_file() else 0

    def lines():
        return log.read_bytes()[offset:].decode(errors="replace") if log.is_file() else ""

    def port():
        assert process.poll() is None, "The standalone app quit before loading the workbench"
        current = lines()
        if not re.search(r'GET /assets/index-.*\.js HTTP/1\.1" 200', current):
            return None
        pid = re.search(r"Started server process \[(\d+)\]", current)[1]
        sockets = run("/usr/sbin/lsof", "-anP", "-p", pid, "-iTCP", "-sTCP:LISTEN", text=True)
        listeners = re.findall(r"TCP (.+?):(\d+) \(LISTEN\)", sockets)
        assert len(listeners) == 1 and listeners[0][0] == "127.0.0.1", "Expected a loopback-only listener"
        return listeners[0][1]

    process = subprocess.Popen([executable], cwd=temp, env=env)
    try:
        yield "http://127.0.0.1:" + wait_for(port, "the installed app to load JavaScript in WebKit")
    finally:
        if process.poll() is None:
            process.terminate()
        process.wait(timeout=10)
        if "Started server process" in lines():
            wait_for(lambda: "Finished server process" in lines(), "the server to stop")


def verify_installation(app, version, temp, install_inspector=False):
    workspace = temp / "Empty Workspace 中文"
    env = isolated_environment(temp, workspace)
    executable = app / "Contents/MacOS/PrintLab"
    cli = workspace / "Harness/bin/printlab"
    resources = app / "Contents/Resources"
    codex = run(resources / "Codex/bin/codex", "--version", env=env, text=True).strip()
    assert codex.startswith("codex-cli ") and codex.split()[-1] in (resources / "Notices/Codex/SOURCE").read_text()
    http = build_opener(ProxyHandler({}), HTTPCookieProcessor(CookieJar()))

    def get(path):
        with http.open(base + path, timeout=8) as response:
            return json.load(response)

    def command(*args):
        without_override = {k: v for k, v in env.items() if k != "PRINTLAB_DESKTOP_WORKSPACE"}
        return json.loads(run(cli, *args, cwd=workspace, env=without_override))

    with launched(executable, env, temp) as base:
        assert get("/api/health")["version"] == version
        overview = get("/api/overview")
        assert not overview["projects"] and overview["device"]["state"] == "unconfigured"
        manager = overview["print_manager_url"]
        with http.open(base + "/api/print-manager/home", timeout=8) as response:
            if manager:
                assert response.url == manager + "/"
                assert re.search(rb"<title>\s*Bambuddy\s*</title>", response.read(32768), re.I)
            else:
                assert response.url == base + "/#/device"
        config_file = workspace / "Runtime/config.json"
        config = json.loads(config_file.read_text())
        assert config["printer_id"] is None
        config["bambuddy_url"] = "http://127.0.0.1:1"
        config_file.write_text(json.dumps(config))
        assert get("/api/overview")["print_manager_url"] is None
        with http.open(base + "/api/print-manager/home", timeout=5) as response:
            assert response.url == base + "/#/device"
        token = get("/api/prepared/session")["csrf_token"]
        payload = {"request_id": str(uuid.uuid4()), "name": "DMG 测试", "kind": "functional",
                   "summary": "Temporary test", "brief": "Disposable fixture, no printer."}
        request = Request(base + "/api/projects", data=json.dumps(payload).encode(),
                          headers={"Origin": base, "Content-Type": "application/json", "X-PrintLab-CSRF": token})
        with http.open(request, timeout=8) as response:
            pid = json.load(response)["id"]
        context = command("context", pid)
        assert context["project_id"] == pid
        assert command("preview", pid)["studio_url"] == f"{base}/#/projects/{pid}"
        brief = next(row["text"] for row in context["documents"] if row["path"].endswith("/brief.md"))
        assert payload["name"] in brief and payload["brief"] in brief
        note = (f"PrintLab {version} DMG verification. Synthetic project created in the installed workbench. "
                "Verified the manager fallback and packaged workspace CLI. No printer configured. "
                "Next check is reopening the project after restart.")
        handoff = command("handoff", pid, "--note", note)
        assert Path(handoff["path"]).resolve(strict=True).is_relative_to(workspace.resolve())
        assert any(note in row.get("text", "") for row in command("context", pid)["documents"])
        bad = subprocess.run([cli, "context", "P999"], env=env, cwd=workspace, capture_output=True)
        assert bad.returncode == 2, "A CLI error must propagate through the packaged launcher"

    assert command("preview", pid)["studio_url"] is None
    if install_inspector:
        # An older workspace may already have its own installer and stale lockfile.
        old = workspace / "scripts/inspector-dependencies/package-lock.json"
        old.parent.mkdir(parents=True, exist_ok=True)
        old.write_text("previous workspace lockfile")
        env["PATH"] = os.environ["PATH"]
        try:
            inspection = command("install-inspector")
            assert inspection["available"] and inspection["executed"] is False
            current = resources / "Workbench/scripts/inspector-dependencies/package-lock.json"
            installed = workspace / "Runtime/third-party/bambu-inspector/package-lock.json"
            assert installed.read_bytes() == current.read_bytes()
            assert old.read_text() == "previous workspace lockfile"
            assert command("doctor")["offline_inspector"]["available"]
            run("codesign", "--verify", "--deep", "--strict", app)
            print("Verified optional inspector, workspace preservation and app signature.", flush=True)
        finally:
            env["PATH"] = "/usr/bin:/bin:/usr/sbin:/sbin"
    # Model a Finder move or upgrade leaving an old workspace symlink behind.
    assert cli.is_symlink()
    cli.unlink()
    cli.symlink_to(temp / "Previous Copy.app/Contents/Resources/bin/printlab")
    with launched(executable, env, temp) as base:
        assert get("/api/projects")["projects"][0]["id"] == pid
        assert json.loads(config_file.read_text()) == config
        assert cli.samefile(resources / "bin/printlab")
        assert command("context", pid)["project_id"] == pid
        assert command("preview", pid)["studio_url"] == f"{base}/#/projects/{pid}"
    print("Verified WebKit startup, project, CLI handoff, shutdown, restart and saved configuration.", flush=True)
    return {"version": version, "codex": codex, "live_manager": bool(manager), "offline_fallback": True,
            "offline_inspector": install_inspector}


# Only the test application's CLI link is substituted. No browser login or API call is made.
FIXTURE = """#!/bin/sh
set -eu
if [ "${1:-}" = login ]; then
    if [ "${2:-}" = status ]; then
        if [ -f Runtime/test-login ]; then echo 'Logged in using ChatGPT'; exit 0; fi
        echo 'Not logged in'; exit 1
    fi
    touch Runtime/test-login
    exit 0
fi
stty -icanon -echo
# Mirror the mode request the CLI makes before drawing its screen.
printf '\\033[?2026$p'
reply=$(dd bs=1 count=11 2>/dev/null)
test "$reply" = "$(printf '\\033[?2026;2$y')"
printf 'Codex fixture ready\\r\\n'
dd bs=1 count=1 >/dev/null 2>&1
printf 'Draft received\\r\\n'
cat >/dev/null
"""


def verify_bridge(app, info, temp, existing_codex):
    # Use a test-only Swift entry point with the production delegate, WebKit, helper and packaged UI.
    qa = temp / "Tests.app/Contents"
    exe = qa / "MacOS/Smoke"
    exe.parent.mkdir(parents=True)
    identifier = "org.printlab.smoke." + uuid.uuid4().hex
    info = {**info, "CFBundleIdentifier": identifier, "CFBundleExecutable": "Smoke",
            "CFBundleName": "PrintLab QA", "CFBundleDisplayName": "PrintLab QA"}
    (qa / "Info.plist").write_bytes(plistlib.dumps(info))
    resources = qa / "Resources"
    resources.mkdir()
    original = app / "Contents/Resources"
    for name in ("Python", "Workbench", "bin", "Codex"):
        (resources / name).symlink_to(original / name)
    swift = ["xcrun", "swiftc", "-parse-as-library", "-framework", "AppKit", "-framework", "WebKit"]
    run(*swift, "-enable-testing", "-emit-library", "-emit-module", "-module-name", "PrintLabDesktop",
        ROOT / "Harness/macos/PrintLab.swift", ROOT / "Harness/macos/CodexConsole.swift",
        "-emit-module-path", temp / "PrintLabDesktop.swiftmodule", "-o", temp / "libPrintLabDesktop.dylib")
    run(*swift, "-I", temp, "-L", temp, "-lPrintLabDesktop", ROOT / "Harness/tests/DesktopSmoke.swift", "-o", exe)
    env = isolated_environment(temp, temp / "Native Test Workspace")

    def check(mode):
        session = {**env, "PRINTLAB_TEST_MODE": mode}
        if mode == "existing":
            session.pop("CODEX_HOME")
            if "CODEX_HOME" in os.environ:
                session["CODEX_HOME"] = os.environ["CODEX_HOME"]
        print(f"Running native WebKit check ({mode})", flush=True)
        log = Path(session["PRINTLAB_DESKTOP_WORKSPACE"]) / "Runtime/logs/desktop.log"
        with subprocess.Popen([exe], env=session, cwd=temp) as runner:
            try:
                if mode == "signed-out":
                    # Only interrupt our own disposable test server, once the page is ready.
                    marker = temp / "restart-request"
                    wait_for(lambda: marker.exists() or runner.poll() is not None, "test restart request")
                    assert marker.exists()
                    pid = int(re.findall(r"Started server process \[(\d+)\]", log.read_text())[-1])
                    assert int(run("/bin/ps", "-o", "ppid=", "-p", str(pid))) == runner.pid
                    os.kill(pid, signal.SIGTERM)
                if runner.wait(timeout=80):
                    raise AssertionError(f"Native workbench check failed ({mode})")
            finally:
                if runner.poll() is None:
                    runner.terminate()
        wait_for(lambda: log.read_text().count("Finished server process") ==
                 log.read_text().count("Started server process"), "shutdown after native test")

    try:
        check("signed-out")
        check("preferences")
        if existing_codex:
            check("existing")
        (resources / "Codex").unlink()
        fixture = resources / "Codex/bin/codex"
        fixture.parent.mkdir(parents=True)
        fixture.write_text(FIXTURE)
        fixture.chmod(0o755)
        check("fixture")
    finally:
        subprocess.run(["defaults", "delete", identifier], stderr=subprocess.DEVNULL)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dmg", type=Path)
    parser.add_argument("--existing-codex", action="store_true",
                        help="Also open the bundled CLI with an existing ChatGPT login. No input is sent.")
    parser.add_argument("--install-inspector", action="store_true",
                        help="Install the separate npm inspector in the disposable workspace and test a file.")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run without -O to enable verification assertions.")
    dmg = args.dmg.resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix="PrintLab DMG verification ") as directory:
        temp = Path(directory).resolve()
        app, info = install(dmg, temp)
        result = verify_installation(app, info["CFBundleShortVersionString"], temp, args.install_inspector)
        verify_bridge(app, info, temp, args.existing_codex)
        run("codesign", "--verify", "--deep", "--strict", app)
    with dmg.open("rb") as image:
        result["sha256"] = hashlib.file_digest(image, "sha256").hexdigest()
    result.update(native_webkit=True, simulated_login=True, existing_codex=args.existing_codex)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
