"""
entrypoint.sh: the read-only commands (--validate, --preview) must not change
file ownership. Everything else keeps the old behaviour.
"""
import os
import stat
import subprocess
from pathlib import Path

import pytest

ENTRYPOINT = Path(__file__).resolve().parents[2] / "entrypoint.sh"


def run_entrypoint(tmp_path: Path, args: list[str], puid: str = "1001") -> list[str]:
    """Run the script with stubbed system commands and return the calls they saw."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "calls.log"
    stubs = {
        "id": 'echo 1000',
        "groupmod": 'echo "groupmod $*" >> "$LOG"',
        "usermod": 'echo "usermod $*" >> "$LOG"',
        "chown": 'echo "chown $*" >> "$LOG"',
        "gosu": 'echo "gosu $*" >> "$LOG"',
    }
    for name, body in stubs.items():
        stub = bin_dir / name
        stub.write_text(f"#!/bin/sh\n{body}\n")
        stub.chmod(stub.stat().st_mode | stat.S_IEXEC)
    env = {"PATH": f"{bin_dir}:{os.environ['PATH']}", "LOG": str(log), "PUID": puid, "PGID": puid}
    subprocess.run(["sh", str(ENTRYPOINT), *args], env=env, check=True)
    return log.read_text().splitlines()


class TestEntrypoint:
    def test_normal_start_still_changes_ownership(self, tmp_path):
        calls = run_entrypoint(tmp_path, ["python3", "-m", "src.main"])
        assert "chown -R appuser:appuser /app" in calls
        assert "usermod -o -u 1001 appuser" in calls
        assert calls[-1] == "gosu appuser python3 -m src.main"

    @pytest.mark.parametrize("flag", ["--validate", "--preview"])
    def test_read_only_commands_do_not_change_ownership(self, tmp_path, flag):
        calls = run_entrypoint(tmp_path, ["python3", "-m", "src.main", flag, "--json"])
        assert [c for c in calls if c.startswith("chown")] == []
        # They still run as the configured user
        assert "usermod -o -u 1001 appuser" in calls
        assert calls[-1] == f"gosu appuser python3 -m src.main {flag} --json"
