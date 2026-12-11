"""Onboarding approval & rejection endpoints."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
import httpx
from pydantic import BaseModel

router = APIRouter(prefix="/api/onboarding", tags=["onboarding"])


class ApprovalBody(BaseModel):
    zone: str | None = None
    subzone: str | None = None
    location: str | None = None


class RejectBody(BaseModel):
    reason: str = "rejected_by_ui"


@router.get("/pending")
async def list_pending(request: Request) -> dict:
    gw = request.app.state.settings.gateway_http_url
    async with httpx.AsyncClient(timeout=5.0) as client:
        resp = await client.get(f"{gw}/onboarding/pending")
        if resp.status_code != 200:
            raise HTTPException(status_code=resp.status_code, detail=resp.text)
        return resp.json()


@router.post("/{device_id}/approve")
async def approve_device(device_id: str, body: ApprovalBody, request: Request) -> dict:
    gw = request.app.state.settings.gateway_http_url
    async with httpx.AsyncClient(timeout=8.0) as client:
        resp = await client.post(f"{gw}/onboarding/{device_id}/approve", json=body.model_dump())
        if resp.status_code != 200:
            raise HTTPException(status_code=resp.status_code, detail=resp.text)
        return resp.json()


@router.post("/{device_id}/reject")
async def reject_device(device_id: str, body: RejectBody, request: Request) -> dict:
    gw = request.app.state.settings.gateway_http_url
    async with httpx.AsyncClient(timeout=5.0) as client:
        resp = await client.post(f"{gw}/onboarding/{device_id}/reject", json=body.model_dump())
        if resp.status_code != 200:
            raise HTTPException(status_code=resp.status_code, detail=resp.text)
        return resp.json()
