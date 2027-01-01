"""Arm mode and window sensors, polled from the base through the daemon.

Based on iot-develop-ja/panasonic-doorphone (MIT); see NOTICE.
"""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

import aiohttp
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import CONF_WINDOW_SENSORS, DOMAIN
from .daemon import DaemonBusy, DaemonClient, DaemonError

_LOGGER = logging.getLogger(__name__)
POLL_INTERVAL = timedelta(seconds=30)
# How many polls in a row may find the base busy before the old state is dropped.
MAX_BUSY = 2


class SecurityCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """`data` is `{"arm_mode": str, "sensors": {number: {"name", "open"}}}`."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, client: DaemonClient) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN} security",
            config_entry=entry,
            update_interval=POLL_INTERVAL,
        )
        self.client = client
        self._busy = 0
        self._with_sensors = entry.options.get(CONF_WINDOW_SENSORS, False)

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            answer = await self.client.get_security(sensors=self._with_sensors)
        except DaemonBusy as err:
            self._busy += 1
            if self.data is None or self._busy > MAX_BUSY:
                raise UpdateFailed(str(err)) from err
            return self.data
        except (DaemonError, aiohttp.ClientError, TimeoutError) as err:
            raise UpdateFailed(str(err)) from err
        self._busy = 0
        sensors = answer.get("sensors") or []
        return {
            "arm_mode": answer["arm_mode"],
            "sensors": {s["number"]: s for s in sensors},
        }
