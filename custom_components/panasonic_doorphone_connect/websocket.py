"""WebSocket commands behind the intercom card.

`info`   — the entities the card needs, and the current call state.
`listen` — subscription: door audio (s16le 8 kHz mono, base64) + call events.
`talk`   — subscription: answers the ringing call (or speaks to the monitored
           door) and takes mic audio as binary frames. Unsubscribing, or losing
           the connection, hangs up.
"""

from __future__ import annotations

import asyncio
import base64
import logging
import uuid
from typing import Any

import voluptuous as vol
from homeassistant.auth.permissions.const import POLICY_CONTROL
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import Unauthorized
from homeassistant.helpers import entity_registry as er

from .const import DOMAIN, DOORS

_LOGGER = logging.getLogger(__name__)

# 60 ms of audio per message: small delay without flooding the socket.
LISTEN_CHUNK_BYTES = 960
# About 400 ms of 40 ms mic frames. Older audio is worthless in a call.
MIC_QUEUE_FRAMES = 10

_SUFFIXES = {
    "camera": "door_camera",
    "ring": "ring",
    "door_select": "door_select",
}


@callback
def async_register(hass: HomeAssistant) -> None:
    websocket_api.async_register_command(hass, ws_info)
    websocket_api.async_register_command(hass, ws_listen)
    websocket_api.async_register_command(hass, ws_talk)


def _entities(hass: HomeAssistant, entry_id: str) -> dict[str, str]:
    found = {}
    for ent in er.async_entries_for_config_entry(er.async_get(hass), entry_id):
        for key, suffix in _SUFFIXES.items():
            if ent.unique_id == f"{entry_id}_{suffix}":
                found[key] = ent.entity_id
    return found


def _resolve(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
):
    """Return (entry_id, runtime) after checking the user may use the camera."""
    runtimes = hass.data.get(DOMAIN, {})
    entry_id = msg.get("entry_id") or next(iter(runtimes), None)
    if entry_id not in runtimes:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "doorphone not found")
        return None
    camera = _entities(hass, entry_id).get("camera")
    if camera is None or not connection.user.permissions.check_entity(camera, POLICY_CONTROL):
        raise Unauthorized(entity_id=camera, permission=POLICY_CONTROL)
    return entry_id, runtimes[entry_id]


@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/info", vol.Optional("entry_id"): str}
)
@callback
def ws_info(hass, connection, msg) -> None:
    if (found := _resolve(hass, connection, msg)) is None:
        return
    entry_id, runtime = found
    connection.send_result(
        msg["id"],
        {
            "entry_id": entry_id,
            "entities": _entities(hass, entry_id),
            "doors": list(DOORS),
            "ringing": runtime.ringing,
            "talking": bool(runtime.talking),
        },
    )


@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/listen", vol.Optional("entry_id"): str}
)
@callback
def ws_listen(hass, connection, msg) -> None:
    if (found := _resolve(hass, connection, msg)) is None:
        return
    _, runtime = found
    msg_id = msg["id"]

    async def pump() -> None:
        while True:
            try:
                buf = bytearray()
                async for chunk in runtime.client.stream_audio():
                    buf += chunk
                    while len(buf) >= LISTEN_CHUNK_BYTES:
                        data = bytes(buf[:LISTEN_CHUNK_BYTES])
                        del buf[:LISTEN_CHUNK_BYTES]
                        connection.send_event(
                            msg_id,
                            {"type": "audio", "data": base64.b64encode(data).decode()},
                        )
            except Exception as err:  # noqa: BLE001 - keep listening across restarts
                _LOGGER.debug("door audio dropped: %s", err)
            await asyncio.sleep(2)

    task = hass.async_create_background_task(pump(), "doorphone listen")

    @callback
    def unsub() -> None:
        task.cancel()

    connection.subscriptions[msg_id] = unsub
    connection.send_result(msg_id)


@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/talk", vol.Optional("entry_id"): str}
)
@websocket_api.async_response
async def ws_talk(hass, connection, msg) -> None:
    if (found := _resolve(hass, connection, msg)) is None:
        return
    _, runtime = found
    client = runtime.client
    msg_id = msg["id"]
    talker = str(uuid.uuid4())
    queue: asyncio.Queue[bytes] = asyncio.Queue(MIC_QUEUE_FRAMES)
    # Answering a ring ends the preview session first, and that end must not
    # be taken for the end of the call.
    in_call = not runtime.ringing
    closed = False
    mic_task: asyncio.Task | None = None

    @callback
    def on_mic(_hass, _connection, payload: bytes) -> None:
        if closed or not payload or len(payload) % 2:
            return
        if queue.full():
            queue.get_nowait()
        queue.put_nowait(payload)

    handler_id, remove_handler = connection.async_register_binary_handler(on_mic)

    @callback
    def close(reason: str | None) -> None:
        """End the call once. `reason` is told to the card unless it left."""
        nonlocal closed
        if closed:
            return
        closed = True
        remove_handler()
        if on_event in runtime.listeners:
            runtime.listeners.remove(on_event)
        runtime.talking.discard(talker)
        if mic_task is not None:
            mic_task.cancel()
        hass.async_create_task(_hangup(client, talker))
        if reason is not None:
            connection.send_event(msg_id, {"type": "ended", "reason": reason})

    @callback
    def on_event(event: dict[str, Any]) -> None:
        nonlocal in_call
        name = event.get("event")
        if name == "monitor.started":
            in_call = True
        elif name == "monitor.ended" and in_call:
            close("ended")

    async def send_mic() -> None:
        while True:
            pcm = await queue.get()
            try:
                accepted = await client.send_audio(talker, pcm)
            except Exception as err:  # noqa: BLE001
                _LOGGER.warning("sending mic audio failed: %s", err)
                close("error")
                return
            if not accepted:
                close("ended")
                return

    runtime.listeners.append(on_event)
    runtime.talking.add(talker)
    connection.subscriptions[msg_id] = lambda: close(None)
    try:
        await client.answer(talker, "ha-card")
    except Exception as err:  # noqa: BLE001
        _LOGGER.warning("answer failed: %s", err)
        connection.subscriptions.pop(msg_id, None)
        close(None)
        connection.send_error(msg_id, websocket_api.ERR_UNKNOWN_ERROR, "answer failed")
        return
    if closed:
        # The card left while the answer was on its way.
        await _hangup(client, talker)
        return
    mic_task = hass.async_create_background_task(send_mic(), "doorphone mic")
    connection.send_result(msg_id)
    connection.send_event(msg_id, {"type": "ready", "handler_id": handler_id})


async def _hangup(client, talker: str) -> None:
    try:
        await client.hangup(talker)
    except Exception as err:  # noqa: BLE001
        _LOGGER.warning("hangup failed: %s", err)
