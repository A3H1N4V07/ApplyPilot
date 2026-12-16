"""Local-only bridge for read-only mock inspection via MCP over stdio."""

import asyncio
import atexit
import hmac
import json
import os
import secrets
import subprocess
import threading
import queue
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from mcp import ClientSession, stdio_client
from mcp.client.stdio import StdioServerParameters

TOKEN = secrets.token_urlsafe(32)


def load_origins():
    raw = os.getenv(
        "COMPANION_ALLOWED_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
    )
    origins = {value.strip() for value in raw.split(",") if value.strip()}
    if not origins:
        raise ValueError("Configure at least one allowed origin.")
    for origin in origins:
        parts = urlsplit(origin)
        local = parts.scheme == "http" and parts.hostname in {"localhost", "127.0.0.1"}
        remote = parts.scheme == "https" and parts.hostname is not None
        if (
            not (local or remote)
            or parts.username
            or parts.password
            or parts.path
            or parts.query
            or parts.fragment
            or "*" in origin
        ):
            raise ValueError(
                "Allowed origins must be exact HTTPS origins or localhost HTTP origins."
            )
    return origins


ALLOWED_ORIGINS = load_origins()
FILL_FILE = str(Path(__file__).with_name("fill_mock.py").resolve())
JOB_FILE = str(Path(__file__).with_name("interactive_job.py").resolve())
INTERACTIVE_FILE = str(Path(__file__).with_name("interactive_form.py").resolve())
INTERACTIVE_LOCK = threading.Lock()
interactive_process = None
interactive_kind = None
SERVER_FILE = str(Path(__file__).with_name("server.py").resolve())


async def inspect(tool="inspect_mock_form", arguments=None):
    params = StdioServerParameters(
        command=sys.executable,
        args=[SERVER_FILE],
        env={"PLAYWRIGHT_BROWSERS_PATH": os.environ["PLAYWRIGHT_BROWSERS_PATH"]}
        if "PLAYWRIGHT_BROWSERS_PATH" in os.environ
        else None,
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            result = await session.call_tool(tool, arguments or {})
            if result.is_error:
                raise RuntimeError("MCP tool failed")
            if result.structured_content is not None:
                return result.structured_content.get(
                    "result", result.structured_content
                )
            return json.loads(result.content[0].text)


def read_response(process):
    output = queue.Queue()
    threading.Thread(
        target=lambda: output.put(process.stdout.readline()), daemon=True
    ).start()
    try:
        line = output.get(timeout=45)
        if not line:
            raise RuntimeError("Browser session closed.")
        return json.loads(line)
    except queue.Empty as exc:
        raise RuntimeError("Browser session timed out.") from exc


def close_interactive():
    global interactive_process, interactive_kind
    process, interactive_process = interactive_process, None
    interactive_kind = None
    if process and process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


atexit.register(close_interactive)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def allowed(self):
        return self.headers.get("Origin") in ALLOWED_ORIGINS and self.headers.get(
            "Host"
        ) in {"127.0.0.1:8765", "localhost:8765"}

    def reply(self, status, data):
        body = json.dumps(data).encode("utf-8")
        self.send_response(status)
        if self.allowed():
            self.send_header("Access-Control-Allow-Origin", self.headers["Origin"])
            self.send_header("Vary", "Origin")
            self.send_header(
                "Access-Control-Allow-Headers", "Authorization, Content-Type"
            )
            self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.reply(204 if self.allowed() else 403, {})

    def do_POST(self):
        if not self.allowed():
            self.reply(403, {"detail": "Origin not allowed"})
            return
        if not hmac.compare_digest(
            self.headers.get("Authorization", ""), "Bearer " + TOKEN
        ):
            self.reply(401, {"detail": "Invalid pairing code"})
            return
        if self.path == "/inspect":
            try:
                self.reply(200, {"fields": asyncio.run(inspect())})
            except Exception:
                self.reply(
                    502,
                    {
                        "detail": "Inspection failed. Start the backend and install Chromium."
                    },
                )
            return
        global interactive_process, interactive_kind
        if self.path in {"/open-job", "/scan-job", "/fill-job", "/close-job"}:
            with INTERACTIVE_LOCK:
                if self.path == "/close-job":
                    if interactive_kind == "job":
                        close_interactive()
                    self.reply(200, {"status": "closed"})
                    return
                if self.path == "/open-job":
                    try:
                        length = int(self.headers.get("Content-Length", "0"))
                        if not 1 <= length <= 4096:
                            raise ValueError()
                        url = json.loads(self.rfile.read(length))["url"]
                        if not isinstance(url, str):
                            raise ValueError()
                        from interactive_job import validate_job_url

                        validate_job_url(url)
                    except (ValueError, KeyError, TypeError):
                        self.reply(
                            400, {"detail": "Use a direct Greenhouse job-board URL."}
                        )
                        return
                    close_interactive()
                    interactive_process = subprocess.Popen(
                        [sys.executable, "-u", JOB_FILE],
                        stdin=subprocess.PIPE,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.DEVNULL,
                        text=True,
                        encoding="utf-8",
                    )
                    interactive_kind = "job"
                    try:
                        interactive_process.stdin.write(json.dumps({"url": url}) + "\n")
                        interactive_process.stdin.flush()
                        result = read_response(interactive_process)
                        if result.get("status") != "opened":
                            raise RuntimeError()
                        self.reply(200, result)
                    except (OSError, ValueError, RuntimeError):
                        close_interactive()
                        self.reply(
                            502,
                            {
                                "detail": "Could not open this supported Greenhouse job. It may redirect to a different site."
                            },
                        )
                    return
                if (
                    interactive_kind != "job"
                    or not interactive_process
                    or interactive_process.poll() is not None
                ):
                    self.reply(
                        409, {"detail": "Open the Greenhouse job browser first."}
                    )
                    return
                command = {"command": "inspect"}
                if self.path == "/fill-job":
                    try:
                        length = int(self.headers.get("Content-Length", "0"))
                        if not 1 <= length <= 2_850_000:
                            raise ValueError()
                        payload = json.loads(self.rfile.read(length))
                        answers = payload["answers"]
                        token = payload["scan_token"]
                        attachment = payload.get("attachment")
                        if (
                            not isinstance(token, str)
                            or not 20 <= len(token) <= 100
                            or not isinstance(answers, list)
                            or len(answers) > 10
                        ):
                            raise ValueError()
                        ids = []
                        for entry in answers:
                            if not isinstance(entry, dict) or set(entry) != {
                                "id",
                                "label",
                                "value",
                            }:
                                raise ValueError()
                            if not all(
                                isinstance(entry[k], str) and 0 < len(entry[k]) <= limit
                                for k, limit in (
                                    ("id", 200),
                                    ("label", 500),
                                    ("value", 2000),
                                )
                            ):
                                raise ValueError()
                            ids.append(entry["id"])
                        if len(ids) != len(set(ids)):
                            raise ValueError()
                        if attachment is not None:
                            if not isinstance(attachment, dict) or set(attachment) != {
                                "name",
                                "base64",
                                "sha256",
                            }:
                                raise ValueError()
                            name, encoded, digest = (
                                attachment["name"],
                                attachment["base64"],
                                attachment["sha256"],
                            )
                            if (
                                not isinstance(name, str)
                                or not 1 <= len(name) <= 150
                                or any(x in name for x in "/\\\r\n\x00")
                            ):
                                raise ValueError()
                            if (
                                not isinstance(encoded, str)
                                or len(encoded) > 2_666_672
                                or not isinstance(digest, str)
                                or len(digest) != 64
                            ):
                                raise ValueError()
                        if not answers and attachment is None:
                            raise ValueError()
                        command = {
                            "command": "fill",
                            "scan_token": token,
                            "answers": answers,
                            "attachment": attachment,
                        }
                    except (ValueError, KeyError, TypeError):
                        self.reply(
                            400,
                            {
                                "detail": "Invalid fields or attachment. Review and try again."
                            },
                        )
                        return
                try:
                    interactive_process.stdin.write(json.dumps(command) + "\n")
                    interactive_process.stdin.flush()
                    result = read_response(interactive_process)
                    self.reply(400 if "error" in result else 200, result)
                except (OSError, ValueError, RuntimeError):
                    close_interactive()
                    self.reply(
                        502, {"detail": "Browser session ended. Open the job again."}
                    )
                return
        if self.path in {
            "/open-google",
            "/scan-google",
            "/close-google",
            "/fill-google",
            "/submit-google",
        }:
            with INTERACTIVE_LOCK:
                if self.path == "/close-google":
                    if interactive_kind == "google":
                        close_interactive()
                    self.reply(200, {"status": "closed"})
                    return
                if self.path == "/open-google":
                    try:
                        length = int(self.headers.get("Content-Length", "0"))
                        if not 1 <= length <= 4096:
                            raise ValueError()
                        url = json.loads(self.rfile.read(length))["url"]
                        if not isinstance(url, str):
                            raise ValueError()
                        from google_forms import validate_url

                        validate_url(url)
                    except (ValueError, KeyError, TypeError):
                        self.reply(
                            400,
                            {
                                "detail": "Use a direct docs.google.com/forms/.../viewform URL."
                            },
                        )
                        return
                    close_interactive()
                    try:
                        interactive_process = subprocess.Popen(
                            [sys.executable, "-u", INTERACTIVE_FILE],
                            stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL,
                            text=True,
                            encoding="utf-8",
                        )
                        interactive_kind = "google"
                        interactive_process.stdin.write(json.dumps({"url": url}) + "\n")
                        interactive_process.stdin.flush()
                        result = read_response(interactive_process)
                        if result.get("status") != "opened":
                            raise RuntimeError(result.get("error") or "The browser process ended before opening the form. Restart ApplyPilot and try again.")
                        self.reply(200, result)
                    except (OSError, ValueError, RuntimeError) as exc:
                        close_interactive()
                        self.reply(
                            502,
                            {
                                "detail": str(exc) or "Could not open the form. Check Chromium and the form link."
                            },
                        )
                    return
                if (
                    interactive_kind != "google"
                    or not interactive_process
                    or interactive_process.poll() is not None
                ):
                    if interactive_kind == "google":
                        close_interactive()
                    self.reply(409, {"detail": "Open a form session first."})
                    return
                command = {"command": "inspect"}
                if self.path == "/submit-google":
                    try:
                        length = int(self.headers.get("Content-Length", "0"))
                        if not 1 <= length <= 500:
                            raise ValueError()
                        payload = json.loads(self.rfile.read(length))
                        token = payload.get("submit_token")
                        if not isinstance(token, str) or not 20 <= len(token) <= 100:
                            raise ValueError()
                        command = {"command": "submit", "submit_token": token}
                    except (ValueError, TypeError):
                        self.reply(400, {"detail":"Review and fill the form before submitting."})
                        return
                if self.path == "/fill-google":
                    try:
                        length = int(self.headers.get("Content-Length", "0"))
                        if not 1 <= length <= 30000:
                            raise ValueError()
                        payload = json.loads(self.rfile.read(length))
                        answers = payload["answers"]
                        scan_token = payload["scan_token"]
                        if (
                            not isinstance(scan_token, str)
                            or not 20 <= len(scan_token) <= 100
                        ):
                            raise ValueError()
                        if not isinstance(answers, list) or not 1 <= len(answers) <= 10:
                            raise ValueError()
                        names = []
                        for entry in answers:
                            if not isinstance(entry, dict):
                                raise ValueError()
                            question, kind = entry.get("question"), entry.get("kind")
                            if (
                                not isinstance(question, str)
                                or not question.strip()
                                or len(question) > 1000
                            ):
                                raise ValueError()
                            if kind == "text":
                                value = entry.get("answer")
                                if (
                                    set(entry) != {"question", "kind", "answer"}
                                    or not isinstance(value, str)
                                    or not value.strip()
                                    or len(value) > 2000
                                ):
                                    raise ValueError()
                            elif kind in {"radio", "checkbox"}:
                                options = entry.get("options")
                                if (
                                    set(entry) != {"question", "kind", "options"}
                                    or not isinstance(options, list)
                                    or not 1 <= len(options) <= 30
                                    or (kind == "radio" and len(options) != 1)
                                ):
                                    raise ValueError()
                                if any(
                                    not isinstance(x, str)
                                    or not x.strip()
                                    or len(x) > 200
                                    for x in options
                                ) or len(options) != len(set(options)):
                                    raise ValueError()
                            else:
                                raise ValueError()
                            names.append(question)
                        if len(names) != len(set(names)):
                            raise ValueError()
                        command = {
                            "command": "fill",
                            "answers": answers,
                            "scan_token": scan_token,
                        }
                    except (ValueError, KeyError, TypeError):
                        self.reply(
                            400, {"detail": "Invalid answers. Review and try again."}
                        )
                        return
                try:
                    interactive_process.stdin.write(json.dumps(command) + "\n")
                    interactive_process.stdin.flush()
                    result = read_response(interactive_process)
                    self.reply(400 if "error" in result else 200, result)
                except (OSError, ValueError, RuntimeError):
                    close_interactive()
                    self.reply(
                        502, {"detail": "Browser session ended. Open the form again."}
                    )
                return
        if self.path == "/inspect-google":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 1 <= length <= 4096:
                    raise ValueError()
                payload = json.loads(self.rfile.read(length))
                url = payload["url"]
                if not isinstance(url, str):
                    raise ValueError()
                from google_forms import validate_url

                validate_url(url)
            except (ValueError, KeyError, TypeError):
                self.reply(
                    400,
                    {"detail": "Use a direct docs.google.com/forms/.../viewform URL."},
                )
                return
            try:
                questions = asyncio.run(inspect("inspect_google_form", {"url": url}))
                self.reply(200, {"questions": questions})
            except Exception:
                self.reply(
                    502,
                    {
                        "detail": "Could not inspect this form. It may require sign-in or use an unsupported layout."
                    },
                )
            return
        if self.path != "/fill":
            self.reply(404, {"detail": "Not found"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length < 1 or length > 12000:
                raise ValueError()
            payload = json.loads(self.rfile.read(length))
            answers = payload["answers"]
            allowed = {"full_name", "email", "experience", "role"}
            if (
                not isinstance(answers, dict)
                or not answers
                or any(
                    k not in allowed or not isinstance(v, str) or len(v) > 2000
                    for k, v in answers.items()
                )
            ):
                raise ValueError()
            if "role" in answers and answers["role"] not in {
                "AI Engineer",
                "Backend Engineer",
            }:
                raise ValueError()
        except (ValueError, KeyError, TypeError):
            self.reply(400, {"detail": "Invalid mock field values."})
            return
        process = subprocess.Popen(
            [sys.executable, FILL_FILE],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
        )
        process.stdin.write(json.dumps(answers) + "\n")
        process.stdin.close()
        output = queue.Queue()
        threading.Thread(
            target=lambda: output.put(process.stdout.readline()), daemon=True
        ).start()
        try:
            ready = output.get(timeout=25).strip()
        except queue.Empty:
            ready = ""
        if ready != "READY":
            process.terminate()
            self.reply(
                502,
                {
                    "detail": "Could not fill the mock form. Check that the backend and Chromium are available."
                },
            )
            return
        self.reply(
            200,
            {
                "status": "filled",
                "message": "Review the visible browser and submit manually.",
            },
        )


if __name__ == "__main__":
    print(
        "Local-only companion. Pairing code (valid until this process exits):",
        TOKEN,
        flush=True,
    )
    ThreadingHTTPServer(("127.0.0.1", 8765), Handler).serve_forever()
