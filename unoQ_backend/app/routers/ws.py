"""WebSocket endpoint streaming live telemetry, LWT status, alerts, and onboarding popups."""

from __future__ import annotations

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

router = APIRouter(tags=["ws"])


@router.websocket("/api/ws")
async def websocket_stream(websocket: WebSocket) -> None:
    await websocket.accept()
    hub = websocket.app.state.hub
    queue = hub.register_ws()
    try:
        await websocket.send_json({"type": "snapshot", "data": hub.get_snapshot()})
        while True:
            event = await queue.get()
            await websocket.send_json(event)
    except WebSocketDisconnect:
        pass
    finally:
        hub.unregister_ws(queue)
