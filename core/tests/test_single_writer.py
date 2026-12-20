"""One writer per data directory, proven across real processes (ENV-003).

File locks are advisory and per-handle, so an in-process test proves nothing. These tests
spawn a second interpreter, which is the actual failure mode a double launch produces.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from app.runtime import DataDirLock

CORE_ROOT = Path(__file__).resolve().parents[1]

CHILD_SCRIPT = """
import sys
from pathlib import Path

from app.runtime import DataDirInUse, DataDirLock

try:
    DataDirLock(Path(sys.argv[1])).acquire()
except DataDirInUse as exc:
    print("BLOCKED", exc)
    raise SystemExit(3) from exc
print("ACQUIRED")
"""


def run_child(data_dir: Path) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(CORE_ROOT)
    env.pop("DUSHU_LAUNCH_TOKEN", None)
    return subprocess.run(
        [sys.executable, "-c", CHILD_SCRIPT, str(data_dir)],
        capture_output=True,
        text=True,
        env=env,
        timeout=60,
        check=False,
    )


def test_second_process_is_blocked_while_the_first_holds_the_lock(tmp_path):
    holder = DataDirLock(tmp_path)
    holder.acquire()
    try:
        result = run_child(tmp_path)
    finally:
        holder.release()

    assert result.returncode == 3, (result.returncode, result.stdout, result.stderr)
    assert "BLOCKED" in result.stdout
    assert str(os.getpid()) in result.stdout, "the refusal should name the owning pid"


def test_lock_is_available_once_the_holder_releases_it(tmp_path):
    holder = DataDirLock(tmp_path)
    holder.acquire()
    holder.release()

    result = run_child(tmp_path)
    assert result.returncode == 0, (result.returncode, result.stdout, result.stderr)
    assert "ACQUIRED" in result.stdout


def test_stale_lock_from_a_dead_process_does_not_block_startup(tmp_path):
    crashed = run_child(tmp_path)
    assert crashed.returncode == 0, crashed.stderr

    # The owner exited without releasing; an OS-held lock disappears with the process, so a
    # restart must succeed rather than demand manual cleanup.
    restarted = DataDirLock(tmp_path)
    restarted.acquire()
    assert restarted.held
    restarted.release()


def test_the_pid_file_is_diagnostic_only(tmp_path):
    holder = DataDirLock(tmp_path)
    holder.acquire()
    try:
        assert (tmp_path / ".core.pid").read_text(encoding="utf-8").strip() == str(os.getpid())
        # An empty lock file: the byte lock, not the file contents, is the authority.
        assert (tmp_path / ".core.lock").stat().st_size == 0
    finally:
        holder.release()
    assert not (tmp_path / ".core.pid").exists()
