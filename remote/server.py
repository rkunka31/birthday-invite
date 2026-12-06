"""Web server: serves the tablet app and a small JSON API."""

import asyncio
import logging
from pathlib import Path

from aiohttp import web

from .backend import RemoteError
from .commands import describe, parse

WEB_DIR = Path(__file__).resolve().parent.parent / "web"
log = logging.getLogger("remote")


def create_app(backend) -> web.Application:
    app = web.Application(middlewares=[_errors])
    lock = asyncio.Lock()  # one command at a time, in order

    routes = web.RouteTableDef()

    @routes.get("/")
    async def index(request):
        return web.FileResponse(WEB_DIR / "index.html", headers={"Cache-Control": "no-cache"})

    @routes.get("/api/status")
    async def status(request):
        return web.json_response(await backend.status())

    @routes.get("/api/services")
    async def services(request):
        return web.json_response(backend.services())

    @routes.get("/api/artwork")
    async def artwork(request):
        data, mimetype = await backend.artwork()
        if not data:
            raise web.HTTPNoContent()
        return web.Response(body=data, content_type=mimetype or "image/jpeg",
                            headers={"Cache-Control": "max-age=3600"})

    @routes.post("/api/key/{key}")
    async def key(request):
        body = await _json(request)
        async with lock:
            await backend.press(request.match_info["key"], body.get("action", "tap"))
        return web.json_response({"ok": True})

    @routes.post("/api/launch/{service}")
    async def launch(request):
        async with lock:
            label = await backend.launch(request.match_info["service"], None)
        return web.json_response({"ok": True, "message": f"Opening {label}"})

    @routes.post("/api/action")
    async def action(request):
        body = await _json(request)
        async with lock:
            messages = await backend.run_actions([body])
        return web.json_response({"ok": True, "message": " · ".join(messages)})

    @routes.post("/api/command")
    async def command(request):
        body = await _json(request)
        text = (body.get("text") or "").strip()
        actions = parse(text)
        if not actions:
            return web.json_response({
                "ok": False, "heard": text, "actions": [],
                "message": "Sorry, I didn't get that. Try “open Netflix” or “pause”.",
            })
        async with lock:
            messages = await backend.run_actions(actions)
        return web.json_response({"ok": True, "heard": text, "actions": actions,
                                  "message": " · ".join(messages)})

    @routes.post("/api/parse")
    async def parse_only(request):
        body = await _json(request)
        actions = parse(body.get("text", ""))
        return web.json_response({"actions": actions, "summary": [describe(a) for a in actions]})

    @routes.post("/api/scan")
    async def scan(request):
        body = await _json(request)
        return web.json_response({"devices": await backend.scan(body.get("host"))})

    @routes.post("/api/pair/start")
    async def pair_start(request):
        body = await _json(request)
        return web.json_response(await backend.pair_start(body["identifier"], body.get("host")))

    @routes.post("/api/pair/pin")
    async def pair_pin(request):
        body = await _json(request)
        return web.json_response(await backend.pair_pin(str(body.get("pin", "")).strip()))

    @routes.post("/api/forget")
    async def forget(request):
        await backend.forget()
        return web.json_response({"ok": True})

    app.add_routes(routes)
    app.router.add_static("/", WEB_DIR, append_version=False)

    async def on_startup(app):
        await backend.start()

    app.on_startup.append(on_startup)
    return app


async def _json(request) -> dict:
    if not request.can_read_body:
        return {}
    try:
        data = await request.json()
    except ValueError:
        raise web.HTTPBadRequest(text="Expected JSON")
    return data if isinstance(data, dict) else {}


@web.middleware
async def _errors(request, handler):
    try:
        return await handler(request)
    except web.HTTPException:
        raise
    except RemoteError as exc:
        return web.json_response({"ok": False, "message": str(exc)}, status=409)
    except asyncio.TimeoutError:
        return web.json_response({"ok": False, "message": "The Apple TV didn't answer in time."},
                                 status=504)
    except Exception as exc:  # report, don't crash the remote
        log.exception("Request failed")
        name = exc.__class__.__name__
        return web.json_response({"ok": False, "message": f"{name}: {exc}" if str(exc) else name},
                                 status=500)
