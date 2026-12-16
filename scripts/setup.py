"""One-time setup on Windows, macOS or Linux: backend virtualenv + frontend packages."""

import subprocess
import sys
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
VENV = BACKEND / ".venv"
PYTHON = VENV / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
NPM = "npm.cmd" if sys.platform == "win32" else "npm"


def run(command, cwd):
    print("→", " ".join(map(str, command)), flush=True)
    subprocess.run(command, cwd=cwd, check=True)


def main():
    if sys.version_info < (3, 11):
        sys.exit("Python 3.11 or newer is required.")
    if not PYTHON.exists():
        venv.create(VENV, with_pip=True)
    run([str(PYTHON), "-m", "pip", "install", "--upgrade", "pip"], BACKEND)
    run([str(PYTHON), "-m", "pip", "install", "-r", "requirements.txt"], BACKEND)
    run([NPM, "install"], ROOT / "frontend")
    print("\nSetup complete. Start the app with:  python scripts/dev.py")


if __name__ == "__main__":
    main()
