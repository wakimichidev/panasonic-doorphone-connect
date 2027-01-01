"""The base's own arm mode. Only with the option turned on.

Based on iot-develop-ja/panasonic-doorphone (MIT); see NOTICE.
"""

from __future__ import annotations

import aiohttp
from homeassistant.components.alarm_control_panel import (
    AlarmControlPanelEntity,
    AlarmControlPanelEntityFeature,
    AlarmControlPanelState,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import DoorphoneRuntime, build_device_info
from .const import CONF_ALARM, DOMAIN
from .daemon import DaemonError
from .security import SecurityCoordinator

_STATES = {
    "disarmed": AlarmControlPanelState.DISARMED,
    "home": AlarmControlPanelState.ARMED_HOME,
    "away": AlarmControlPanelState.ARMED_AWAY,
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    runtime: DoorphoneRuntime = hass.data[DOMAIN][entry.entry_id]
    if runtime.security and entry.options.get(CONF_ALARM):
        async_add_entities([DoorphoneAlarm(runtime.security, entry)])


class DoorphoneAlarm(CoordinatorEntity[SecurityCoordinator], AlarmControlPanelEntity):
    _attr_name = "Alarm"
    _attr_code_format = None
    _attr_code_arm_required = False
    _attr_supported_features = (
        AlarmControlPanelEntityFeature.ARM_HOME | AlarmControlPanelEntityFeature.ARM_AWAY
    )

    def __init__(self, coordinator: SecurityCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry.entry_id}_alarm"
        self._attr_device_info = build_device_info(entry)

    @property
    def alarm_state(self) -> AlarmControlPanelState | None:
        return _STATES.get(self.coordinator.data["arm_mode"])

    async def _set(self, mode: str) -> None:
        try:
            await self.coordinator.client.set_arm_mode(mode)
        except (DaemonError, aiohttp.ClientError, TimeoutError) as err:
            raise HomeAssistantError(f"警戒モードを変えられませんでした: {err}") from err
        finally:
            # Also after a failure: show what the base really has.
            await self.coordinator.async_request_refresh()

    async def async_alarm_disarm(self, code: str | None = None) -> None:
        await self._set("disarmed")

    async def async_alarm_arm_home(self, code: str | None = None) -> None:
        await self._set("home")

    async def async_alarm_arm_away(self, code: str | None = None) -> None:
        await self._set("away")
