"""Passive, zero-polling evdev global dual-trigger listener (keyboards + controllers) & trigger recorder."""
from __future__ import annotations

import asyncio
import time
from typing import Any, Awaitable, Callable, Dict, List, Optional, Set


class InputTriggerListener:
    """
    Listens passively (never calls grab()) on /dev/input/event* using asyncio.
    Supports freely configurable keyboard hotkeys and gamepad combos.
    """

    def __init__(
        self,
        get_settings: Callable[[], Dict[str, Any]],
        on_overlay_trigger: Callable[[], Awaitable[None]],
        on_ptt_down: Callable[[], Awaitable[None]],
        on_ptt_up: Callable[[], Awaitable[None]],
    ) -> None:
        self._get_settings = get_settings
        self._on_overlay_trigger = on_overlay_trigger
        self._on_ptt_down = on_ptt_down
        self._on_ptt_up = on_ptt_up
        self._tasks: List[asyncio.Task] = []
        self._running = False
        self._pressed_keys: Set[str] = set()
        self._last_overlay_fire = 0.0
        self._ptt_active = False
        self._record_future: Optional[asyncio.Future] = None
        self._record_keys: Set[str] = set()

    async def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._tasks.append(asyncio.create_task(self._watch_devices_loop()))

    async def stop(self) -> None:
        self._running = False
        for t in self._tasks:
            t.cancel()
        self._tasks.clear()

    async def record_trigger(self, timeout: float = 5.0) -> Optional[Dict[str, Any]]:
        """Capture the next pressed key or key/button combo within `timeout` seconds."""
        loop = asyncio.get_running_loop()
        self._record_keys.clear()
        self._record_future = loop.create_future()
        try:
            keys: List[str] = await asyncio.wait_for(self._record_future, timeout=timeout)
            label = " + ".join(k.replace("KEY_", "").replace("BTN_", "") for k in keys)
            binding_type = "gamepad" if any(k.startswith("BTN_") for k in keys) else "keyboard"
            return {"type": binding_type, "keys": keys, "label": label}
        except asyncio.TimeoutError:
            return None
        finally:
            self._record_future = None
            self._record_keys.clear()

    async def _watch_devices_loop(self) -> None:
        try:
            import evdev
        except ImportError:
            return

        active_paths: Set[str] = set()
        while self._running:
            try:
                for path in evdev.list_devices():
                    if path in active_paths:
                        continue
                    try:
                        dev = evdev.InputDevice(path)
                        caps = dev.capabilities()
                        if evdev.ecodes.EV_KEY in caps:
                            active_paths.add(path)
                            task = asyncio.create_task(
                                self._read_device(dev, active_paths)
                            )
                            self._tasks.append(task)
                    except Exception:
                        continue
            except Exception:
                pass
            await asyncio.sleep(3.0)

    async def _read_device(self, dev: Any, active_paths: Set[str]) -> None:
        import evdev

        try:
            async for event in dev.async_read_loop():
                if not self._running:
                    break
                if event.type != evdev.ecodes.EV_KEY:
                    continue
                key_name = evdev.ecodes.KEY.get(event.code) or evdev.ecodes.BTN.get(event.code)
                if isinstance(key_name, list):
                    key_name = key_name[0]
                if not key_name:
                    continue

                if event.value == 1:  # key down
                    self._pressed_keys.add(key_name)
                    if self._record_future and not self._record_future.done():
                        self._record_keys.add(key_name)
                        continue
                    await self._check_triggers_down()
                elif event.value == 0:  # key up
                    if (
                        self._record_future
                        and not self._record_future.done()
                        and self._record_keys
                    ):
                        self._record_future.set_result(sorted(self._record_keys))
                    self._pressed_keys.discard(key_name)
                    await self._check_triggers_up()
        except Exception:
            pass
        finally:
            active_paths.discard(dev.path)

    async def _check_triggers_down(self) -> None:
        settings = self._get_settings()
        ov_keys = set(settings.get("overlay_trigger", {}).get("keys", []))
        if ov_keys and ov_keys.issubset(self._pressed_keys):
            now = time.monotonic()
            if now - self._last_overlay_fire > 0.6:
                self._last_overlay_fire = now
                asyncio.create_task(self._on_overlay_trigger())

        ptt_keys = set(settings.get("ptt_trigger", {}).get("keys", []))
        if ptt_keys and ptt_keys.issubset(self._pressed_keys) and not self._ptt_active:
            self._ptt_active = True
            asyncio.create_task(self._on_ptt_down())

    async def _check_triggers_up(self) -> None:
        if not self._ptt_active:
            return
        settings = self._get_settings()
        ptt_keys = set(settings.get("ptt_trigger", {}).get("keys", []))
        if not ptt_keys.issubset(self._pressed_keys):
            self._ptt_active = False
            asyncio.create_task(self._on_ptt_up())
