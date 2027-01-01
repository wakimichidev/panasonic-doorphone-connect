"""偽のデーモン（viana-ha の HTTP API）と、統合を読み込んだ HA。"""

from __future__ import annotations

import asyncio
import json

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import MockConfigEntry

from custom_components.panasonic_doorphone_connect.const import DOMAIN

TOKEN = "test-token"


@pytest.fixture
def hass_config_dir(hass_tmp_config_dir: str) -> str:
    return hass_tmp_config_dir


class FakeDaemon:
    def __init__(self) -> None:
        self.door = 1
        self.talkers: set[str] = set()
        self.calls: list[tuple] = []
        self.mic: list[bytes] = []
        self.fail_answer = False
        self.arm_mode = "disarmed"
        self.sensors = [{"number": 71, "name": "Kitchen", "open": True}]
        self.security_status = 200
        self.security_asked: list[str] = []
        self.events: list[asyncio.Queue] = []
        self.audio: list[asyncio.Queue] = []

    def app(self) -> web.Application:
        @web.middleware
        async def auth(request, handler):
            if request.path != "/state" and request.headers.get("Authorization") != f"Bearer {TOKEN}":
                raise web.HTTPUnauthorized
            return await handler(request)

        app = web.Application(middlewares=[auth])
        app.router.add_get("/state", self._state)
        app.router.add_get("/events", self._events)
        app.router.add_get("/stream/audio/out", self._audio_out)
        app.router.add_post("/stream/audio/in", self._audio_in)
        app.router.add_post("/control/{what}", self._control)
        app.router.add_get("/security", self._get_security)
        app.router.add_post("/security", self._set_security)
        return app

    async def _state(self, _request):
        return web.json_response({"paired": True, "selected_door": self.door})

    async def _pump(self, request, queues, encode):
        resp = web.StreamResponse()
        await resp.prepare(request)
        queue: asyncio.Queue = asyncio.Queue()
        queues.append(queue)
        try:
            while (item := await queue.get()) is not None:
                await resp.write(encode(item))
        finally:
            queues.remove(queue)
        return resp

    async def _events(self, request):
        return await self._pump(
            request, self.events, lambda e: f"data: {json.dumps(e)}\n\n".encode()
        )

    async def _audio_out(self, request):
        return await self._pump(request, self.audio, lambda b: b)

    async def _audio_in(self, request):
        if request.headers["X-Talker-Token"] not in self.talkers:
            raise web.HTTPForbidden
        self.mic.append(await request.read())
        return web.Response(status=204)

    async def _get_security(self, request):
        self.security_asked.append(request.query["sensors"])
        if self.security_status != 200:
            return web.Response(status=self.security_status, text="no")
        answer = {"arm_mode": self.arm_mode}
        if request.query["sensors"] == "true":
            answer["sensors"] = self.sensors
        return web.json_response(answer)

    async def _set_security(self, request):
        if self.security_status != 200:
            return web.Response(status=self.security_status, text="no")
        self.arm_mode = (await request.json())["arm_mode"]
        return web.Response(status=204)

    async def _control(self, request):
        what, body = request.match_info["what"], await request.json()
        self.calls.append((what, body))
        if what == "door":
            self.door = body["door_no"]
        elif what == "answer":
            if self.fail_answer:
                raise web.HTTPInternalServerError
            self.talkers.add(body["talker_id"])
        elif what == "hangup":
            self.talkers.discard(body["talker_id"])
        return web.json_response({})

    def emit(self, event: dict) -> None:
        for queue in self.events:
            queue.put_nowait(event)

    def ring(self, active: bool, door: int = 2) -> None:
        self.emit({"event": "doorphone.ring", "active": active, "device_no": door if active else None})

    def made(self, what: str) -> list[dict]:
        return [body for name, body in self.calls if name == what]

    async def stop(self) -> None:
        for queue in [*self.events, *self.audio]:
            queue.put_nowait(None)


async def until(check, timeout: float = 3.0) -> None:
    """Wait for real network traffic; fails if it never happens."""
    async with asyncio.timeout(timeout):
        while not check():
            await asyncio.sleep(0.01)


@pytest.fixture
async def daemon(socket_enabled):
    fake = FakeDaemon()
    server = TestServer(fake.app())
    await server.start_server()
    fake.url = str(server.make_url("")).rstrip("/")
    yield fake
    await fake.stop()
    await server.close()


@pytest.fixture
async def entry(hass, daemon):
    assert await async_setup_component(hass, "http", {})
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={"daemon_url": daemon.url, "auth_token": TOKEN, "name": "Doorphone"},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await until(lambda: daemon.events)
    yield entry
    if entry.state.recoverable:
        await hass.config_entries.async_unload(entry.entry_id)
