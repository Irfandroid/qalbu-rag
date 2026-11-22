import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_sync_module_has_a_runnable_cli():
    result = subprocess.run(
        [sys.executable, "-m", "scripts.kemenag.sync", "--nope"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=60,
    )

    assert result.returncode == 2
    assert "unrecognized arguments" in result.stderr
