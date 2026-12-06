"""Talks to the Apple TV.

AppleTVBackend uses pyatv. DemoBackend fakes an Apple TV so the app can be
tried (and tested) without one: run with --demo.
"""

import asyncio
import json
import logging
import time
from pathlib import Path

from .commands import describe
from .services import SERVICES, SERVICES_BY_ID, match_installed, resolve_app

log = logging.getLogger("remote")

SETTINGS_FILE = Path.home() / ".atv-remote.json"


class RemoteError(Exception):
    """An error the UI can show as-is."""


def load_settings() -> dict:
    try:
        return json.loads(SETTINGS_FILE.read_text())
    except (FileNotFoundError, ValueError):
        return {}


def save_settings(settings: dict) -> None:
    SETTINGS_FILE.write_text(json.dumps(settings, indent=2))


class BaseBackend:
    """Shared command handling. Subclasses implement the device calls."""

    name = "Apple TV"

    async def run_actions(self, actions: list[dict]) -> list[str]:
        done = []
        launched = None
        for action in actions:
            try:
                result = await self.run_action(action)
            except RemoteError:
                if action["type"] == "text" and launched:
                    # The app opened but its search box isn't up yet.
                    done.append(f"Open search in {launched}, then say “type {action['text']}”")
                    continue
                raise
            if action["type"] == "launch":
                launched = (result or "").replace("Opening ", "") or "the app"
            done.append(result or describe(action))
        return done

    async def run_action(self, action: dict) -> str | None:
        kind = action["type"]
        if kind == "key":
            for i in range(action.get("times", 1)):
                await self.press(action["key"], action.get("action", "tap"))
                if action.get("times", 1) > 1:
                    await asyncio.sleep(0.15)
            return None
        if kind == "launch":
            label = await self.launch(action.get("service"), action.get("app"))
            await asyncio.sleep(0.2)
            return f"Opening {label}"
        if kind == "skip":
            await self.skip(action["seconds"])
            return None
        if kind == "seek":
            await self.seek(action["position"])
            return None
        if kind == "volume":
            for _ in range(action.get("steps", 1)):
                await self.volume(action["direction"])
            return None
        if kind == "volume_set":
            await self.set_volume(action["level"])
            return None
        if kind == "power":
            await self.power(action["on"])
            return None
        if kind == "text":
            await self.type_text(action["text"])
            return None
        if kind == "text_clear":
            await self.clear_text()
            return None
        if kind == "now_playing":
            status = await self.status()
            playing = status.get("playing") or {}
            if playing.get("title"):
                parts = [playing["title"]]
                if playing.get("series"):
                    parts.insert(0, playing["series"])
                if status.get("app"):
                    parts.append("on " + status["app"])
                return " · ".join(parts)
            return "Nothing is playing"
        raise RemoteError(f"Unknown action {kind}")

    def services(self) -> list[dict]:
        return [{"id": s["id"], "label": s["label"]} for s in SERVICES]


class AppleTVBackend(BaseBackend):
    def __init__(self, loop: asyncio.AbstractEventLoop):
        self.loop = loop
        self.settings = load_settings()
        self.atv = None
        self.storage = None
        self.pairing = None
        self.pair_queue: list = []
        self.pair_total = 0
        self.pending_settings: dict = {}
        self.pair_config = None
        self.apps_cache: list = []
        self.apps_time = 0.0
        self.playing = None
        self.connecting = False
        self.last_error = ""
        self.artwork_cache: tuple = (None, None, None)

    # ---- connection ---------------------------------------------------
    async def start(self):
        from pyatv.storage.file_storage import FileStorage

        self.storage = FileStorage.default_storage(self.loop)
        await self.storage.load()
        if self.settings.get("identifier"):
            asyncio.ensure_future(self._reconnect_loop())

    async def _reconnect_loop(self):
        delay = 2
        while self.atv is None and self.settings.get("identifier"):
            try:
                await self.connect()
                return
            except Exception as exc:  # keep trying: the TV may be asleep or offline
                self.last_error = str(exc) or exc.__class__.__name__
                log.warning("Connect failed: %s", self.last_error)
                await asyncio.sleep(delay)
                delay = min(delay * 2, 30)

    async def _find(self, identifier=None, host=None):
        import pyatv

        hosts = [host] if host else None
        found = await pyatv.scan(self.loop, identifier=identifier, hosts=hosts,
                                 timeout=5, storage=self.storage)
        return found

    async def connect(self):
        import pyatv

        if self.connecting:
            return
        self.connecting = True
        try:
            ident = self.settings["identifier"]
            host = self.settings.get("host")
            found = await self._find(identifier=ident, host=host)
            if not found and host:
                found = await self._find(identifier=ident)  # IP changed: look on the network
            if not found:
                raise RemoteError("Apple TV not found. Is it on and on the same Wi-Fi?")
            conf = found[0]
            atv = await pyatv.connect(conf, self.loop, storage=self.storage)
            self.atv = atv
            self.name = conf.name
            self.settings.update(host=str(conf.address), name=conf.name)
            save_settings(self.settings)
            atv.listener = _DeviceListener(self)
            try:
                atv.push_updater.listener = _PushListener(self)
                atv.push_updater.start()
            except Exception:
                log.info("Push updates not available")
            self.last_error = ""
            log.info("Connected to %s", conf.name)
        finally:
            self.connecting = False

    def lost(self):
        self.atv = None
        self.playing = None
        asyncio.ensure_future(self._reconnect_loop())

    def _require(self):
        if self.atv is None:
            if not self.settings.get("identifier"):
                raise RemoteError("No Apple TV paired yet. Open Settings to set one up.")
            if not self.connecting:
                asyncio.ensure_future(self._reconnect_loop())
            raise RemoteError("Connecting to Apple TV…")
        return self.atv

    # ---- pairing ------------------------------------------------------
    async def scan(self, host=None) -> list[dict]:
        found = await self._find(host=host or None)
        devices = []
        for conf in found:
            info = conf.device_info
            model = str(getattr(info, "model_str", "") or getattr(info, "model", ""))
            devices.append({
                "identifier": conf.identifier,
                "name": conf.name,
                "address": str(conf.address),
                "model": model,
                "is_apple_tv": "TV" in model or conf.get_service(_protocol("Companion")) is not None,
            })
        devices.sort(key=lambda d: (not d["is_apple_tv"], d["name"]))
        return devices

    async def pair_start(self, identifier: str, host: str | None = None) -> dict:
        from pyatv.const import PairingRequirement

        await self._close_pairing()
        found = await self._find(identifier=identifier, host=host or None)
        if not found:
            raise RemoteError("Couldn't reach that Apple TV. Try entering its IP address.")
        conf = found[0]
        queue = []
        for proto_name in ("AirPlay", "Companion"):
            service = conf.get_service(_protocol(proto_name))
            if service is None:
                continue
            if service.pairing in (PairingRequirement.Mandatory, PairingRequirement.Optional):
                if not service.credentials:
                    queue.append(proto_name)
            elif service.pairing == PairingRequirement.Disabled:
                raise RemoteError(
                    "Pairing is turned off on the Apple TV. On the TV go to Settings > "
                    "AirPlay and HomeKit > Allow Access, and choose Anyone on the Same Network.")
        self.pair_config = conf
        self.pair_queue = queue
        self.pair_total = len(queue)
        self.pending_settings = {"identifier": conf.identifier, "host": str(conf.address),
                                 "name": conf.name}
        if not queue:
            return await self._pair_done()
        return await self._pair_next()

    async def _pair_next(self) -> dict:
        import pyatv

        proto_name = self.pair_queue[0]
        self.pairing = await pyatv.pair(self.pair_config, _protocol(proto_name), self.loop,
                                        storage=self.storage)
        await self.pairing.begin()
        step = self.pair_total - len(self.pair_queue) + 1
        return {"state": "pin", "protocol": proto_name, "step": step, "steps": self.pair_total,
                "name": self.pair_config.name,
                "message": f"Enter the 4-digit code shown on {self.pair_config.name}."}

    async def pair_pin(self, pin: str) -> dict:
        if self.pairing is None:
            raise RemoteError("Pairing hasn't started.")
        self.pairing.pin(pin)
        await self.pairing.finish()
        ok = self.pairing.has_paired
        await self._close_pairing()
        if not ok:
            raise RemoteError("That code didn't work. Start again to get a new code.")
        self.pair_queue.pop(0)
        await self.storage.save()
        if self.pair_queue:
            return await self._pair_next()
        return await self._pair_done()

    async def _pair_done(self) -> dict:
        await self.storage.save()
        self.settings = self.pending_settings
        save_settings(self.settings)
        if self.atv is not None:
            self.atv.close()
            self.atv = None
        self.apps_cache = []
        await self.connect()
        return {"state": "done", "name": self.name, "message": f"Paired with {self.name}."}

    async def _close_pairing(self):
        if self.pairing is not None:
            try:
                await self.pairing.close()
            except Exception:
                pass
            self.pairing = None

    async def forget(self):
        if self.atv is not None:
            self.atv.close()
            self.atv = None
        self.settings = {}
        save_settings(self.settings)

    # ---- status -------------------------------------------------------
    async def status(self) -> dict:
        base = {
            "paired": bool(self.settings.get("identifier")),
            "connected": self.atv is not None,
            "name": self.settings.get("name") or self.name,
            "error": self.last_error if self.atv is None else "",
            "demo": False,
        }
        atv = self.atv
        if atv is None:
            return base
        try:
            playing = await asyncio.wait_for(atv.metadata.playing(), 3)
            base["playing"] = _playing_dict(playing)
        except Exception:
            base["playing"] = None
        try:
            app = atv.metadata.app
            base["app"] = app.name if app else None
            base["app_id"] = app.identifier if app else None
        except Exception:
            base["app"] = None
        try:
            base["power"] = atv.power.power_state.name.lower()
        except Exception:
            base["power"] = "unknown"
        try:
            from pyatv.const import KeyboardFocusState
            base["keyboard"] = atv.keyboard.text_focus_state == KeyboardFocusState.Focused
        except Exception:
            base["keyboard"] = False
        try:
            base["volume"] = atv.audio.volume
        except Exception:
            base["volume"] = None
        return base

    async def artwork(self):
        atv = self._require()
        playing = await atv.metadata.playing()
        key = playing.hash
        if self.artwork_cache[0] == key:
            return self.artwork_cache[1], self.artwork_cache[2]
        art = await atv.metadata.artwork(width=600, height=600)
        if art is None:
            return None, None
        self.artwork_cache = (key, art.bytes, art.mimetype)
        return art.bytes, art.mimetype

    # ---- commands -----------------------------------------------------
    async def press(self, key: str, action: str = "tap"):
        from pyatv.const import InputAction

        rc = self._require().remote_control
        input_action = {"tap": InputAction.SingleTap, "double": InputAction.DoubleTap,
                        "hold": InputAction.Hold}.get(action, InputAction.SingleTap)
        if key == "app_switcher":
            return await rc.home(InputAction.DoubleTap)
        if key in ("up", "down", "left", "right", "select", "menu", "home"):
            return await getattr(rc, key)(input_action)
        if key in ("play", "pause", "play_pause", "stop", "next", "previous", "screensaver",
                   "control_center", "guide", "channel_up", "channel_down", "top_menu"):
            return await getattr(rc, key)()
        raise RemoteError(f"Unknown button {key}")

    async def skip(self, seconds: int):
        rc = self._require().remote_control
        if seconds >= 0:
            await rc.skip_forward(seconds)
        else:
            await rc.skip_backward(-seconds)

    async def seek(self, position: int):
        await self._require().remote_control.set_position(position)

    async def volume(self, direction: str):
        atv = self._require()
        await (atv.audio.volume_up() if direction == "up" else atv.audio.volume_down())

    async def set_volume(self, level: int):
        try:
            await self._require().audio.set_volume(level)
        except Exception as exc:
            if "NotSupported" in exc.__class__.__name__:
                raise RemoteError("This setup can't set an exact volume. Use volume up/down.")
            raise

    async def power(self, on: bool):
        atv = self._require()
        await (atv.power.turn_on() if on else atv.power.turn_off())

    async def type_text(self, text: str):
        from pyatv.const import KeyboardFocusState

        atv = self._require()
        try:
            focused = atv.keyboard.text_focus_state == KeyboardFocusState.Focused
        except Exception:
            focused = True
        if not focused:
            await asyncio.sleep(1.5)  # give a just-launched app time to show its search box
            focused = atv.keyboard.text_focus_state == KeyboardFocusState.Focused
        if not focused:
            raise RemoteError("No text box is open on the TV. Open the app's search screen, then try again.")
        await atv.keyboard.text_set(text)

    async def clear_text(self):
        await self._require().keyboard.text_clear()

    async def installed_apps(self) -> list:
        atv = self._require()
        if not self.apps_cache or time.time() - self.apps_time > 600:
            try:
                apps = await atv.apps.app_list()
                self.apps_cache = [(a.identifier, a.name) for a in apps]
                self.apps_time = time.time()
            except Exception as exc:
                log.warning("Couldn't list apps: %s", exc)
        return self.apps_cache

    async def launch(self, service_id: str | None, app_name: str | None) -> str:
        atv = self._require()
        apps = await self.installed_apps()
        if service_id:
            service = SERVICES_BY_ID.get(service_id)
            if service is None:
                raise RemoteError(f"Unknown service {service_id}")
            bundle = resolve_app(service, apps)
            label = service["label"]
            if bundle is None:
                raise RemoteError(f"{label} isn't installed on this Apple TV.")
        else:
            bundle = match_installed(app_name or "", apps)
            if bundle is None:
                raise RemoteError(f"Couldn't find an app called “{app_name}”.")
            label = dict(apps).get(bundle, app_name)
        await atv.apps.launch_app(bundle)
        return label


def _protocol(name: str):
    from pyatv.const import Protocol

    return getattr(Protocol, name)


def _playing_dict(p) -> dict:
    return {
        "title": p.title,
        "artist": p.artist,
        "series": p.series_name,
        "season": p.season_number,
        "episode": p.episode_number,
        "state": p.device_state.name.lower() if p.device_state else "idle",
        "position": p.position,
        "total": p.total_time,
        "hash": p.hash if p.title else None,
        "media": p.media_type.name.lower() if p.media_type else None,
    }


class _DeviceListener:
    def __init__(self, backend):
        self.backend = backend

    def connection_lost(self, exception):
        log.warning("Lost connection: %s", exception)
        self.backend.last_error = "Lost connection. Reconnecting…"
        self.backend.lost()

    def connection_closed(self):
        log.info("Connection closed")


class _PushListener:
    def __init__(self, backend):
        self.backend = backend

    def playstatus_update(self, updater, playstatus):
        self.backend.playing = playstatus

    def playstatus_error(self, updater, exception):
        pass


class DemoBackend(BaseBackend):
    """Pretends to be an Apple TV. Logs every command."""

    name = "Living Room (demo)"

    def __init__(self):
        self.log: list = []
        self.app = "Netflix"
        self.state = "playing"
        self.on = True
        self.keyboard = False
        self.vol = 40.0
        self.position = 1312
        self.started = time.time()

    async def start(self):
        pass

    async def status(self) -> dict:
        pos = self.position + (int(time.time() - self.started) if self.state == "playing" else 0)
        return {
            "paired": True, "connected": True, "name": self.name, "error": "", "demo": True,
            "power": "on" if self.on else "off",
            "app": self.app if self.on else None,
            "keyboard": self.keyboard,
            "volume": self.vol,
            "playing": {
                "title": "The Great Outdoors", "series": "Planet Earth III", "season": 1,
                "episode": 4, "state": self.state, "position": pos, "total": 3120,
                "hash": None, "artist": None, "media": "video",
            } if self.on and self.app == "Netflix" else None,
        }

    async def artwork(self):
        return None, None

    async def scan(self, host=None):
        return [{"identifier": "demo", "name": self.name, "address": host or "192.168.1.50",
                 "model": "Apple TV 4K", "is_apple_tv": True}]

    async def pair_start(self, identifier, host=None):
        return {"state": "pin", "protocol": "AirPlay", "step": 1, "name": self.name,
                "message": f"Enter the 4-digit code shown on {self.name}. (Demo: any code works.)"}

    async def pair_pin(self, pin):
        return {"state": "done", "name": self.name, "message": f"Paired with {self.name}."}

    async def forget(self):
        pass

    def _record(self, *entry):
        self.log.append(entry)
        log.info("demo: %s", entry)

    async def press(self, key, action="tap"):
        self._record("press", key, action)
        if key in ("play", "pause", "play_pause"):
            self.position += int(time.time() - self.started) if self.state == "playing" else 0
            self.started = time.time()
            playing = {"play": True, "pause": False}.get(key, self.state != "playing")
            self.state = "playing" if playing else "paused"
        if key == "home":
            self.app = None

    async def skip(self, seconds):
        self._record("skip", seconds)
        self.position = max(0, self.position + seconds)

    async def seek(self, position):
        self._record("seek", position)
        self.position = position

    async def volume(self, direction):
        self._record("volume", direction)
        self.vol = max(0.0, min(100.0, self.vol + (5 if direction == "up" else -5)))

    async def set_volume(self, level):
        self._record("volume_set", level)
        self.vol = float(level)

    async def power(self, on):
        self._record("power", on)
        self.on = on

    async def type_text(self, text):
        self._record("text", text)

    async def clear_text(self):
        self._record("text_clear")

    async def launch(self, service_id, app_name):
        if service_id:
            label = SERVICES_BY_ID[service_id]["label"]
        else:
            demo_apps = {"youtube": "YouTube", "crave": "Crave", "spotify": "Spotify"}
            label = demo_apps.get((app_name or "").lower())
            if label is None:
                raise RemoteError(f"Couldn't find an app called “{app_name}”.")
        self._record("launch", label)
        self.app = label
        return label
