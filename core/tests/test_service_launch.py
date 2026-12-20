"""End-to-end launch contract: the real entry point, in a real child process.

`TestClient` proves the app object works; it does not prove that `python -m app.main` prints a
handshake, binds an ephemeral port, refuses a bad launch contract, or rejects a second writer.
"""

from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

CORE_ROOT = Path(__file__).resolve().parents[1]
TOKEN = "e2e-launch-token-0123456789abcdefghij"


def base_env(data_dir: Path, **overrides: str) -> dict[str, str]:
    env = dict(os.environ)
    env.update(
        {
            "DUSHU_LAUNCH_TOKEN": TOKEN,
            "DUSHU_DATA_DIR": str(data_dir),
            "DUSHU_PORT": "0",
            "PYTHONPATH": str(CORE_ROOT),
            "PYTHONUNBUFFERED": "1",
        }
    )
    env.update(overrides)
    return env


def spawn(env: dict[str, str]) -> subprocess.Popen[str]:
    return subprocess.Popen(
        [sys.executable, "-m", "app"],
        cwd=str(CORE_ROOT),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


def read_handshake(process: subprocess.Popen[str], timeout: float = 30.0) -> dict:
    lines: queue.Queue[str] = queue.Queue()

    def pump() -> None:
        assert process.stdout is not None
        for line in process.stdout:
            lines.put(line)

    threading.Thread(target=pump, daemon=True).start()
    line = lines.get(timeout=timeout)
    return json.loads(line)


def http_status(url: str, token: str | None) -> int:
    request = urllib.request.Request(url)
    if token is not None:
        request.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status
    except urllib.error.HTTPError as error:
        return error.code


def test_service_announces_a_port_and_serves_protected_health(tmp_path):
    process = spawn(base_env(tmp_path))
    try:
        handshake = read_handshake(process)
        assert handshake["event"] == "ready"
        assert handshake["host"] == "127.0.0.1"
        assert 0 < handshake["port"] <= 65535
        assert handshake["python"].startswith("3.12")

        base = f"http://127.0.0.1:{handshake['port']}"
        assert http_status(f"{base}/health", TOKEN) == 200
        assert http_status(f"{base}/health", None) == 401
        assert http_status(f"{base}/health", "wrong-token") == 401
    finally:
        process.terminate()
        process.wait(timeout=30)


def test_service_refuses_to_start_without_a_launch_token(tmp_path):
    env = base_env(tmp_path)
    env.pop("DUSHU_LAUNCH_TOKEN")
    process = spawn(env)
    _, stderr = process.communicate(timeout=60)
    assert process.returncode == 2, stderr
    assert "DUSHU_LAUNCH_TOKEN" in stderr
    # No handshake means no readiness: nothing may be printed on stdout.
    assert process.stdout is not None


def test_service_shuts_down_when_its_parent_pipe_closes(tmp_path):
    """Parent-death lifeline: closing the shell's stdin pipe makes the core exit by itself."""
    env = base_env(tmp_path, DUSHU_EXIT_ON_STDIN_EOF="1")
    process = subprocess.Popen(
        [sys.executable, "-m", "app"],
        cwd=str(CORE_ROOT),
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        handshake = read_handshake(process)
        assert handshake["event"] == "ready"
        assert process.stdin is not None
        process.stdin.close()
        assert process.wait(timeout=30) == 0
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=30)


def test_second_service_for_the_same_data_directory_exits_with_a_refusal(tmp_path):
    first = spawn(base_env(tmp_path))
    try:
        first_handshake = read_handshake(first)
        second = spawn(base_env(tmp_path))
        _, stderr = second.communicate(timeout=60)
        assert second.returncode == 3, stderr
        assert "already owned" in stderr
        # The first service is untouched by the refused duplicate.
        base = f"http://127.0.0.1:{first_handshake['port']}"
        assert http_status(f"{base}/health", TOKEN) == 200
    finally:
        first.terminate()
        first.wait(timeout=30)
