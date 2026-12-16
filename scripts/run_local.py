"""Start the private local backend and companion for an explicitly allowed frontend."""

import argparse
import os
from pathlib import Path
import subprocess
import threading
import time
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]


def valid_origin(origin):
    parts = urlsplit(origin)
    local = parts.scheme == "http" and parts.hostname in {"localhost", "127.0.0.1"}
    remote = parts.scheme == "https" and bool(parts.hostname)
    return bool(
        (local or remote)
        and not (
            parts.path
            or parts.query
            or parts.fragment
            or parts.username
            or parts.password
            or "*" in origin
        )
    )


def python_in(directory):
    return (
        directory
        / ".venv"
        / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--origin",
        required=True,
        help="Exact frontend origin, e.g. https://your-project.vercel.app",
    )
    args = parser.parse_args()
    if not valid_origin(args.origin):
        parser.error(
            "Use an exact HTTPS origin or localhost HTTP origin, with no trailing slash."
        )
    backend = ROOT / "backend"
    companion = ROOT / "companion"
    backend_python = python_in(backend)
    companion_python = python_in(companion)
    if not backend_python.is_file() or not companion_python.is_file():
        parser.error(
            "Create and install backend and companion virtual environments first; see README."
        )
    env = os.environ.copy()
    origins = ",".join(
        dict.fromkeys([args.origin, "http://localhost:5173", "http://127.0.0.1:5173"])
    )
    env.update(
        {
            "DEMO_MODE": "false",
            "ALLOWED_ORIGINS": origins,
            "COMPANION_ALLOWED_ORIGINS": origins,
            "ENABLE_LOCAL_WORKFLOWS": "true",
        }
    )
    commands = [
        (
            "backend",
            [
                str(backend_python),
                "-m",
                "uvicorn",
                "app.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                "8000",
            ],
            backend,
        ),
        ("companion", [str(companion_python), "-u", "bridge.py"], companion),
    ]
    processes = []

    def stream(label, proc):
        for line in proc.stdout:
            print(f"[{label}] {line}", end="", flush=True)

    try:
        for label, command, cwd in commands:
            proc = subprocess.Popen(
                command,
                cwd=cwd,
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            processes.append((label, proc))
            threading.Thread(target=stream, args=(label, proc), daemon=True).start()
        print(
            "Local app starting. Open your frontend and enter the companion pairing code shown below. If using the hosted demo, first select Connect local app. Press Ctrl+C to stop.",
            flush=True,
        )
        while all(proc.poll() is None for _, proc in processes):
            time.sleep(0.5)
        for label, proc in processes:
            if proc.poll() is not None:
                print(f"{label} stopped (exit {proc.returncode}).", flush=True)
    except KeyboardInterrupt:
        print("Stopping local services…", flush=True)
    finally:
        for _, proc in processes:
            if proc.poll() is None:
                proc.terminate()
        for _, proc in processes:
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


if __name__ == "__main__":
    main()
