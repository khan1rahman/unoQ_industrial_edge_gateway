"""UNO Q Host Updater Service:
Polls FastAPI backend (/api/system/git/claim) for UI-triggered GitHub update requests,
performs fast-forward Git pull using temporary GIT_ASKPASS credentials, and runs deploy_unoq.sh
using the stored sudo password (never logging secrets).
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import stat
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from typing import Any

REPO_ROOT = Path(os.getenv("UNOQ_REPO_ROOT", "/home/arduino/unoq_edge_gateway"))
BACKEND_PORT = int(os.getenv("BACKEND_HOST_PORT", "8000"))
POLL_INTERVAL_SEC = float(os.getenv("UPDATER_POLL_SEC", "5.0"))


def get_backend_urls() -> list[str]:
    explicit = os.getenv("BACKEND_BASE_URL", "").strip().rstrip("/")
    if explicit:
        return [explicit]
    urls: list[str] = []
    try:
        res = subprocess.run(
            ["ip", "-4", "-o", "addr", "show", "wlan0"],
            capture_output=True,
            text=True,
            timeout=2,
        )
        if res.returncode == 0 and res.stdout.strip():
            for token in res.stdout.split():
                if "/" in token and token.count(".") == 3:
                    urls.append(f"http://{token.split('/', 1)[0]}:{BACKEND_PORT}")
                    break
    except Exception:
        pass
    urls.append(f"http://127.0.0.1:{BACKEND_PORT}")
    return urls


def post_json(path: str, payload: dict[str, Any] | None = None) -> dict[str, Any] | None:
    body = json.dumps(payload or {}).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    for base in get_backend_urls():
        req = urllib.request.Request(f"{base}{path}", data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=5.0) as resp:
                if resp.status == 200:
                    return json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError):
            continue
    return None


def run_update(cfg: dict[str, Any]) -> tuple[bool, str]:
    branch = str(cfg.get("branch", "develop")).strip() or "develop"
    repo_url = str(cfg.get("repo_url", "")).strip()
    username = str(cfg.get("username", "")).strip()
    token = str(cfg.get("token", "")).strip()
    sudo_pw = str(cfg.get("sudo_password", ""))

    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"
    if sudo_pw:
        env["UNOQ_SUDO_PASSWORD"] = sudo_pw

    askpass_path: Path | None = None
    try:
        if username and token:
            fd, tmp = tempfile.mkstemp(prefix=".unoq_askpass_", text=True)
            askpass_path = Path(tmp)
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(
                    "#!/bin/sh\n"
                    "case \"$1\" in\n"
                    "  *Username*) printf '%s\\n' \"$UNOQ_GIT_USER\" ;;\n"
                    "  *) printf '%s\\n' \"$UNOQ_GIT_PASS\" ;;\n"
                    "esac\n"
                )
            os.chmod(askpass_path, stat.S_IRWXU)
            env["GIT_ASKPASS"] = str(askpass_path)
            env["UNOQ_GIT_USER"] = username
            env["UNOQ_GIT_PASS"] = token

        remote_target = repo_url if repo_url else "origin"
        pull_cmd = ["git", "pull", "--ff-only", remote_target, branch]
        pull_res = subprocess.run(
            pull_cmd,
            cwd=str(REPO_ROOT),
            env=env,
            capture_output=True,
            text=True,
            timeout=120,
        )
        if pull_res.returncode != 0:
            err = (pull_res.stderr or pull_res.stdout).strip()
            return False, f"git pull failed: {err}"

        deploy_res = subprocess.run(
            ["bash", str(REPO_ROOT / "scripts" / "deployment" / "deploy_unoq.sh")],
            cwd=str(REPO_ROOT),
            env=env,
            capture_output=True,
            text=True,
            timeout=600,
        )
        if deploy_res.returncode != 0:
            err = (deploy_res.stderr or deploy_res.stdout).strip()
            return False, f"deploy_unoq.sh failed: {err[-300:]}"

        return True, f"Updated branch '{branch}' and reconciled containers."
    finally:
        if askpass_path and askpass_path.exists():
            askpass_path.unlink()


def main() -> int:
    print(f"[unoq-updater] Watching FastAPI backend for UI update requests...")
    while True:
        try:
            job = post_json("/api/system/git/claim")
            if job and job.get("pending"):
                ok, msg = run_update(job)
                post_json(
                    "/api/system/git/status",
                    {"status": "succeeded" if ok else "failed", "message": msg},
                )
                print(f"[unoq-updater] {'OK' if ok else 'FAILED'}: {msg}")
        except Exception as exc:
            print(f"[unoq-updater] Error: {exc}")
        time.sleep(POLL_INTERVAL_SEC)


if __name__ == "__main__":
    raise SystemExit(main())
