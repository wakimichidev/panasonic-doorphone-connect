"""`select.<base>_door` — which door the camera shows while nothing rings."""

from __future__ import annotations

from typing import Any

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import DoorphoneRuntime, build_device_info
from .const import DOMAIN, DOORS


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    runtime: DoorphoneRuntime = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([DoorSelect(runtime, entry)])


class DoorSelect(SelectEntity):
    _attr_should_poll = False
    _attr_icon = "mdi:cctv"
    _attr_options = [str(d) for d in DOORS]

    def __init__(self, runtime: DoorphoneRuntime, entry: ConfigEntry) -> None:
        self._runtime = runtime
        self._attr_unique_id = f"{entry.entry_id}_door_select"
        self._attr_name = "Door"
        self._attr_device_info = build_device_info(entry)

    async def async_added_to_hass(self) -> None:
        self._runtime.listeners.append(self._handle_event)
        await self._refresh()

    async def async_will_remove_from_hass(self) -> None:
        if self._handle_event in self._runtime.listeners:
            self._runtime.listeners.remove(self._handle_event)

    async def _refresh(self) -> None:
        try:
            door = (await self._runtime.client.get_state()).selected_door
        except Exception:  # noqa: BLE001 - the daemon may still be starting
            door = None
        self._attr_current_option = str(door) if door in DOORS else None

    async def async_select_option(self, option: str) -> None:
        if self._runtime.ringing or self._runtime.talking:
            raise HomeAssistantError("呼び出し中・通話中は切り替えられません")
        await self._runtime.client.select_door(int(option))
        self._attr_current_option = option
        self.async_write_ha_state()

    @callback
    def _handle_event(self, event: dict[str, Any]) -> None:
        if event.get("event") == "events.connected":
            # The daemon forgets the choice when it restarts.
            self.hass.async_create_task(self._refresh_and_write())
        elif event.get("event") == "door.selected":
            self._attr_current_option = str(event.get("door_no"))
            self.async_write_ha_state()

    async def _refresh_and_write(self) -> None:
        await self._refresh()
        self.async_write_ha_state()
