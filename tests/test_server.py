import asyncio

from aiohttp.test_utils import TestClient, TestServer

from remote.backend import DemoBackend
from remote.server import create_app


def run(coro):
    return asyncio.run(coro)


async def _client():
    backend = DemoBackend()
    client = TestClient(TestServer(create_app(backend)))
    await client.start_server()
    return client, backend


def test_page_and_status():
    async def go():
        client, _ = await _client()
        try:
            res = await client.get("/")
            assert res.status == 200
            assert "Remote" in await res.text()
            res = await client.get("/app.js")
            assert res.status == 200
            st = await (await client.get("/api/status")).json()
            assert st["connected"] and st["demo"]
            services = await (await client.get("/api/services")).json()
            assert [s["id"] for s in services] == ["netflix", "appletv", "disney", "fibe", "prime", "tsn"]
        finally:
            await client.close()
    run(go())


def test_buttons_and_launch():
    async def go():
        client, backend = await _client()
        try:
            assert (await client.post("/api/key/up", json={})).status == 200
            assert (await client.post("/api/key/select", json={"action": "hold"})).status == 200
            res = await client.post("/api/launch/tsn")
            assert (await res.json())["message"] == "Opening TSN"
            assert backend.log == [("press", "up", "tap"), ("press", "select", "hold"), ("launch", "TSN")]
        finally:
            await client.close()
    run(go())


def test_voice_command():
    async def go():
        client, backend = await _client()
        try:
            data = await (await client.post("/api/command", json={"text": "open disney plus then pause"})).json()
            assert data["ok"]
            assert backend.log == [("launch", "Disney+"), ("press", "pause", "tap")]
            data = await (await client.post("/api/command", json={"text": "blah blah"})).json()
            assert not data["ok"]
            data = await (await client.post("/api/command", json={"text": "open crunchyroll"})).json()
            assert data["ok"] is False and "Couldn't find" in data["message"]
        finally:
            await client.close()
    run(go())


def test_skip_and_volume():
    async def go():
        client, backend = await _client()
        try:
            await client.post("/api/action", json={"type": "skip", "seconds": -10})
            await client.post("/api/command", json={"text": "volume up 2"})
            assert backend.log == [("skip", -10), ("volume", "up"), ("volume", "up")]
        finally:
            await client.close()
    run(go())
