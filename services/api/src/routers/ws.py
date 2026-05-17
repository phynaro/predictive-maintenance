"""
WebSocket — real-time sensor readings feed for the dashboard.

WS /ws/readings/{site_id}
  The client connects and receives a JSON message for every poll cycle
  where at least one reading was published by the edge.

  Message format (same shape as MQTT +/readings payload):
    {
      "edge_id":  "edge-site-001",
      "ts":       1747382400000,
      "readings": [
        {
          "device_id":    "...",
          "parameter_id": "...",
          "logical_name": "motor_current",
          "site_id":      "...",
          "value":        15.23,
          "unit":         "A",
          "ts_ms":        1747382400000
        },
        ...
      ]
    }

The API's MQTT client fans out readings to asyncio.Queues registered
per site_id. This WebSocket handler pops from its queue and forwards
to the browser client.
"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from fastapi.websockets import WebSocketState

from ..mqtt_client import get_mqtt_client

router = APIRouter(tags=["websocket"])

WS_QUEUE_MAX = 100   # max buffered messages per connection before dropping


@router.websocket("/ws/readings/{site_id}")
async def ws_readings(websocket: WebSocket, site_id: str):
    """
    Live sensor readings stream for a given site.
    Backed by the API's MQTT subscription to +/readings.
    """
    await websocket.accept()

    mqtt   = get_mqtt_client()
    queue: asyncio.Queue = asyncio.Queue(maxsize=WS_QUEUE_MAX)

    mqtt.subscribe_ws(site_id, queue)

    try:
        while websocket.client_state == WebSocketState.CONNECTED:
            try:
                # Wait for the next reading batch (timeout allows checking WS state)
                message = await asyncio.wait_for(queue.get(), timeout=30.0)
                await websocket.send_json(message)
            except asyncio.TimeoutError:
                # Send a keepalive ping so the browser doesn't close the connection
                try:
                    await websocket.send_json({"type": "ping"})
                except Exception:
                    break
    except WebSocketDisconnect:
        pass
    finally:
        mqtt.unsubscribe_ws(site_id, queue)
