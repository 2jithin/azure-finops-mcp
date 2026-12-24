import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parents[1]
TRANSCRIPT = ROOT / "docs" / "demo-transcript.txt"


def test_the_demo_prints_exactly_the_committed_transcript():
    completed = subprocess.run(
        [sys.executable, str(ROOT / "examples" / "demo_client.py")],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )

    assert completed.returncode == 0, completed.stderr
    assert completed.stdout == TRANSCRIPT.read_text(encoding="utf-8")


def test_the_readme_shows_the_committed_transcript_verbatim():
    transcript = TRANSCRIPT.read_text(encoding="utf-8").strip()
    assert transcript in (ROOT / "README.md").read_text(encoding="utf-8")
