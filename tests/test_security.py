"""警戒モードと窓センサー。どちらも設定で有効にしたときだけ動く。"""

from __future__ import annotations

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.exceptions import HomeAssistantError

from custom_components.panasonic_doorphone_connect.const import DOMAIN

from .conftest import until
from .test_intercom import entity


async def turn_on(hass, entry, daemon, **options) -> None:
    form = await hass.config_entries.options.async_init(entry.entry_id)
    await hass.config_entries.options.async_configure(
        form["flow_id"], {"alarm": False, "window_sensors": False, **options}
    )
    await until(lambda: entry.state is ConfigEntryState.LOADED and daemon.security_asked)
    await until(lambda: hass.data[DOMAIN][entry.entry_id].security.data or daemon.security_status != 200)


async def test_off_by_default(hass, entry, daemon) -> None:
    assert hass.data[DOMAIN][entry.entry_id].security is None
    assert not hass.states.async_entity_ids("alarm_control_panel")
    assert daemon.security_asked == []


async def test_alarm_shows_and_sets_the_mode(hass, entry, daemon) -> None:
    await turn_on(hass, entry, daemon, alarm=True)
    alarm = entity(hass, entry, "alarm")
    await until(lambda: hass.states.get(alarm))
    assert hass.states.get(alarm).state == "disarmed"
    assert set(daemon.security_asked) == {"false"}, "the sensor list was not asked for"
    for service, mode, state in (
        ("alarm_arm_home", "home", "armed_home"),
        ("alarm_arm_away", "away", "armed_away"),
        ("alarm_disarm", "disarmed", "disarmed"),
    ):
        await hass.services.async_call("alarm_control_panel", service, {"entity_id": alarm}, blocking=True)
        assert daemon.arm_mode == mode
        await hass.data[DOMAIN][entry.entry_id].security.async_refresh()
        assert hass.states.get(alarm).state == state


async def test_a_failed_change_is_reported_and_not_shown(hass, entry, daemon) -> None:
    await turn_on(hass, entry, daemon, alarm=True)
    alarm = entity(hass, entry, "alarm")
    daemon.security_status = 503
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            "alarm_control_panel", "alarm_arm_away", {"entity_id": alarm}, blocking=True
        )
    assert hass.states.get(alarm).state == "disarmed"


async def test_an_old_state_is_not_kept_for_long(hass, entry, daemon) -> None:
    await turn_on(hass, entry, daemon, alarm=True)
    alarm = entity(hass, entry, "alarm")
    security = hass.data[DOMAIN][entry.entry_id].security
    daemon.security_status = 503
    for state in ("disarmed", "disarmed", "unavailable"):
        await security.async_refresh()
        assert hass.states.get(alarm).state == state
    daemon.security_status = 200
    await security.async_refresh()
    assert hass.states.get(alarm).state == "disarmed"


async def test_window_sensors(hass, entry, daemon) -> None:
    await turn_on(hass, entry, daemon, window_sensors=True)
    assert not hass.states.async_entity_ids("alarm_control_panel")
    window = entity(hass, entry, "window_71")
    await until(lambda: hass.states.get(window))
    assert hass.states.get(window).state == "on"
    security = hass.data[DOMAIN][entry.entry_id].security
    daemon.sensors = [
        {"number": 71, "name": "Kitchen", "open": False},
        {"number": 72, "name": "Bath", "open": False},
    ]
    await security.async_refresh()
    await hass.async_block_till_done(wait_background_tasks=False)
    assert hass.states.get(window).state == "off"
    assert hass.states.get(entity(hass, entry, "window_72")).state == "off"
    daemon.security_status = 502
    await security.async_refresh()
    assert hass.states.get(window).state == "unavailable"


async def test_the_doorbell_survives_a_base_that_does_not_answer(hass, entry, daemon) -> None:
    daemon.security_status = 502
    await turn_on(hass, entry, daemon, alarm=True, window_sensors=True)
    assert entry.state is ConfigEntryState.LOADED
    await until(lambda: hass.states.get(entity(hass, entry, "ring")))
    assert hass.states.get(entity(hass, entry, "ring")).state == "off"
