"""System GitHub credentials/update trigger & EC2/AWS Cloud Sync configuration."""

from __future__ import annotations

from fastapi import APIRouter, Request
from pydantic import BaseModel

router = APIRouter(prefix="/api/system", tags=["system"])


class GitConfigBody(BaseModel):
    repo_url: str
    branch: str = "develop"
    username: str = ""
    token: str = ""
    sudo_password: str = ""


class CloudSyncBody(BaseModel):
    ec2_api_url: str = ""
    aws_iot_endpoint: str = ""
    sync_enabled: bool = False


class UpdaterStatusBody(BaseModel):
    status: str
    message: str = ""


@router.get("/git")
async def get_git_config(request: Request) -> dict:
    cfg = request.app.state.db.get_settings_group("git_")
    return {
        "repo_url": cfg.get("repo_url", ""),
        "branch": cfg.get("branch", "develop"),
        "username": cfg.get("username", ""),
        "has_token": bool(cfg.get("token")),
        "has_sudo_password": bool(cfg.get("sudo_password")),
        "last_update_status": cfg.get("last_update_status", "idle"),
        "last_update_utc": cfg.get("last_update_utc", ""),
        "last_update_message": cfg.get("last_update_message", ""),
    }


@router.put("/git")
async def save_git_config(body: GitConfigBody, request: Request) -> dict:
    vals: dict[str, str] = {
        "repo_url": body.repo_url.strip(),
        "branch": body.branch.strip() or "develop",
        "username": body.username.strip(),
    }
    if body.token.strip():
        vals["token"] = body.token.strip()
    if body.sudo_password:
        vals["sudo_password"] = body.sudo_password
    request.app.state.db.set_settings_group("git_", vals)
    return {"status": "saved"}


@router.post("/git/update")
async def request_git_update(request: Request) -> dict:
    from app.db import utc_now_iso

    db = request.app.state.db
    now = utc_now_iso()
    db.set_settings_group(
        "git_",
        {
            "last_update_status": "requested",
            "last_update_utc": now,
            "last_update_message": "Queued for host updater service...",
        },
    )
    return {
        "status": "requested",
        "timestamp_utc": now,
        "message": "Update queued. Host updater service will pull and deploy shortly.",
    }


@router.post("/git/claim")
async def claim_git_update(request: Request) -> dict:
    from app.db import utc_now_iso

    db = request.app.state.db
    cfg = db.get_settings_group("git_")
    if cfg.get("last_update_status") != "requested":
        return {"pending": False}
    now = utc_now_iso()
    db.set_settings_group(
        "git_",
        {
            "last_update_status": "updating",
            "last_update_utc": now,
            "last_update_message": "Pulling from GitHub and deploying...",
        },
    )
    return {
        "pending": True,
        "repo_url": cfg.get("repo_url", ""),
        "branch": cfg.get("branch", "develop"),
        "username": cfg.get("username", ""),
        "token": cfg.get("token", ""),
        "sudo_password": cfg.get("sudo_password", ""),
    }


@router.post("/git/status")
async def report_git_update_status(body: UpdaterStatusBody, request: Request) -> dict:
    from app.db import utc_now_iso

    now = utc_now_iso()
    request.app.state.db.set_settings_group(
        "git_",
        {
            "last_update_status": body.status.strip() or "idle",
            "last_update_utc": now,
            "last_update_message": body.message[:500],
        },
    )
    return {"status": "recorded"}


@router.get("/cloud")
async def get_cloud_config(request: Request) -> dict:
    cfg = request.app.state.db.get_settings_group("cloud_")
    return {
        "ec2_api_url": cfg.get("ec2_api_url", ""),
        "aws_iot_endpoint": cfg.get("aws_iot_endpoint", ""),
        "sync_enabled": cfg.get("sync_enabled", "false").lower() == "true",
    }


@router.put("/cloud")
async def save_cloud_config(body: CloudSyncBody, request: Request) -> dict:
    request.app.state.db.set_settings_group(
        "cloud_",
        {
            "ec2_api_url": body.ec2_api_url.strip(),
            "aws_iot_endpoint": body.aws_iot_endpoint.strip(),
            "sync_enabled": "true" if body.sync_enabled else "false",
        },
    )
    return {"status": "saved"}
