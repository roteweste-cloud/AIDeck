"""100% pure-Python Google Gemini Web Provider (zero C-extensions, works on any SteamOS Python version)."""
from __future__ import annotations

import asyncio
import json
import os
import re
from pathlib import Path
from typing import Any, AsyncIterator, Dict, List, Optional, Tuple

from ..deck_env import ensure_deck_dir, spawn_as_deck
from .base import BaseAIProvider, SYSTEM_BREVITY_PROMPT


CDP_PORT = 9222
GEMINI_APP_URL = "https://gemini.google.com/app"
GEMINI_STREAM_URL = (
    "https://gemini.google.com/_/BardChatUi/data/"
    "assistant.lamda.BardFrontendService/StreamGenerate"
)
GEMINI_UPLOAD_URL = "https://content-push.clients6.google.com/upload"

BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Origin": "https://gemini.google.com",
    "Referer": "https://gemini.google.com/",
    "X-Same-Domain": "1",
}


def _find_ca_bundle() -> Any:
    for candidate in (
        "/etc/ssl/certs/ca-certificates.crt",
        "/etc/ssl/cert.pem",
        "/etc/pki/tls/certs/ca-bundle.crt",
    ):
        if Path(candidate).exists():
            return candidate
    return True


class GeminiWebProvider(BaseAIProvider):
    name = "gemini_web"

    def __init__(self, settings_dir: str, runtime_dir: str, model: str = "gemini-2.5-flash"):
        self.auth_path = Path(settings_dir) / "auth_gemini.json"
        self.chrome_profile_dir = Path(runtime_dir) / "chrome-profile"
        self.model = model
        self._snlm0e: Optional[str] = None
        self._chrome_proc: Optional[asyncio.subprocess.Process] = None

    def _load_cookies(self) -> Dict[str, str]:
        if not self.auth_path.exists():
            return {}
        try:
            data = json.loads(self.auth_path.read_text(encoding="utf-8"))
            return {k: v for k, v in data.items() if v}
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
        self._snlm0e = None

    async def start_chrome_login(self) -> Dict[str, Any]:
        ensure_deck_dir(self.chrome_profile_dir)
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
                    GEMINI_APP_URL,
                ]
            )
            return {
                "ok": True,
                "message": "Chrome gestartet (Desktop-Modus)! Bei gemini.google.com anmelden und danach 'Session übernehmen' drücken.",
            }
        except Exception as exc:
            return {"ok": False, "message": f"Chrome-Start fehlgeschlagen: {exc}"}

    async def import_chrome_cookies(self) -> Dict[str, Any]:
        import httpx
        import websockets

        try:
            async with httpx.AsyncClient(timeout=4.0, verify=_find_ca_bundle()) as http:
                ver = (await http.get(f"http://127.0.0.1:{CDP_PORT}/json/version")).json()
                ws_url = ver.get("webSocketDebuggerUrl")
            if not ws_url:
                return {
                    "authenticated": False,
                    "provider": self.name,
                    "message": "Chrome CDP nicht erreichbar.",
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
                    "message": "Kein Gemini-Login gefunden.",
                }

            self._save_cookies(psid, psidts)
            if self._chrome_proc and self._chrome_proc.returncode is None:
                self._chrome_proc.terminate()
                self._chrome_proc = None

            return {
                "authenticated": True,
                "provider": self.name,
                "message": "Gemini-Session gespeichert & Chrome beendet.",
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
            "message": "Gemini-Cookies gespeichert.",
        }

    async def get_auth_status(self) -> Dict[str, Any]:
        cookies = self._load_cookies()
        has_psid = bool(cookies.get("__Secure-1PSID"))
        return {
            "authenticated": has_psid,
            "provider": self.name,
            "message": "Session aktiv" if has_psid else "Bitte im QAM anmelden",
            "chrome_login_running": bool(
                self._chrome_proc and self._chrome_proc.returncode is None
            ),
        }

    async def _fetch_snlm0e(self, client: Any) -> str:
        resp = await client.get(GEMINI_APP_URL)
        resp.raise_for_status()
        match = re.search(r'"SNlM0e":"([^"]+)"', resp.text)
        if not match:
            raise RuntimeError(
                "Gemini-Session ungültig oder abgelaufen (kein SNlM0e-Token). "
                "Bitte Cookies im QAM-Menü neu verbinden."
            )
        return match.group(1)

    async def _upload_file(self, client: Any, path: Path) -> Tuple[str, str]:
        resp = await client.post(
            GEMINI_UPLOAD_URL,
            headers={"Push-ID": "feeds/mcudyrk2a4khkz"},
            files={"file": (path.name, path.read_bytes())},
        )
        resp.raise_for_status()
        file_id = resp.text.strip()
        if not file_id:
            raise RuntimeError(f"Datei-Upload fehlgeschlagen ({path.name}).")
        return file_id, path.name

    @staticmethod
    def _extract_from_wrb_frame(line: str) -> Tuple[Optional[str], Optional[List[str]]]:
        """Parse one streamed JSON array line from Gemini StreamGenerate."""
        stripped = line.strip()
        if not stripped or not stripped.startswith("["):
            return None, None
        try:
            outer = json.loads(stripped)
        except Exception:
            return None, None

        for part in outer:
            if not isinstance(part, list) or len(part) < 3 or part[0] != "wrb.fr":
                continue
            payload_str = part[2]
            if not isinstance(payload_str, str):
                continue
            try:
                body = json.loads(payload_str)
            except Exception:
                continue
            if not isinstance(body, list) or len(body) < 5 or not body[4]:
                continue
            cand = body[4][0]
            text = None
            if isinstance(cand, list) and len(cand) > 1 and isinstance(cand[1], list) and cand[1]:
                text = cand[1][0]
            meta = None
            try:
                cid = body[1][0] if body[1] and len(body[1]) > 0 else ""
                rid = body[1][1] if body[1] and len(body[1]) > 1 else ""
                rcid = cand[0] if isinstance(cand, list) and len(cand) > 0 else ""
                if cid and rid:
                    meta = [cid, rid, rcid]
            except Exception:
                pass
            if isinstance(text, str):
                return text, meta
        return None, None

    async def send_turn_stream(
        self,
        game_name: str,
        prompt: str,
        provider_meta: Dict[str, Any],
        is_first_turn: bool,
        image_path: Optional[Path] = None,
        audio_path: Optional[Path] = None,
    ) -> AsyncIterator[tuple[str, Optional[Dict[str, Any]]]]:
        import httpx

        cookies = self._load_cookies()
        if not cookies.get("__Secure-1PSID"):
            raise RuntimeError("Nicht bei Gemini angemeldet. Bitte im QAM-Menü anmelden.")

        effective_prompt = prompt.strip()
        if not effective_prompt and audio_path:
            effective_prompt = (
                "Beantworte meine gesprochene Frage aus der angehängten Audio-Datei "
                "extrem kurz auf Deutsch."
            )
        if is_first_turn:
            effective_prompt = (
                f"{SYSTEM_BREVITY_PROMPT}\n"
                f"Aktuelles Spiel: {game_name}.\n\n"
                f"Frage: {effective_prompt}"
            )

        async with httpx.AsyncClient(
            cookies=cookies,
            headers=BROWSER_HEADERS,
            follow_redirects=True,
            timeout=45.0,
            verify=_find_ca_bundle(),
        ) as client:
            if not self._snlm0e:
                self._snlm0e = await self._fetch_snlm0e(client)

            uploaded: List[Tuple[str, str]] = []
            for fp in (image_path, audio_path):
                if fp and fp.exists():
                    uploaded.append(await self._upload_file(client, fp))

            chat_meta = provider_meta.get("gemini_metadata") or ["", "", ""]
            if not isinstance(chat_meta, list) or len(chat_meta) < 3:
                chat_meta = ["", "", ""]

            if uploaded:
                file_entries = [[[fid], fname] for fid, fname in uploaded]
                inner_req = [[effective_prompt, 0, None, file_entries], None, chat_meta]
            else:
                inner_req = [[effective_prompt], None, chat_meta]

            form_data = {
                "at": self._snlm0e,
                "f.req": json.dumps([None, json.dumps(inner_req)]),
            }

            last_text = ""
            latest_meta: Optional[List[str]] = None

            async with client.stream(
                "POST",
                GEMINI_STREAM_URL,
                data=form_data,
                headers={"Content-Type": "application/x-www-form-urlencoded;charset=utf-8"},
            ) as resp:
                if resp.status_code in (401, 403):
                    self._snlm0e = None
                    raise RuntimeError(
                        "Gemini-Zugriff abgelehnt (401/403). Bitte Cookies neu verbinden."
                    )
                resp.raise_for_status()

                async for line in resp.aiter_lines():
                    text, meta = self._extract_from_wrb_frame(line)
                    if meta:
                        latest_meta = meta
                    if text and len(text) > len(last_text):
                        delta = text[len(last_text) :]
                        last_text = text
                        yield delta, None

            if not last_text:
                self._snlm0e = None
                raise RuntimeError(
                    "Leere Antwort von Gemini (evtl. Session abgelaufen – bitte neu anmelden)."
                )

            new_meta = {"gemini_metadata": latest_meta or chat_meta}
            yield "", new_meta
