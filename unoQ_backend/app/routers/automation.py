"""CRUD endpoints for sensor-to-relay/coil automation rules (relay_automation table)."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

router = APIRouter(prefix="/api/automation", tags=["automation"])


class AutomationRuleBody(BaseModel):
    rule_name: str = ""
    enabled: bool = True
    trigger_device_id: str
    trigger_metric: str
    operator: str = ">"
    threshold: float
    target_device_id: str
    target_channel: str
    action: str = "on"


@router.get("/rules")
async def list_rules(request: Request) -> dict:
    return {"rules": request.app.state.db.list_automation_rules()}


@router.post("/rules")
async def create_rule(body: AutomationRuleBody, request: Request) -> dict:
    if body.operator not in (">", ">=", "<", "<=", "=="):
        raise HTTPException(status_code=400, detail="invalid_operator")
    if body.action.lower() not in ("on", "off"):
        raise HTTPException(status_code=400, detail="invalid_action")
    return {"rule": request.app.state.db.create_automation_rule(body.model_dump())}


@router.put("/rules/{rule_id}")
async def update_rule(rule_id: int, body: AutomationRuleBody, request: Request) -> dict:
    row = request.app.state.db.update_automation_rule(rule_id, body.model_dump())
    if not row:
        raise HTTPException(status_code=404, detail="rule_not_found")
    return {"rule": row}


@router.delete("/rules/{rule_id}")
async def delete_rule(rule_id: int, request: Request) -> dict:
    ok = request.app.state.db.delete_automation_rule(rule_id)
    if not ok:
        raise HTTPException(status_code=404, detail="rule_not_found")
    return {"status": "deleted", "rule_id": rule_id}
