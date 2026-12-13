"""System GitHub credentials/update trigger & EC2/AWS Cloud Sync configuration."""

from __future__ import annotations

import os
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import PlainTextResponse
import httpx
from pydantic import BaseModel

router = APIRouter(prefix="/api/system", tags=["system"])

_MAX_PEM_BYTES = 65536


def _certs_dir() -> Path:
    return Path(os.getenv("AWS_CERTS_CONTAINER_DIR", "/etc/aws_iot_certs"))


def _is_valid_pem_file(path: Path) -> bool:
    if not path.is_file():
        return False
    text = path.read_text(encoding="utf-8", errors="ignore")
    return "-----BEGIN " in text and "<PASTE YOUR" not in text


def _cert_status() -> dict[str, bool]:
    d = _certs_dir()
    return {
        "root_ca": _is_valid_pem_file(d / "AmazonRootCA1.pem"),
        "device_cert": _is_valid_pem_file(d / "device_certificate.pem.crt")
        or _is_valid_pem_file(d / "device.pem.crt"),
        "private_key": _is_valid_pem_file(d / "private.pem.key"),
        "public_key": _is_valid_pem_file(d / "public.pem.key"),
    }


class GitConfigBody(BaseModel):
    repo_url: str
    branch: str = "develop"
    username: str = ""
    token: str = ""
    sudo_password: str = ""


class CloudSyncBody(BaseModel):
    ec2_api_url: str = ""
    aws_iot_endpoint: str = ""
    aws_iot_port: int = 8883
    aws_iot_client_id: str = "unoq_gateway_01"
    aws_iot_topic_prefix: str = "unoq/unoq_gateway_01"
    aws_iot_enabled: bool = False
    sync_enabled: bool = False


class AwsCertsBody(BaseModel):
    root_ca: str = ""
    device_cert: str = ""
    private_key: str = ""
    public_key: str = ""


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
    env_endpoint = os.getenv("AWS_IOT_ENDPOINT", "").strip()
    if env_endpoint.startswith("change_me"):
        env_endpoint = ""
    env_enabled = os.getenv("AWS_IOT_ENABLED", "false").strip().lower() in ("1", "true", "yes")
    aws_enabled_raw = cfg.get("aws_iot_enabled")
    aws_enabled = env_enabled if aws_enabled_raw is None else aws_enabled_raw.lower() == "true"

    bridge_health: dict = {"mode": "unknown", "aws_connected": False, "local_mqtt": False, "outbox_pending": 0}
    health_url = os.getenv("AWS_BRIDGE_HEALTH_URL", "http://aws_bridge:8095/health")
    try:
        async with httpx.AsyncClient(timeout=1.5) as client:
            resp = await client.get(health_url)
            if resp.status_code == 200:
                bridge_health = resp.json()
    except Exception:
        pass

    return {
        "ec2_api_url": cfg.get("ec2_api_url", ""),
        "aws_iot_endpoint": cfg.get("aws_iot_endpoint", "") or env_endpoint,
        "aws_iot_port": int(cfg.get("aws_iot_port") or os.getenv("AWS_IOT_PORT", "8883")),
        "aws_iot_client_id": cfg.get("aws_iot_client_id") or os.getenv("AWS_IOT_CLIENT_ID", "unoq_gateway_01"),
        "aws_iot_topic_prefix": cfg.get("aws_iot_topic_prefix") or os.getenv("AWS_IOT_TOPIC_PREFIX", "unoq/unoq_gateway_01"),
        "aws_iot_enabled": aws_enabled,
        "sync_enabled": cfg.get("sync_enabled", "false").lower() == "true",
        "certs": _cert_status(),
        "bridge": bridge_health,
    }


@router.put("/cloud")
async def save_cloud_config(body: CloudSyncBody, request: Request) -> dict:
    port = body.aws_iot_port if 1 <= body.aws_iot_port <= 65535 else 8883
    request.app.state.db.set_settings_group(
        "cloud_",
        {
            "ec2_api_url": body.ec2_api_url.strip(),
            "aws_iot_endpoint": body.aws_iot_endpoint.strip(),
            "aws_iot_port": str(port),
            "aws_iot_client_id": body.aws_iot_client_id.strip() or "unoq_gateway_01",
            "aws_iot_topic_prefix": body.aws_iot_topic_prefix.strip().rstrip("/") or "unoq/unoq_gateway_01",
            "aws_iot_enabled": "true" if body.aws_iot_enabled else "false",
            "sync_enabled": "true" if body.sync_enabled else "false",
        },
    )
    return {"status": "saved"}


@router.post("/aws/certs")
async def upload_aws_certs(body: AwsCertsBody) -> dict:
    files = {
        "AmazonRootCA1.pem": body.root_ca.strip(),
        "device_certificate.pem.crt": body.device_cert.strip(),
        "private.pem.key": body.private_key.strip(),
        "public.pem.key": body.public_key.strip(),
    }
    provided = {name: content for name, content in files.items() if content}
    if not provided:
        raise HTTPException(status_code=400, detail="No certificate or key files provided")

    certs_dir = _certs_dir()
    certs_dir.mkdir(parents=True, exist_ok=True)
    saved: list[str] = []
    for filename, content in provided.items():
        if len(content.encode("utf-8")) > _MAX_PEM_BYTES:
            raise HTTPException(status_code=400, detail=f"{filename} exceeds 64 KB limit")
        if "<PASTE YOUR" in content:
            raise HTTPException(
                status_code=400,
                detail=f"{filename} is a template placeholder, not a real certificate/key",
            )
        if "-----BEGIN " not in content or "-----END " not in content:
            raise HTTPException(status_code=400, detail=f"{filename} does not look like a valid PEM file")
        target = certs_dir / filename
        target.write_text(content + "\n", encoding="utf-8")
        try:
            os.chmod(target, 0o600)
        except OSError:
            pass
        saved.append(filename)

    return {"status": "saved", "saved_files": saved, "certs": _cert_status()}


@router.get("/esp32")
async def get_esp32_provisioning(request: Request) -> dict:
    repo_root = os.getenv("UNOQ_REPO_HOST_DIR", "/home/arduino/unoq_edge_gateway").rstrip("/")
    ca_path = Path(os.getenv("MOSQUITTO_CA_CERT_PATH", "/etc/unoq_mosquitto_certs/ca.crt"))
    host = request.url.hostname or os.getenv("UNOQ_LAN_IP", "192.168.68.129")
    return {
        "broker_host": host,
        "broker_port": 8883,
        "tls_server_name": "unoq_mosquitto",
        "ca_cert_available": ca_path.is_file(),
        "files": [
            {
                "label": "Mosquitto Public CA Certificate (embed in certs.h)",
                "path": f"{repo_root}/unoQ_docker/mosquitto/unoq_mosquitto_certs/ca.crt",
                "target": "include/certs.h (MQTT_ROOT_CA)",
            },
            {
                "label": "Sensor Device Onboarding Token & Password",
                "path": f"{repo_root}/secrets/esp32_onboarding.env",
                "target": "device01/include/credentials.h",
            },
            {
                "label": "4-CH Relay Onboarding Token & Password",
                "path": f"{repo_root}/secrets/esp32_relay_onboarding.env",
                "target": "device02/include/credentials.h",
            },
            {
                "label": "Firmware Samples Branch (Sensor, 4-CH Relay, Modbus Slave)",
                "path": "git clone -b esp32-firmware --single-branch https://github.com/khan1rahman/unoQ_industrial_edge_gateway.git",
                "target": "esp32_devices/esp32_mqtt_device/{device01,device02,device03}",
            },
        ],
    }


@router.get("/esp32/ca.crt")
async def download_esp32_ca_cert() -> PlainTextResponse:
    ca_path = Path(os.getenv("MOSQUITTO_CA_CERT_PATH", "/etc/unoq_mosquitto_certs/ca.crt"))
    if not ca_path.is_file():
        raise HTTPException(status_code=404, detail="Mosquitto ca.crt not found on UNO Q")
    return PlainTextResponse(
        content=ca_path.read_text(encoding="utf-8", errors="ignore"),
        media_type="application/x-pem-file",
        headers={"Content-Disposition": 'attachment; filename="ca.crt"'},
    )
