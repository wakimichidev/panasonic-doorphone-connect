"""設定の読み込み・台の切り替え・応答・声の受け渡し・切断を、偽のデーモンで確かめる。"""

from __future__ import annotations

import base64

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er

from custom_components.panasonic_doorphone_connect.const import DOMAIN

from .conftest import TOKEN, until


def entity(hass, entry, suffix: str) -> str:
    return next(
        e.entity_id
        for e in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
        if e.unique_id == f"{entry.entry_id}_{suffix}"
    )


async def subscribe(ws, kind: str) -> int:
    await ws.send_json_auto_id({"type": f"{DOMAIN}/{kind}"})
    reply = await ws.receive_json()
    assert reply["success"], reply
    return reply["id"]


async def start_talk(ws) -> tuple[int, int]:
    msg_id = await subscribe(ws, "talk")
    event = (await ws.receive_json())["event"]
    assert event["type"] == "ready"
    return msg_id, event["handler_id"]


async def ring(hass, entry, daemon, active: bool = True) -> None:
    daemon.ring(active)
    runtime = hass.data[DOMAIN][entry.entry_id]
    await until(lambda: runtime.ringing is active)


async def test_smoke(hass, entry) -> None:
    assert entry.state is ConfigEntryState.LOADED
    ids = {
        e.unique_id.removeprefix(f"{entry.entry_id}_")
        for e in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
    }
    assert ids == {"ring", "door_camera", "answer", "hangup", "door_select"}
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED


async def test_card_is_served(hass, entry, hass_client) -> None:
    resp = await (await hass_client()).get(f"/{DOMAIN}/doorphone-card.js")
    assert resp.status == 200
    assert "doorphone-card" in await resp.text()


async def test_stream_token_is_redacted_in_logs(hass, entry, daemon) -> None:
    from homeassistant.components.camera.helper import get_camera_from_entity_id
    from homeassistant.components.stream import redact_credentials

    camera = get_camera_from_entity_id(hass, entity(hass, entry, "door_camera"))
    source = await camera.stream_source()
    assert source.startswith(f"{daemon.url}/stream/video?")
    assert TOKEN in source
    assert TOKEN not in redact_credentials(source)


async def test_door_select(hass, entry, daemon) -> None:
    door = entity(hass, entry, "door_select")
    assert hass.states.get(door).state == "1"
    await hass.services.async_call(
        "select", "select_option", {"entity_id": door, "option": "3"}, blocking=True
    )
    assert daemon.made("door") == [{"door_no": 3}]
    assert hass.states.get(door).state == "3"
    daemon.emit({"event": "door.selected", "door_no": 2})
    await until(lambda: hass.states.get(door).state == "2")


async def test_door_select_refused_while_ringing(hass, entry, daemon) -> None:
    await ring(hass, entry, daemon)
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            "select",
            "select_option",
            {"entity_id": entity(hass, entry, "door_select"), "option": "3"},
            blocking=True,
        )
    assert daemon.made("door") == []


async def test_info(hass, entry, hass_ws_client) -> None:
    ws = await hass_ws_client(hass)
    await ws.send_json_auto_id({"type": f"{DOMAIN}/info"})
    info = (await ws.receive_json())["result"]
    assert info["doors"] == [1, 2, 3]
    assert info["entities"] == {
        "camera": entity(hass, entry, "door_camera"),
        "ring": entity(hass, entry, "ring"),
        "door_select": entity(hass, entry, "door_select"),
    }


@pytest.mark.parametrize("kind", ["info", "listen", "talk"])
async def test_read_only_user_is_refused(
    hass, entry, daemon, hass_ws_client, hass_read_only_access_token, kind
) -> None:
    ws = await hass_ws_client(hass, hass_read_only_access_token)
    await ws.send_json_auto_id({"type": f"{DOMAIN}/{kind}"})
    reply = await ws.receive_json()
    assert not reply["success"]
    assert reply["error"]["code"] == "unauthorized"
    assert daemon.made("answer") == []


async def test_listen_never_answers(hass, entry, daemon, hass_ws_client) -> None:
    ws = await hass_ws_client(hass)
    msg_id = await subscribe(ws, "listen")
    await until(lambda: daemon.audio)
    pcm = bytes(range(240)) * 4
    daemon.audio[0].put_nowait(pcm[:500])
    daemon.audio[0].put_nowait(pcm[500:])
    event = (await ws.receive_json())["event"]
    assert base64.b64decode(event["data"]) == pcm
    await ws.send_json_auto_id({"type": "unsubscribe_events", "subscription": msg_id})
    assert (await ws.receive_json())["success"]
    assert daemon.calls == []


async def test_answer_talk_and_hang_up(hass, entry, daemon, hass_ws_client) -> None:
    await ring(hass, entry, daemon)
    ws = await hass_ws_client(hass)
    msg_id, handler = await start_talk(ws)
    talker = daemon.made("answer")[0]["talker_id"]
    # Answering ends the preview; the call must survive that.
    daemon.emit({"event": "monitor.ended"})
    daemon.emit({"event": "monitor.started"})
    await ws.send_bytes(bytes([handler]) + b"\x01\x02" * 320)
    await until(lambda: daemon.mic)
    assert daemon.mic == [b"\x01\x02" * 320]
    assert daemon.made("hangup") == []
    await ws.send_json_auto_id({"type": "unsubscribe_events", "subscription": msg_id})
    assert (await ws.receive_json())["success"]
    await until(lambda: daemon.made("hangup"))
    assert daemon.made("hangup") == [{"talker_id": talker}]
    assert not hass.data[DOMAIN][entry.entry_id].talking


async def test_lost_connection_hangs_up(hass, entry, daemon, hass_ws_client) -> None:
    await ring(hass, entry, daemon)
    ws = await hass_ws_client(hass)
    await start_talk(ws)
    await ws.close()
    await until(lambda: daemon.made("hangup"))
    assert not daemon.talkers


async def test_call_ended_by_the_base(hass, entry, daemon, hass_ws_client) -> None:
    await ring(hass, entry, daemon)
    ws = await hass_ws_client(hass)
    await start_talk(ws)
    daemon.emit({"event": "monitor.started"})
    daemon.emit({"event": "monitor.ended"})
    assert (await ws.receive_json())["event"] == {"type": "ended", "reason": "ended"}
    await until(lambda: len(daemon.made("hangup")) == 1)


async def test_nothing_to_talk_to(hass, entry, daemon, hass_ws_client) -> None:
    """The daemon drops the talker when nothing rings and no camera is open."""
    ws = await hass_ws_client(hass)
    _, handler = await start_talk(ws)
    daemon.talkers.clear()
    await ws.send_bytes(bytes([handler]) + b"\x00\x00" * 320)
    assert (await ws.receive_json())["event"] == {"type": "ended", "reason": "ended"}


async def test_failed_answer(hass, entry, daemon, hass_ws_client) -> None:
    daemon.fail_answer = True
    ws = await hass_ws_client(hass)
    await ws.send_json_auto_id({"type": f"{DOMAIN}/talk"})
    assert not (await ws.receive_json())["success"]
    assert not hass.data[DOMAIN][entry.entry_id].talking
