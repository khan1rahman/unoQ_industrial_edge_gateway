"""UNO Q Host Updater Service:
Watches gateway.db for `git_last_update_status == 'requested'` triggered from the Web UI,
performs fast-forward Git pull using temporary GIT_ASKPASS credentials, and runs deploy_unoq.sh
using the stored sudo password (never logging secrets).
"""

from __future__ import annotations

from datetime import datetime, timezone
import os
from pathlib import Path
import sqlite3
import stat
import subprocess
import tempfile
import time

REPO_ROOT = Path(os.getenv("UNOQ_REPO_ROOT", "/home/arduino/unoq_edge_gateway"))
DB_PATH = Path(os.getenv("SQLITE_DB_PATH", str(REPO_ROOT / "unoQ_gateway" / "data" / "gateway.db")))
POLL_INTERVAL_SEC = float(os.getenv("UPDATER_POLL_SEC", "5.0"))


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def read_git_settings(db_path: Path) -> dict[str, str]:
    conn = sqlite3.connect(str(db_path), timeout=10.0)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            "SELECT key, value FROM gateway_settings WHERE key LIKE 'git_%'"
        ).fetchall()
        return {r["key"][4:]: r["value"] for r in rows}
    finally:
        conn.close()


def set_update_status(db_path: Path, status: str, message: str) -> None:
    now = utc_now_iso()
    conn = sqlite3.connect(str(db_path), timeout=10.0)
    try:
        for k, v in (
            ("git_last_update_status", status),
            ("git_last_update_utc", now),
            ("git_last_update_message", message[:500]),
        ):
            conn.execute(
                """
                INSERT INTO gateway_settings (key, value, updated_utc)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_utc = excluded.updated_utc
                """,
                (k, v, now),
            )
        conn.commit()
    finally:
        conn.close()


def run_update(cfg: dict[str, str]) -> tuple[bool, str]:
    branch = cfg.get("branch", "develop").strip() or "develop"
    repo_url = cfg.get("repo_url", "").strip()
    username = cfg.get("username", "").strip()
    token = cfg.get("token", "").strip()
    sudo_pw = cfg.get("sudo_password", "")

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
    print(f"[unoq-updater] Watching {DB_PATH} for UI update requests...")
    while True:
        try:
            if DB_PATH.is_file():
                cfg = read_git_settings(DB_PATH)
                if cfg.get("last_update_status") == "requested":
                    set_update_status(DB_PATH, "updating", "Pulling from GitHub and deploying...")
                    ok, msg = run_update(cfg)
                    set_update_status(DB_PATH, "succeeded" if ok else "failed", msg)
                    print(f"[unoq-updater] {'OK' if ok else 'FAILED'}: {msg}")
        except Exception as exc:
            print(f"[unoq-updater] Error: {exc}")
        time.sleep(POLL_INTERVAL_SEC)


if __name__ == "__main__":
    raise SystemExit(main())
