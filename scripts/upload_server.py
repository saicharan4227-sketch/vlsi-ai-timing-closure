#!/usr/bin/env python3
"""Serve the local dashboard and submit uploads through the authenticated Git CLI."""

from __future__ import annotations

import argparse
import json
import mimetypes
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path, PurePosixPath
from urllib.parse import parse_qs, unquote, urlsplit

if __package__:
    from .upload_inputs import validate_submission, write_uploaded_design
else:
    from upload_inputs import validate_submission, write_uploaded_design


ROOT = Path(__file__).resolve().parents[1]
REPOSITORY = "saicharan4227-sketch/vlsi-ai-timing-closure"
BASE_BRANCH = "repair/ci-hardening"
BRANCH_PATTERN = re.compile(r"upload/[a-z][a-z0-9_]*-[0-9a-f]{8}\Z")
SUBMISSION_LOCK = threading.Lock()
MAX_REQUEST_BYTES = 164 * 1024


class UploadRequestError(ValueError):
    pass


def _run_git(*arguments: str, cwd: Path = ROOT, timeout: int = 60) -> str:
    result = subprocess.run(
        ["git", "-C", str(cwd), *arguments],
        check=True,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    return result.stdout.strip()


def _verify_repository() -> str:
    remote = _run_git("config", "--get", "remote.origin.url")
    if REPOSITORY.lower() not in remote.lower().replace(".git", ""):
        raise UploadRequestError("The configured origin is not the expected public project repository.")
    branch = _run_git("branch", "--show-current")
    if branch != BASE_BRANCH:
        raise UploadRequestError(f"Check out the project branch {BASE_BRANCH!r} before serving uploads.")
    dirty = _run_git("status", "--porcelain", "--untracked-files=all")
    if dirty:
        raise UploadRequestError("The project worktree must be clean before an upload can be submitted.")
    commit = _run_git("rev-parse", "HEAD")
    remote_commit = _run_git("ls-remote", "--heads", "origin", f"refs/heads/{BASE_BRANCH}")
    remote_hash = remote_commit.split()[0] if remote_commit else ""
    if remote_hash != commit:
        raise UploadRequestError(
            "The local project branch is not synchronized with its GitHub branch. "
            "Push the reviewed project changes before submitting a design."
        )
    auth = subprocess.run(
        ["gh", "auth", "status", "--hostname", "github.com"],
        capture_output=True,
        text=True,
        timeout=20,
    )
    if auth.returncode:
        raise UploadRequestError("GitHub CLI authentication is unavailable. Re-authenticate with gh.")
    return commit


def _publish_submission(top_module: str, rtl: str, sdc: str) -> dict[str, str]:
    validate_submission(top_module, rtl, sdc)
    if not SUBMISSION_LOCK.acquire(blocking=False):
        raise UploadRequestError("Another upload is currently being submitted. Please wait and retry.")
    worktree: Path | None = None
    branch = f"upload/{top_module.lower()}-{uuid.uuid4().hex[:8]}"
    try:
        _verify_repository()
        temporary_root = Path(tempfile.mkdtemp(prefix="vlsi-upload-"))
        worktree = temporary_root / "worktree"
        _run_git("worktree", "add", "-b", branch, str(worktree), "HEAD")
        write_uploaded_design(worktree, top_module, rtl, sdc)
        _run_git("add", "rtl/uploaded.v", "flow/constraints/uploaded.sdc", "flow/configs/uploaded.mk", cwd=worktree)
        _run_git(
            "commit",
            "-m",
            f"Run uploaded {top_module} design",
            "-m",
            "Co-authored-by: Copilot <223556219+Copilot@users.noreply.github.com>",
            cwd=worktree,
        )
        _run_git("push", "origin", f"HEAD:refs/heads/{branch}", cwd=worktree, timeout=120)
        return {
            "branch": branch,
            "commit": _run_git("rev-parse", "HEAD", cwd=worktree),
            "workflow_url": f"https://github.com/{REPOSITORY}/actions",
        }
    except subprocess.CalledProcessError as error:
        command = Path(str(error.cmd[-1])).name if error.cmd else "git operation"
        raise UploadRequestError(
            f"GitHub submission failed during {command} (exit code {error.returncode}). "
            "Check GitHub write access and local Git authentication."
        ) from error
    except subprocess.TimeoutExpired as error:
        raise UploadRequestError(f"GitHub submission timed out while running {error.cmd[0]}.") from error
    finally:
        if worktree is not None:
            subprocess.run(
                ["git", "-C", str(ROOT), "worktree", "remove", "--force", str(worktree)],
                capture_output=True,
                text=True,
                timeout=30,
            )
            parent = worktree.parent
            if parent.exists():
                shutil.rmtree(parent)
        SUBMISSION_LOCK.release()


class DashboardHandler(BaseHTTPRequestHandler):
    server_version = "VLSIUpload/1.0"

    def log_message(self, format_string: str, *args: object) -> None:
        # Do not log request bodies or uploaded source.
        print(f"{self.address_string()} - {format_string % args}")

    def _json(self, status: int, value: dict[str, object]) -> None:
        data = json.dumps(value, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        request = urlsplit(self.path)
        if request.path == "/":
            self.send_response(302)
            self.send_header("Location", "/dashboard/")
            self.end_headers()
            return
        if request.path == "/api/health":
            try:
                _verify_repository()
            except (UploadRequestError, OSError, subprocess.SubprocessError) as error:
                self._json(200, {"ready": False, "message": str(error)})
                return
            self._json(
                200,
                {
                    "ready": True,
                    "message": "Authenticated GitHub upload backend is ready.",
                    "repository": REPOSITORY,
                    "branch": BASE_BRANCH,
                },
            )
            return
        if request.path == "/api/runs":
            branch_values = parse_qs(request.query).get("branch", [])
            branch = branch_values[0] if branch_values else ""
            if not BRANCH_PATTERN.fullmatch(branch):
                self._json(400, {"error": "Invalid upload branch."})
                return
            result = subprocess.run(
                [
                    "gh",
                    "run",
                    "list",
                    "--repo",
                    REPOSITORY,
                    "--workflow",
                    "ppa.yml",
                    "--branch",
                    branch,
                    "--json",
                    "databaseId,status,conclusion,url,createdAt",
                    "--limit",
                    "1",
                ],
                capture_output=True,
                text=True,
                timeout=20,
            )
            if result.returncode:
                self._json(502, {"error": "Could not read the GitHub Actions run status."})
                return
            try:
                runs = json.loads(result.stdout)
            except json.JSONDecodeError:
                self._json(502, {"error": "GitHub CLI returned invalid run data."})
                return
            self._json(200, {"run": runs[0] if runs else None})
            return
        if not (request.path.startswith("/dashboard/") or request.path.startswith("/results/")):
            self.send_error(404)
            return
        relative = PurePosixPath(unquote(request.path).lstrip("/"))
        base = (ROOT / "dashboard") if request.path.startswith("/dashboard/") else (ROOT / "results")
        target = (base / Path(*relative.parts[1:])).resolve()
        try:
            target.relative_to(base.resolve())
        except ValueError:
            self.send_error(404)
            return
        if target.is_dir() and request.path == "/dashboard/":
            target = target / "index.html"
        if not target.is_file():
            self.send_error(404)
            return
        content = target.read_bytes()
        content_type = (
            "text/html; charset=utf-8"
            if target.suffix == ".html"
            else mimetypes.guess_type(str(target))[0] or "application/octet-stream"
        )
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(content)

    def do_POST(self) -> None:
        if urlsplit(self.path).path != "/api/submissions":
            self.send_error(404)
            return
        port = self.server.server_port
        allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}", f"[::1]:{port}"}
        request_host = self.headers.get("Host", "").lower()
        origin = self.headers.get("Origin")
        if request_host not in allowed_hosts:
            self._json(403, {"error": "Requests must target the local dashboard host."})
            return
        if origin:
            parsed_origin = urlsplit(origin)
            if parsed_origin.scheme != "http" or parsed_origin.netloc.lower() != request_host:
                self._json(403, {"error": "Cross-origin uploads are not accepted."})
                return
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._json(400, {"error": "Invalid Content-Length."})
            return
        if length <= 0 or length > MAX_REQUEST_BYTES:
            self._json(413, {"error": "Upload request is empty or exceeds the combined size limit."})
            return
        if self.headers.get_content_type() != "application/json":
            self._json(415, {"error": "Expected an application/json upload."})
            return
        try:
            payload = json.loads(self.rfile.read(length))
            if not isinstance(payload, dict):
                raise UploadRequestError("The upload payload must be a JSON object.")
            if payload.get("public_consent") is not True:
                raise UploadRequestError("Confirm that the RTL/SDC may be published to GitHub before submitting.")
            top_module = payload.get("top_module")
            rtl = payload.get("rtl")
            sdc = payload.get("sdc")
            if not all(isinstance(value, str) for value in (top_module, rtl, sdc)):
                raise UploadRequestError("Provide the top module, Verilog RTL, and SDC file.")
            submission = _publish_submission(top_module, rtl, sdc)
        except (json.JSONDecodeError, UnicodeDecodeError):
            self._json(400, {"error": "The upload request is not valid UTF-8 JSON."})
            return
        except (UploadRequestError, OSError, subprocess.SubprocessError, ValueError) as error:
            self._json(400, {"error": str(error)})
            return
        self._json(202, submission)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1", help="Loopback bind address")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--open", action="store_true", help="Open the dashboard in the default browser")
    args = parser.parse_args()
    if args.host not in {"127.0.0.1", "localhost", "::1"}:
        parser.error("The upload bridge may only bind to loopback.")
    try:
        server = ThreadingHTTPServer((args.host, args.port), DashboardHandler)
    except OSError as error:
        print(f"Could not start upload server: {error}", file=sys.stderr)
        return 2
    address = f"[{args.host}]" if ":" in args.host else args.host
    url = f"http://{address}:{args.port}/dashboard/"
    print(f"Dashboard and authenticated upload backend: {url} (Ctrl+C to stop)", flush=True)
    if args.open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nUpload server stopped.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
