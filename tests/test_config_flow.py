"""登録の画面（Config Flow）。デーモンは偽物。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer
from homeassistant.config_entries import SOURCE_USER
from homeassistant.data_entry_flow import FlowResultType

from custom_components.panasonic_doorphone_connect.const import DISCOVERY_FILENAME, DOMAIN

BASE = {"lan_ip": "192.0.2.10", "mac": "00:00:5e:00:53:01", "model": "KX-HNB600"}


class UnpairedDaemon:
    def __init__(self) -> None:
        self.requests: list[dict] = []
        self.answers: list[tuple[int, str]] = []

    def app(self) -> web.Application:
        app = web.Application()
        app.router.add_get("/state", self._state)
        app.router.add_post("/discover", self._discover)
        app.router.add_post("/pair", self._pair)
        return app

    async def _state(self, _request):
        return web.json_response({"paired": False})

    async def _discover(self, _request):
        return web.json_response({"found": True, "accepting": False, "base": BASE})

    async def _pair(self, request):
        body = await request.json()
        self.requests.append(body)
        if self.answers:
            status, text = self.answers.pop(0)
            return web.Response(status=status, text=text)
        return web.json_response(
            {"base": {**BASE, "viana_id": "0000000000000001", "display_name": body["display_name"]}}
        )


@pytest.fixture
async def daemon(hass, socket_enabled, monkeypatch):
    monkeypatch.setattr(
        "custom_components.panasonic_doorphone_connect.async_setup_entry", _setup_ok
    )
    fake = UnpairedDaemon()
    server = TestServer(fake.app())
    await server.start_server()
    path = Path(hass.config.path(DISCOVERY_FILENAME))
    path.write_text(json.dumps({"daemon_url": str(server.make_url("")), "auth_token": "t"}))
    yield fake
    await server.close()


async def _setup_ok(_hass, _entry) -> bool:
    return True


async def _open(hass):
    form = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert (form["type"], form["step_id"]) == (FlowResultType.FORM, "credentials")
    return form


async def _submit(hass, form, data):
    return await hass.config_entries.flow.async_configure(form["flow_id"], data)


async def test_registers_without_a_password(hass, daemon) -> None:
    form = await _submit(hass, await _open(hass), {"display_name": "HA"})
    assert form["step_id"] == "pair"
    done = await _submit(hass, form, {})
    assert done["type"] is FlowResultType.CREATE_ENTRY
    assert done["title"] == "HA"
    assert done["result"].unique_id == "0000000000000001"
    assert len(daemon.requests) == 1
    assert "base_login_password" not in daemon.requests[0]


@pytest.mark.parametrize(
    ("answer", "error"),
    [
        ((500, "pair: CGI 108 refused"), "pair_failed"),
        ((401, "base rejected login password (CGI 107 result=400)"), "wrong_password"),
    ],
)
async def test_a_refusal_leads_back_to_the_password(hass, daemon, answer, error) -> None:
    daemon.answers = [answer]
    form = await _submit(hass, await _open(hass), {"display_name": "HA"})
    form = await _submit(hass, form, {})
    assert (form["step_id"], form["errors"]) == ("credentials", {"base": error})
    form = await _submit(hass, form, {"display_name": "HA", "base_login_password": "abcd1234"})
    done = await _submit(hass, form, {})
    assert done["type"] is FlowResultType.CREATE_ENTRY
    assert daemon.requests[1]["base_login_password"] == "abcd1234"


async def test_a_timeout_can_be_retried_in_place(hass, daemon) -> None:
    daemon.answers = [(408, "pair button was not pressed in time")]
    form = await _submit(hass, await _open(hass), {"display_name": "HA"})
    form = await _submit(hass, form, {})
    assert (form["step_id"], form["errors"]) == ("pair", {"base": "pair_timeout"})
    done = await _submit(hass, form, {})
    assert done["type"] is FlowResultType.CREATE_ENTRY
