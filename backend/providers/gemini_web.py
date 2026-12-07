"""Zero-dependency Google Gemini Web Provider using SteamOS native curl + Python stdlib."""
from __future__ import annotations

import asyncio
import json
import os
import random
import re
import urllib.parse
import uuid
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
GEMINI_UPLOAD_URL = "https://content-push.googleapis.com/upload"
SHM_DIR = Path("/dev/shm/aideck")

USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


class GeminiWebProvider(BaseAIProvider):
    name = "gemini_web"

    def __init__(self, settings_dir: str, runtime_dir: str, model: str = "gemini-2.5-flash"):
        self.auth_path = Path(settings_dir) / "auth_gemini.json"
        self.chrome_profile_dir = Path(runtime_dir) / "chrome-profile"
        self.model = model
        self._snlm0e: Optional[str] = None
        self._bl: Optional[str] = None
        self._fsid: Optional[str] = None
        self._push_id: str = "feeds/mcudyrk2a4khkz"
        self._chrome_proc: Optional[asyncio.subprocess.Process] = None

    def _load_cookies(self) -> Dict[str, str]:
        if not self.auth_path.exists():
            return {}
        try:
            data = json.loads(self.auth_path.read_text(encoding="utf-8"))
            return {k: v for k, v in data.items() if v}
        except Exception:
            return {}

    def _cookie_header(self, cookies: Dict[str, str]) -> str:
        return "; ".join(f"{k}={v}" for k, v in cookies.items() if v)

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
        import websockets

        try:
            proc = await asyncio.create_subprocess_exec(
                "curl",
                "-fsSL",
                "--max-time",
                "4",
                f"http://127.0.0.1:{CDP_PORT}/json/version",
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, _ = await proc.communicate()
            ver = json.loads(stdout.decode("utf-8")) if proc.returncode == 0 else {}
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

    async def _fetch_session_tokens(self, cookie_hdr: str) -> None:
        proc = await asyncio.create_subprocess_exec(
            "curl",
            "-fsSL",
            "--max-time",
            "20",
            "-H",
            f"User-Agent: {USER_AGENT}",
            "-H",
            f"Cookie: {cookie_hdr}",
            GEMINI_APP_URL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await proc.communicate()
        if proc.returncode != 0:
            raise RuntimeError(
                f"Gemini-Abruf fehlgeschlagen: {stderr.decode(errors='ignore').strip()[:120]}"
            )
        html_text = stdout.decode("utf-8", errors="ignore")
        m_at = re.search(r'"SNlM0e":\s*"([^"]+)"', html_text)
        if not m_at:
            raise RuntimeError(
                "Gemini-Session ungültig oder abgelaufen (kein SNlM0e-Token). "
                "Bitte Cookies im QAM-Menü neu verbinden."
            )
        self._snlm0e = m_at.group(1)
        m_bl = re.search(r'"cfb2h":\s*"([^"]+)"', html_text)
        m_sid = re.search(r'"FdrFJe":\s*"([^"]+)"', html_text)
        m_push = re.search(r'"qKIAYe":\s*"([^"]+)"', html_text)
        if m_bl:
            self._bl = m_bl.group(1)
        if m_sid:
            self._fsid = m_sid.group(1)
        if m_push:
            self._push_id = m_push.group(1)

    async def _upload_file(self, cookie_hdr: str, path: Path) -> Tuple[str, str]:
        proc = await asyncio.create_subprocess_exec(
            "curl",
            "-fsSL",
            "--max-time",
            "30",
            "-X",
            "POST",
            "-H",
            f"Push-ID: {self._push_id}",
            "-H",
            "X-Tenant-Id: bard-storage",
            "-H",
            "Origin: https://gemini.google.com",
            "-H",
            "Referer: https://gemini.google.com/",
            "-H",
            f"User-Agent: {USER_AGENT}",
            "-H",
            f"Cookie: {cookie_hdr}",
            "-F",
            f"file=@{path}",
            GEMINI_UPLOAD_URL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await proc.communicate()
        if proc.returncode != 0:
            raise RuntimeError(
                f"Upload fehlgeschlagen ({path.name}): {stderr.decode(errors='ignore').strip()[:100]}"
            )
        file_id = stdout.decode("utf-8", errors="ignore").strip()
        if not file_id:
            raise RuntimeError(f"Leere Upload-Antwort ({path.name}).")
        return file_id, path.name

    @staticmethod
    def _extract_from_wrb_frame(line: str) -> Tuple[Optional[str], Optional[List[str]]]:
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
        cookies = self._load_cookies()
        if not cookies.get("__Secure-1PSID"):
            raise RuntimeError("Nicht bei Gemini angemeldet. Bitte im QAM-Menü anmelden.")

        cookie_hdr = self._cookie_header(cookies)
        if not self._snlm0e:
            await self._fetch_session_tokens(cookie_hdr)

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

        uploaded: List[Tuple[str, str]] = []
        for fp in (image_path, audio_path):
            if fp and fp.exists():
                uploaded.append(await self._upload_file(cookie_hdr, fp))

        default_meta: List[Any] = ["", "", "", None, None, None, None, None, None, ""]
        saved_meta = provider_meta.get("gemini_metadata")
        if isinstance(saved_meta, list) and len(saved_meta) >= 3:
            chat_meta = default_meta.copy()
            chat_meta[0] = saved_meta[0] or ""
            chat_meta[1] = saved_meta[1] or ""
            chat_meta[2] = saved_meta[2] or ""
        else:
            chat_meta = default_meta

        req_file_data = [[[fid], fname] for fid, fname in uploaded] if uploaded else None
        message_content = [effective_prompt, 0, None, req_file_data, None, None, 0]
        uuid_val = str(uuid.uuid4()).upper()

        inner_req_list: List[Any] = [None] * 81
        inner_req_list[0] = message_content
        inner_req_list[1] = ["de"]
        inner_req_list[2] = chat_meta
        inner_req_list[6] = [1]
        inner_req_list[7] = 1
        inner_req_list[10] = 1
        inner_req_list[11] = 0
        inner_req_list[17] = [[0]]
        inner_req_list[18] = 0
        inner_req_list[27] = 1
        inner_req_list[30] = [4]
        inner_req_list[41] = [1]
        inner_req_list[53] = 0
        inner_req_list[59] = uuid_val
        inner_req_list[61] = []
        inner_req_list[68] = 1
        inner_req_list[79] = 1
        inner_req_list[80] = 1

        body_str = urllib.parse.urlencode(
            {
                "at": self._snlm0e or "",
                "f.req": json.dumps([None, json.dumps(inner_req_list)]),
            }
        )

        params: Dict[str, Any] = {
            "hl": "de",
            "_reqid": random.randint(100000, 999999),
            "rt": "c",
        }
        if self._bl:
            params["bl"] = self._bl
        if self._fsid:
            params["f.sid"] = self._fsid
        stream_url = f"{GEMINI_STREAM_URL}?{urllib.parse.urlencode(params)}"

        ensure_deck_dir(SHM_DIR)
        req_file = SHM_DIR / "req.body"
        req_file.write_text(body_str, encoding="utf-8")

        last_text = ""
        latest_meta: Optional[List[str]] = None
        debug_sample: List[str] = []

        try:
            proc = await asyncio.create_subprocess_exec(
                "curl",
                "-N",
                "-sS",
                "--max-time",
                "60",
                "-X",
                "POST",
                "-H",
                "Content-Type: application/x-www-form-urlencoded;charset=utf-8",
                "-H",
                "Origin: https://gemini.google.com",
                "-H",
                "Referer: https://gemini.google.com/",
                "-H",
                "X-Same-Domain: 1",
                "-H",
                f'x-goog-ext-525005358-jspb: ["{uuid_val}",1]',
                "-H",
                f"User-Agent: {USER_AGENT}",
                "-H",
                f"Cookie: {cookie_hdr}",
                "--data-binary",
                f"@{req_file}",
                stream_url,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )

            assert proc.stdout is not None
            while True:
                raw_line = await proc.stdout.readline()
                if not raw_line:
                    break
                line = raw_line.decode("utf-8", errors="ignore")
                if len(debug_sample) < 3 and line.strip():
                    debug_sample.append(line.strip()[:120])
                text, meta = self._extract_from_wrb_frame(line)
                if meta:
                    latest_meta = meta
                if text and len(text) > len(last_text):
                    delta = text[len(last_text) :]
                    last_text = text
                    yield delta, None

            stderr_bytes = await proc.stderr.read() if proc.stderr else b""
            await proc.wait()
            if proc.returncode != 0 and not last_text:
                self._snlm0e = None
                raise RuntimeError(
                    f"Gemini-Stream Fehler: {stderr_bytes.decode(errors='ignore').strip()[:120]}"
                )
        finally:
            req_file.unlink(missing_ok=True)

        if not last_text:
            self._snlm0e = None
            snippet = " | ".join(debug_sample)[:160]
            raise RuntimeError(
                f"Leere Antwort von Gemini ({snippet or 'kein Output'})."
            )

        new_meta = {"gemini_metadata": latest_meta or chat_meta[:3]}
        yield "", new_meta
