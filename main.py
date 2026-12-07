"""AIDeck Decky Loader 3.x Backend Entrypoint."""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from typing import Any, Dict, Optional

_PLUGIN_DIR = Path(__file__).resolve().parent
for _p in (str(_PLUGIN_DIR), str(_PLUGIN_DIR / "py_modules")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

# Pure-Python fallback for orjson if ABI wheel does not match SteamOS Python version
try:
    import orjson  # noqa: F401
except Exception:
    import json as _json
    import types as _types

    _orjson_shim = _types.ModuleType("orjson")
    _orjson_shim.loads = _json.loads  # type: ignore[attr-defined]
    _orjson_shim.dumps = lambda obj, **kw: _json.dumps(obj, ensure_ascii=False).encode("utf-8")  # type: ignore[attr-defined]
    _orjson_shim.OPT_INDENT_2 = 1  # type: ignore[attr-defined]
    _orjson_shim.JSONDecodeError = _json.JSONDecodeError  # type: ignore[attr-defined]
    sys.modules["orjson"] = _orjson_shim

import decky

from backend.audio import AudioRecorder
from backend.auth_server import CompanionLoginServer
from backend.capture import SHOT_PATH, capture_screen
from backend.config import SettingsManager
from backend.database import ThreadDatabase
from backend.input_listener import InputTriggerListener
from backend.providers.gemini_web import GeminiWebProvider
from backend.updater import PluginUpdater


class Plugin:
    _initialized: bool = False

    def _ensure_initialized(self) -> None:
        if self._initialized:
            return
        self.settings_mgr = SettingsManager(decky.DECKY_PLUGIN_SETTINGS_DIR)
        self.db = ThreadDatabase(decky.DECKY_PLUGIN_RUNTIME_DIR)
        self.audio = AudioRecorder()
        self.updater = PluginUpdater(decky.DECKY_PLUGIN_DIR)

        cfg = self.settings_mgr.get()
        self.provider = GeminiWebProvider(
            settings_dir=decky.DECKY_PLUGIN_SETTINGS_DIR,
            runtime_dir=decky.DECKY_PLUGIN_RUNTIME_DIR,
            model=cfg.get("gemini_model", "gemini-2.5-flash"),
        )
        self.login_server = CompanionLoginServer(self._save_cookies_and_notify)

        self._active_game_id = "steam_home"
        self._active_game_name = "SteamOS / Allgemein"

        self.input_listener = InputTriggerListener(
            get_settings=self.settings_mgr.get,
            on_overlay_trigger=self._handle_global_overlay_trigger,
            on_ptt_down=self._handle_global_ptt_down,
            on_ptt_up=self._handle_global_ptt_up,
        )
        self._initialized = True

    async def _main(self) -> None:
        try:
            self._ensure_initialized()
            await self.input_listener.start()
            decky.logger.info("AIDeck v3.0.1 backend initialized.")
        except Exception as exc:
            decky.logger.error(f"AIDeck _main init error: {exc}")

    async def _unload(self) -> None:
        if hasattr(self, "input_listener"):
            await self.input_listener.stop()
        if hasattr(self, "login_server"):
            await self.login_server.stop()
        decky.logger.info("AIDeck backend unloaded.")

    async def _save_cookies_and_notify(self, psid: str, psidts: str) -> Dict[str, Any]:
        res = await self.provider.save_manual_cookies(psid, psidts)
        if res.get("authenticated"):
            await decky.emit("aideck_toast", "AIDeck", "Gemini-Login erfolgreich verbunden!")
        return res

    # --- Global trigger callbacks ---

    async def _handle_global_overlay_trigger(self) -> None:
        _, b64, err = await capture_screen()
        thread = self.db.get_thread(self._active_game_id, self._active_game_name)
        await decky.emit(
            "aideck_open_overlay",
            {
                "game_id": self._active_game_id,
                "game_name": self._active_game_name,
                "screenshot_b64": b64,
                "screenshot_error": err,
                "thread": thread,
            },
        )

    async def _handle_global_ptt_down(self) -> None:
        await self.audio.start()

    async def _handle_global_ptt_up(self) -> None:
        audio_path, err = await self.audio.stop()
        if audio_path and not err:
            cfg = self.settings_mgr.get()
            await self.send_prompt(
                self._active_game_id,
                self._active_game_name,
                "",
                bool(cfg.get("default_include_screenshot", True)),
                str(audio_path),
            )

    # --- RPC methods exposed to @decky/api ---

    async def get_settings(self) -> Dict[str, Any]:
        self._ensure_initialized()
        return self.settings_mgr.get()

    async def save_settings(self, patch: Dict[str, Any]) -> Dict[str, Any]:
        self._ensure_initialized()
        updated = self.settings_mgr.update(patch)
        if "gemini_model" in patch:
            self.provider.model = updated["gemini_model"]
        return updated

    async def set_active_game(self, game_id: str, game_name: str) -> Dict[str, Any]:
        self._ensure_initialized()
        self._active_game_id = game_id
        self._active_game_name = game_name
        return self.db.get_thread(game_id, game_name)

    async def get_thread(self, game_id: str, game_name: str) -> Dict[str, Any]:
        self._ensure_initialized()
        return self.db.get_thread(game_id, game_name)

    async def reset_thread(self, game_id: str, game_name: str) -> Dict[str, Any]:
        self._ensure_initialized()
        return self.db.reset_thread(game_id, game_name)

    async def capture_screenshot(self) -> Dict[str, Any]:
        self._ensure_initialized()
        _, b64, err = await capture_screen()
        return {"ok": b64 is not None, "image_b64": b64, "error": err}

    async def start_ptt_recording(self) -> Dict[str, Any]:
        self._ensure_initialized()
        ok, err = await self.audio.start()
        return {"ok": ok, "error": err}

    async def stop_ptt_recording(self) -> Dict[str, Any]:
        self._ensure_initialized()
        path, err = await self.audio.stop()
        return {"ok": path is not None, "audio_path": str(path) if path else None, "error": err}

    async def start_trigger_record(self, target: str) -> Dict[str, Any]:
        self._ensure_initialized()
        if target not in ("overlay_trigger", "ptt_trigger"):
            return {"ok": False, "error": "Ungültiges Ziel."}
        binding = await self.input_listener.record_trigger(timeout=5.0)
        if not binding:
            return {"ok": False, "error": "Keine Taste innerhalb von 5 Sekunden erkannt."}
        self.settings_mgr.update({target: binding})
        return {"ok": True, "binding": binding}

    async def send_prompt(
        self,
        game_id: str,
        game_name: str,
        prompt_text: str,
        include_screenshot: bool,
        audio_path: Optional[str] = None,
    ) -> Dict[str, Any]:
        self._ensure_initialized()
        asyncio.create_task(
            self._stream_prompt_task(
                game_id,
                game_name,
                prompt_text,
                include_screenshot,
                Path(audio_path) if audio_path else None,
            )
        )
        return {"ok": True}

    async def _stream_prompt_task(
        self,
        game_id: str,
        game_name: str,
        prompt_text: str,
        include_screenshot: bool,
        audio_path: Optional[Path],
    ) -> None:
        thread = self.db.get_thread(game_id, game_name)
        is_first_turn = thread["turn_count"] == 0
        provider_meta = self.db.get_provider_meta(game_id)

        image_path: Optional[Path] = None
        if include_screenshot:
            if SHOT_PATH.exists():
                image_path = SHOT_PATH
            else:
                path, _, _ = await capture_screen()
                image_path = path

        user_label = prompt_text.strip() or ("🎤 (Sprachnachricht)" if audio_path else "")
        self.db.add_message(
            game_id,
            game_name,
            "user",
            user_label,
            had_screenshot=image_path is not None,
            had_audio=audio_path is not None,
        )

        collected: list[str] = []
        try:
            async for delta, new_meta in self.provider.send_turn_stream(
                game_name=game_name,
                prompt=prompt_text,
                provider_meta=provider_meta,
                is_first_turn=is_first_turn,
                image_path=image_path,
                audio_path=audio_path,
            ):
                if delta:
                    collected.append(delta)
                    await decky.emit(
                        "aideck_stream_chunk",
                        {"game_id": game_id, "delta": delta, "done": False},
                    )
                if new_meta is not None:
                    self.db.save_provider_meta(game_id, new_meta)

            full_answer = "".join(collected).strip()
            new_turn_count = self.db.add_message(
                game_id,
                game_name,
                "assistant",
                full_answer,
                increment_turn=True,
            )
            await decky.emit(
                "aideck_stream_chunk",
                {
                    "game_id": game_id,
                    "delta": "",
                    "done": True,
                    "turn_count": new_turn_count,
                },
            )
        except Exception as exc:
            decky.logger.error(f"AIDeck stream error: {exc}")
            await decky.emit(
                "aideck_stream_chunk",
                {
                    "game_id": game_id,
                    "delta": "",
                    "done": True,
                    "error": f"Gemini-Fehler: {exc}",
                },
            )
        finally:
            if audio_path and audio_path.exists():
                audio_path.unlink(missing_ok=True)

    # --- Auth & Updates ---

    async def get_auth_status(self) -> Dict[str, Any]:
        self._ensure_initialized()
        return await self.provider.get_auth_status()

    async def start_companion_login(self) -> Dict[str, Any]:
        self._ensure_initialized()
        return await self.login_server.start()

    async def stop_companion_login(self) -> Dict[str, Any]:
        self._ensure_initialized()
        await self.login_server.stop()
        return {"ok": True}

    async def start_chrome_login(self) -> Dict[str, Any]:
        self._ensure_initialized()
        return await self.provider.start_chrome_login()

    async def import_chrome_cookies(self) -> Dict[str, Any]:
        self._ensure_initialized()
        return await self.provider.import_chrome_cookies()

    async def save_manual_cookies(self, psid: str, psidts: str) -> Dict[str, Any]:
        self._ensure_initialized()
        return await self.provider.save_manual_cookies(psid, psidts)

    async def check_for_update(self) -> Dict[str, Any]:
        self._ensure_initialized()
        return await self.updater.check_for_update()

    async def install_update(self) -> Dict[str, Any]:
        self._ensure_initialized()
        return await self.updater.install_latest()
