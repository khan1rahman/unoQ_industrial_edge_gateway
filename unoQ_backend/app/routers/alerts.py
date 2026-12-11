"""Active device/sensor failure alerts and recent audit events."""

from __future__ import annotations

from fastapi import APIRouter, Request

router = APIRouter(prefix="/api/alerts", tags=["alerts"])


@router.get("")
async def get_alerts(request: Request) -> dict:
    db = request.app.state.db
    devs = db.list_devices()
    active_alerts = []
    for d in devs:
        if d.get("failure_status", "ok") != "ok" or d.get("connection_status") == "offline":
            active_alerts.append(
                {
                    "device_id": d["device_id"],
                    "device_type": d["device_type"],
                    "connection_status": d["connection_status"],
                    "failure_status": d.get("failure_status", "ok"),
                    "failed_sensors": d.get("failed_sensors_json", "[]"),
                    "last_failure_utc": d.get("last_failure_utc"),
                    "last_failure_reason": d.get("last_failure_reason"),
                }
            )
    events = db.list_recent_events(limit=60)
    return {"active_alerts": active_alerts, "events": events}
