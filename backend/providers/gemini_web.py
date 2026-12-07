"""Google Gemini Web Provider (no API key): Chrome Flatpak CDP one-time login + gemini-webapi streaming."""
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
from typing import Any, AsyncIterator, Dict, List, Optional

from ..deck_env import spawn_as_deck
from .base import BaseAIProvider, SYSTEM_BREVITY_PROMPT


CDP_PORT = 9222


class GeminiWebProvider(BaseAIProvider):
    name = "gemini_web"

    def __init__(self, settings_dir: str, runtime_dir: str, model: str = "gemini-2.5-flash"):
        self.auth_path = Path(settings_dir) / "auth_gemini.json"
        self.chrome_profile_dir = Path(runtime_dir) / "chrome-profile"
        self.model = model
        self._client = None
        self._chrome_proc: Optional[asyncio.subprocess.Process] = None

    def _load_cookies(self) -> Dict[str, str]:
        if not self.auth_path.exists():
            return {}
        try:
            return json.loads(self.auth_path.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def _save_cookies(self, psid: str, psidts: str) -> None:
        self.auth_path.parent.mkdir(parents=True, exist_ok=True)
        self.auth_path.write_text(
            json.dumps({"__Secure-1PSID": psid, "__Secure-1PSIDTS": psidts}, indent=2),
            encoding="utf-8",
        )
        try:
            os.chmod(self.auth_path, 0o600)
        except Exception:
            pass
        self._client = None

    async def start_chrome_login(self) -> Dict[str, Any]:
        """Launch isolated com.google.Chrome Flatpak in deck context with CDP enabled."""
        self.chrome_profile_dir.mkdir(parents=True, exist_ok=True)
        if self._chrome_proc and self._chrome_proc.returncode is None:
            return {
                "ok": True,
                "message": "Chrome läuft bereits. Melde dich bei gemini.google.com an und klicke dann auf 'Session übernehmen'.",
            }
        try:
            self._chrome_proc = await spawn_as_deck(
                [
                    "flatpak",
                    "run",
                    "com.google.Chrome",
                    f"--remote-debugging-port={CDP_PORT}",
                    f"--user-data-dir={self.chrome_profile_dir}",
                    "--no-first-run",
                    "--no-default-browser-check",
                    "https://gemini.google.com/app",
                ]
            )
            return {
                "ok": True,
                "message": "Chrome gestartet! Logge dich bei gemini.google.com ein und klicke danach auf '2. Session aus Chrome übernehmen'.",
            }
        except Exception as exc:
            return {"ok": False, "message": f"Chrome-Start fehlgeschlagen: {exc}"}

    async def import_chrome_cookies(self) -> Dict[str, Any]:
        """Read __Secure-1PSID / __Secure-1PSIDTS via Chrome CDP and shut Chrome down to keep 0 MB RAM."""
        try:
            import httpx
            import websockets
        except ImportError as exc:
            return {
                "authenticated": False,
                "provider": self.name,
                "message": f"Abhängigkeit fehlt: {exc}",
            }

        try:
            async with httpx.AsyncClient(timeout=4.0) as http:
                ver = (await http.get(f"http://127.0.0.1:{CDP_PORT}/json/version")).json()
                ws_url = ver.get("webSocketDebuggerUrl")
            if not ws_url:
                return {
                    "authenticated": False,
                    "provider": self.name,
                    "message": "Chrome CDP nicht erreichbar. Bitte zuerst Schritt 1 starten.",
                }

            async with websockets.connect(ws_url, max_size=8_000_000) as ws:
                await ws.send(json.dumps({"id": 1, "method": "Storage.getCookies"}))
                raw = await asyncio.wait_for(ws.recv(), timeout=5.0)
                data = json.loads(raw)

            cookies = data.get("result", {}).get("cookies", [])
            psid = ""
            psidts = ""
            for c in cookies:
                if "google.com" in c.get("domain", ""):
                    if c.get("name") == "__Secure-1PSID":
                        psid = c.get("value", "")
                    elif c.get("name") == "__Secure-1PSIDTS":
                        psidts = c.get("value", "")

            if not psid:
                return {
                    "authenticated": False,
                    "provider": self.name,
                    "message": "Kein Gemini-Login gefunden. Bitte erst in Chrome bei gemini.google.com einloggen.",
                }

            self._save_cookies(psid, psidts)

            # Shut down Chrome so 0 MB browser RAM remains while gaming
            if self._chrome_proc and self._chrome_proc.returncode is None:
                self._chrome_proc.terminate()
                self._chrome_proc = None

            return {
                "authenticated": True,
                "provider": self.name,
                "message": "Gemini-Session gespeichert & Chrome beendet (0 MB Idle-RAM).",
            }
        except Exception as exc:
            return {
                "authenticated": False,
                "provider": self.name,
                "message": f"CDP-Import fehlgeschlagen: {exc}",
            }

    async def save_manual_cookies(self, psid: str, psidts: str) -> Dict[str, Any]:
        if not psid.strip():
            return {
                "authenticated": False,
                "provider": self.name,
                "message": "__Secure-1PSID darf nicht leer sein.",
            }
        self._save_cookies(psid.strip(), psidts.strip())
        return {
            "authenticated": True,
            "provider": self.name,
            "message": "Cookies manuell gespeichert.",
        }

    async def get_auth_status(self) -> Dict[str, Any]:
        cookies = self._load_cookies()
        has_psid = bool(cookies.get("__Secure-1PSID"))
        return {
            "authenticated": has_psid,
            "provider": self.name,
            "message": "Session aktiv" if has_psid else "Bitte über Chrome anmelden",
            "chrome_login_running": bool(
                self._chrome_proc and self._chrome_proc.returncode is None
            ),
        }

    async def _ensure_client(self):
        if self._client is not None:
            return self._client
        cookies = self._load_cookies()
        psid = cookies.get("__Secure-1PSID", "")
        psidts = cookies.get("__Secure-1PSIDTS", "")
        if not psid:
            raise RuntimeError("Nicht bei Gemini angemeldet. Bitte im QAM-Menü anmelden.")

        from gemini_webapi import GeminiClient

        client = GeminiClient(psid, psidts or None)
        await client.init(timeout=30, auto_close=False, auto_refresh=True)
        self._client = client
        return client

    async def send_turn_stream(
        self,
        game_name: str,
        prompt: str,
        provider_meta: Dict[str, Any],
        is_first_turn: bool,
        image_path: Optional[Path] = None,
        audio_path: Optional[Path] = None,
    ) -> AsyncIterator[tuple[str, Optional[Dict[str, Any]]]]:
        client = await self._ensure_client()

        files: List[Path] = []
        if image_path and image_path.exists():
            files.append(image_path)
        if audio_path and audio_path.exists():
            files.append(audio_path)

        effective_prompt = prompt.strip()
        if not effective_prompt and audio_path:
            effective_prompt = "Beantworte meine gesprochene Frage aus der Audio-Datei kurz auf Deutsch."
        if is_first_turn:
            effective_prompt = (
                f"{SYSTEM_BREVITY_PROMPT}\n"
                f"Aktuelles Spiel: {game_name}.\n\n"
                f"Frage: {effective_prompt}"
            )

        chat = client.start_chat(
            metadata=provider_meta.get("gemini_metadata") or None,
            model=self.model,
        )

        # Prefer streaming API if available in installed gemini-webapi version, else fallback
        if hasattr(chat, "send_message_stream"):
            last_text = ""
            async for chunk in chat.send_message_stream(
                effective_prompt, files=files or None
            ):
                full_text = getattr(chunk, "text", "") or ""
                if len(full_text) > len(last_text):
                    delta = full_text[len(last_text) :]
                    last_text = full_text
                    yield delta, None
            new_meta = {"gemini_metadata": getattr(chat, "metadata", None)}
            yield "", new_meta
        else:
            response = await chat.send_message(effective_prompt, files=files or None)
            text = getattr(response, "text", "") or ""
            new_meta = {"gemini_metadata": getattr(chat, "metadata", None)}
            yield text, new_meta
