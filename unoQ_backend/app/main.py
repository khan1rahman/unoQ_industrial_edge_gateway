"""Entry point for the UNO Q FastAPI Backend."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import load_settings
from app.db import BackendDatabase
from app.routers import alerts, automation, devices, modbus, onboarding, relays, system, ws
from app.services.automation_engine import AutomationEngine
from app.services.mqtt_live import LiveMqttHub

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = load_settings()
    db = BackendDatabase(settings.sqlite_db_path)
    db.ensure_ui_tables()

    hub = LiveMqttHub(
        host=settings.mqtt_host,
        port=settings.mqtt_port,
        username=settings.mqtt_username,
        password=settings.mqtt_password,
    )
    hub.start(asyncio.get_running_loop())

    engine = AutomationEngine(db=db, hub=hub, gateway_http_url=settings.gateway_http_url)
    engine.start()

    app.state.settings = settings
    app.state.db = db
    app.state.hub = hub
    app.state.engine = engine
    try:
        yield
    finally:
        await engine.stop()
        hub.stop()


app = FastAPI(title="UNO Q Edge Gateway API", version="0.1.0", lifespan=lifespan)

settings_for_cors = load_settings()
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings_for_cors.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
async def health() -> dict:
    return {"status": "ok", "service": "unoq_backend"}


app.include_router(onboarding.router)
app.include_router(devices.router)
app.include_router(relays.router)
app.include_router(automation.router)
app.include_router(modbus.router)
app.include_router(alerts.router)
app.include_router(system.router)
app.include_router(ws.router)
