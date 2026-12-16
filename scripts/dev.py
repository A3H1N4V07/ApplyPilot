"""Run the backend (port 8000) and frontend (port 5173) together. Ctrl+C stops both.

Backend port: 8000 by default. If Windows reports "WinError 10013" (port reserved or in use), set
BACKEND_PORT=8100 in backend/.env; the frontend and Gmail redirect follow it automatically.
Add http://localhost:<port>/v1/email/gmail/callback to your Google OAuth client if you change it.

By default the frontend is built once and served as static files, so the page never reloads by itself while you test.
Add --hmr to use the live-reload dev server instead when you are editing the frontend (it reloads the page when the tab was in the background).

Settings come from backend/.env if it exists (KEY=value per line), for example:
    LLM_API_KEY=...
    LLM_MODEL=...
    GOOGLE_CLIENT_ID=...
    GOOGLE_CLIENT_SECRET=...
"""

import os
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
PYTHON = BACKEND / ".venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
NPM = "npm.cmd" if sys.platform == "win32" else "npm"


def read_env_file(path: Path) -> dict:
    values = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def stream(label, process):
    for line in process.stdout:
        print(f"[{label}] {line}", end="", flush=True)


def main():
    if not PYTHON.exists():
        sys.exit("Run  python scripts/setup.py  first.")
    env = {**os.environ, **read_env_file(BACKEND / ".env")}
    port = env.get("BACKEND_PORT", "8000")
    if not port.isdigit() or not 1024 <= int(port) <= 65535:
        sys.exit("BACKEND_PORT must be a number between 1024 and 65535.")
    env.setdefault("AUTH_MODE", "local")
    env.setdefault("GOOGLE_REDIRECT_URI", f"http://localhost:{port}/v1/email/gmail/callback")
    env.setdefault("ALLOWED_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")
    hmr = "--hmr" in sys.argv
    frontend_env = {**env, "VITE_API_URL": f"http://localhost:{port}"}
    if not hmr:
        print("Building the frontend (add --hmr for the live-reload dev server)...", flush=True)
        if subprocess.run([NPM, "run", "build"], cwd=ROOT / "frontend", env=frontend_env).returncode != 0:
            sys.exit("The frontend build failed. Run  python scripts/setup.py  and try again.")
    processes = [
        ("backend", subprocess.Popen([str(PYTHON), "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", port, "--reload"],
                                     cwd=BACKEND, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")),
        ("frontend", subprocess.Popen([NPM, "run", "dev" if hmr else "preview", "--", "--port", "5173", "--strictPort"],
                                      cwd=ROOT / "frontend", env=frontend_env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")),
    ]
    for label, process in processes:
        threading.Thread(target=stream, args=(label, process), daemon=True).start()
    print(f"ApplyPilot is starting (backend port {port}). Open http://localhost:5173  (Ctrl+C to stop)", flush=True)
    try:
        while all(process.poll() is None for _, process in processes):
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        for _, process in processes:
            if process.poll() is None:
                process.terminate()
        for _, process in processes:
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()


if __name__ == "__main__":
    main()
