"""Run the offline test suites from a clean checkout."""
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]

def main():
    env = dict(os.environ, PYTHON=sys.executable, PYTHONDONTWRITEBYTECODE="1")
    commands = [[sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests"]]
    for suite in ("selection", "attachments", "sync_ui", "followups", "sending", "interface", "writing", "meaning", "scroll", "events", "contacts", "dark"):
        commands.append(["node", f"tests/{suite}.cjs"])
    for command in commands:
        print("Running", *command, flush=True)
        subprocess.run(command, cwd=ROOT, env=env, check=True)

if __name__ == "__main__":
    main()
