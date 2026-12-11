"""Private pipe protocol for the native app's Codex PTY."""
from __future__ import annotations

import base64
import errno
import fcntl
import json
import os
from pathlib import Path
import pty
import selectors
import signal
import struct
import subprocess
import sys
import termios
import time


def emit(kind, **values):
    print(json.dumps({"type": kind, **values}), flush=True)


def resize(fd, cols, rows):
    if type(cols) is int and type(rows) is int and 2 <= cols <= 1000 and 2 <= rows <= 1000:
        fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))


def prepare_environment(executable):
    env = os.environ.copy()
    # The ChatGPT entry point must not select an inherited API credential.
    for key in ("OPENAI_API_KEY", "CODEX_API_KEY", "CODEX_ACCESS_TOKEN"):
        env.pop(key, None)
    env["TERM"] = "xterm-256color"
    env["COLORTERM"] = "truecolor"
    env.setdefault("LC_CTYPE", "UTF-8")
    tools = Path(executable).resolve().parent.parent / "codex-path"
    if tools.is_dir():
        env["PATH"] = os.fspath(tools) + os.pathsep + env.get("PATH", os.defpath)
    return env


def login_state(executable, env):
    result = subprocess.run(
        [executable, "login", "status"], stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=10, env=env,
    )
    if result.returncode == 0:
        if b"Logged in using ChatGPT" in result.stdout:
            return "connected"
        return "other-login"
    return "signed-out" if b"not logged in" in result.stdout.lower() else "failed"


def stop_child(pid):
    for sig in (signal.SIGHUP, signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(pid, sig)
        except ProcessLookupError:
            pass
        for _ in range(10):
            try:
                if os.waitpid(pid, os.WNOHANG)[0]:
                    return
            except ChildProcessError:
                return
            time.sleep(.025)


def relay(fd, *, interactive):
    frames = b""
    pending = bytearray()
    os.set_blocking(fd, False)
    with selectors.DefaultSelector() as selector:
        selector.register(0, selectors.EVENT_READ)
        selector.register(fd, selectors.EVENT_READ)
        while True:
            for key, events in selector.select():
                if key.fd == 0:
                    data = os.read(0, 65536)
                    if not data:
                        return False
                    frames += data
                    while b"\n" in frames:
                        line, _, frames = frames.partition(b"\n")
                        try:
                            message = json.loads(line)
                        except (ValueError, UnicodeError):
                            continue
                        if not isinstance(message, dict):
                            continue
                        if message.get("type") == "resize":
                            resize(fd, message.get("cols"), message.get("rows"))
                        elif interactive and message.get("type") == "input" and isinstance(message.get("data"), str):
                            pending.extend(message["data"].encode("utf-8", errors="replace"))
                    if len(frames) > 131072 or len(pending) > 262144:
                        return False
                    selector.modify(fd, selectors.EVENT_READ | (selectors.EVENT_WRITE if pending else 0))
                else:
                    if events & selectors.EVENT_READ:
                        try:
                            data = os.read(fd, 8192)
                        except OSError as exc:
                            if exc.errno == errno.EIO:
                                return True  # The last writer closed the PTY.
                            raise
                        if not data:
                            return True
                        # A login can print a temporary sign-in link. Leave it
                        # with Codex, outside of the WebView and its scrollback.
                        if interactive:
                            emit("output", data=base64.b64encode(data).decode("ascii"))
                    if events & selectors.EVENT_WRITE and pending:
                        try:
                            del pending[:os.write(fd, pending)]
                        except BlockingIOError:
                            pass
                        if not pending:
                            selector.modify(fd, selectors.EVENT_READ)


def run_pty(argv, env, cols, rows, *, interactive=True):
    pid, fd = pty.fork()
    if pid == 0:
        try:
            resize(0, cols, rows)
            os.execve(argv[0], argv, env)
        except OSError:
            os.write(2, b"Unable to start Codex.\r\n")
        os._exit(127)
    exited = False
    try:
        if relay(fd, interactive=interactive):
            result = os.waitpid(pid, 0)[1]
            exited = True
            return os.waitstatus_to_exitcode(result)
        return -1
    finally:
        os.close(fd)
        if not exited:
            stop_child(pid)


def main():
    executable, action, cols, rows = sys.argv[1:]
    if not os.path.isfile(executable) or not os.access(executable, os.X_OK):
        emit("result", state="missing")
        return
    env = prepare_environment(executable)
    try:
        if action == "status":
            emit("result", state=login_state(executable, env))
        elif action == "login":
            result = run_pty([executable, "login"], env, int(cols), int(rows), interactive=False)
            success = result == 0 and login_state(executable, env) == "connected"
            emit("result", state="connected" if success else "login-failed")
        elif action in {"terminal", "resume"}:
            state = login_state(executable, env)
            if state != "connected":
                emit("result", state=state)
                return
            argv = [executable, "resume"] if action == "resume" else [executable]
            result = run_pty(argv, env, int(cols), int(rows))
            emit("result", state="ended" if result == 0 else "terminal-failed")
        else:
            emit("result", state="failed")
    except (OSError, subprocess.SubprocessError):
        emit("result", state="failed")


if __name__ == "__main__":
    main()
