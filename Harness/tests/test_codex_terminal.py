import base64
import json
from pathlib import Path
import subprocess
import sys

import pytest


pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="Native macOS Codex terminal")
HELPER = Path(__file__).resolve().parents[1] / "macos/codex_terminal.py"


@pytest.fixture
def fake_codex(tmp_path):
    executable = tmp_path / "codex"
    executable.write_text(
        f"#!{sys.executable}\n"
        """
import os
from pathlib import Path
import sys

assert "OPENAI_API_KEY" not in os.environ
assert "CODEX_ACCESS_TOKEN" not in os.environ
session = Path("connected")
if sys.argv[1:] == ["login", "status"]:
    print("Logged in using ChatGPT" if session.exists() else "Logged in using an API key")
elif sys.argv[1:] == ["login"]:
    assert os.isatty(0) and os.isatty(1)
    print("Simulated browser sign-in", flush=True)
    session.touch()
else:
    assert sys.argv[1:] == []
    assert os.isatty(0) and os.isatty(1)
    print("Codex ready", flush=True)
    print("Received", input())
    print("Size", *os.get_terminal_size())
""",
        encoding="utf-8",
    )
    executable.chmod(0o755)
    return executable


def open_process(executable, action):
    return subprocess.Popen(
        [sys.executable, "-B", str(HELPER), str(executable), action, "80", "24"],
        cwd=executable.parent, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
    )


def expect_output(worker, expected):
    # Use a timeout in the test process so an incorrect PTY cannot stall CI.
    import signal

    def timed_out(*_):
        raise TimeoutError(expected)

    previous = signal.signal(signal.SIGALRM, timed_out)
    signal.setitimer(signal.ITIMER_REAL, 8)
    received = b""
    try:
        while expected not in received:
            line = worker.stdout.readline()
            assert line, received
            frame = json.loads(line)
            if frame["type"] == "output":
                received += base64.b64decode(frame["data"])
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


def test_requires_chatgpt_login_and_relays_a_resizable_terminal(fake_codex, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-api-key")
    monkeypatch.setenv("CODEX_ACCESS_TOKEN", "test-access-token")
    with open_process(fake_codex, "terminal") as worker:
        output, _ = worker.communicate(timeout=8)
        assert json.loads(output)["state"] == "signed-out"

    with open_process(fake_codex, "login") as worker:
        try:
            expect_output(worker, b"Simulated browser sign-in")
            assert worker.wait(timeout=8) == 0
            assert json.loads(worker.stdout.read())["state"] == "connected"
        finally:
            if worker.poll() is None:
                worker.stdin.close()
                worker.wait(timeout=8)

    with open_process(fake_codex, "terminal") as worker:
        try:
            expect_output(worker, b"Codex ready")
            worker.stdin.write('{"type":"resize","cols":93,"rows":31}\n')
            worker.stdin.write('{"type":"input","data":"hello\\n"}\n')
            worker.stdin.flush()
            expect_output(worker, b"Size 93 31")
            assert worker.wait(timeout=8) == 0
            assert json.loads(worker.stdout.read())["state"] == "ended"
        finally:
            if worker.poll() is None:
                worker.stdin.close()
                worker.wait(timeout=8)
