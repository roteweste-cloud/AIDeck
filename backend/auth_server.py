"""On-demand lightweight HTTP server (asyncio stdlib only, 0 MB idle RAM) for easy Gemini login from phone/PC."""
from __future__ import annotations

import asyncio
import html
import socket
import urllib.parse
from typing import Awaitable, Callable, Optional


LOGIN_PORT = 8765

HTML_PAGE = """<!doctype html>
<html lang="de">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>AIDeck – Gemini Login</title>
<style>
  body { font-family: system-ui, sans-serif; background: #0f172a; color: #f1f5f9; max-width: 540px; margin: 24px auto; padding: 16px; }
  h1 { font-size: 1.3rem; margin-bottom: 6px; }
  .card { background: #1e293b; border-radius: 12px; padding: 16px; margin-top: 14px; border: 1px solid #334155; }
  ol { padding-left: 20px; line-height: 1.5; font-size: 0.92rem; color: #cbd5e1; }
  label { display: block; font-weight: 600; margin-top: 12px; font-size: 0.9rem; }
  input { width: 100%; box-sizing: border-box; padding: 10px; margin-top: 4px; border-radius: 8px; border: 1px solid #475569; background: #0f172a; color: #f8fafc; font-family: monospace; }
  button { width: 100%; margin-top: 16px; padding: 12px; border: 0; border-radius: 8px; background: #2563eb; color: white; font-size: 1rem; font-weight: 700; cursor: pointer; }
  .msg { padding: 10px 12px; border-radius: 8px; margin-bottom: 12px; font-weight: 600; }
  .ok { background: #064e3b; color: #6ee7b7; }
  .err { background: #7f1d1d; color: #fca5a5; }
</style>
</head>
<body>
  <h1>✨ AIDeck – Gemini Web-Login</h1>
  {banner}
  <div class="card">
    <ol>
      <li>Öffne am PC <a href="https://gemini.google.com/app" target="_blank" style="color:#60a5fa">gemini.google.com</a> und logge dich normal ein.</li>
      <li>Drücke <b>F12</b> → Tab <b>Application</b> (Chrome) bzw. <b>Speicher</b> (Firefox) → <b>Cookies</b> → <code>https://gemini.google.com</code>.</li>
      <li>Kopiere den Wert von <code>__Secure-1PSID</code> (Pflicht) und optional <code>__Secure-1PSIDTS</code> hier hinein.</li>
    </ol>
    <form method="POST" action="/save">
      <label for="psid">__Secure-1PSID (Pflicht)</label>
      <input id="psid" name="psid" required placeholder="g.a000..." autocomplete="off">
      <label for="psidts">__Secure-1PSIDTS (Optional, empfohlen)</label>
      <input id="psidts" name="psidts" placeholder="sidts-..." autocomplete="off">
      <button type="submit">An Steam Deck senden & verbinden</button>
    </form>
  </div>
</body>
</html>
"""


def get_local_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "steamdeck.local"


class CompanionLoginServer:
    def __init__(self, on_save_cookies: Callable[[str, str], Awaitable[dict]]) -> None:
        self._on_save_cookies = on_save_cookies
        self._server: Optional[asyncio.AbstractServer] = None
        self._auto_stop_task: Optional[asyncio.Task] = None

    async def start(self) -> dict:
        ip = get_local_ip()
        url = f"http://{ip}:{LOGIN_PORT}"
        if self._server is not None:
            return {"ok": True, "url": url, "message": f"Login-Seite aktiv: {url}"}

        try:
            self._server = await asyncio.start_server(
                self._handle_client, "0.0.0.0", LOGIN_PORT
            )
            self._auto_stop_task = asyncio.create_task(self._auto_stop_after(300))
            return {"ok": True, "url": url, "message": f"Öffne am PC/Handy: {url}"}
        except Exception as exc:
            return {"ok": False, "url": None, "message": f"Server-Fehler: {exc}"}

    async def stop(self) -> None:
        if self._auto_stop_task:
            self._auto_stop_task.cancel()
            self._auto_stop_task = None
        if self._server:
            self._server.close()
            try:
                await self._server.wait_closed()
            except Exception:
                pass
            self._server = None

    async def _auto_stop_after(self, seconds: int) -> None:
        try:
            await asyncio.sleep(seconds)
            await self.stop()
        except asyncio.CancelledError:
            pass

    async def _handle_client(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        try:
            raw = await asyncio.wait_for(reader.read(65536), timeout=5.0)
            req = raw.decode("utf-8", errors="ignore")
            if not req:
                return
            head, _, body = req.partition("\r\n\r\n")
            first_line = head.splitlines()[0] if head else ""
            parts = first_line.split(" ")
            method = parts[0] if len(parts) > 0 else "GET"
            path = parts[1] if len(parts) > 1 else "/"

            banner = ""
            should_stop = False
            if method == "POST" and path == "/save":
                form = urllib.parse.parse_qs(body)
                psid = (form.get("psid") or [""])[0].strip()
                psidts = (form.get("psidts") or [""])[0].strip()
                res = await self._on_save_cookies(psid, psidts)
                if res.get("authenticated"):
                    banner = '<div class="msg ok">✓ Verbunden! Du kannst dieses Fenster schließen und auf dem Steam Deck loslegen.</div>'
                    should_stop = True
                else:
                    msg = html.escape(str(res.get("message", "Fehler")))
                    banner = f'<div class="msg err">{msg}</div>'

            page = HTML_PAGE.replace("{banner}", banner).encode("utf-8")
            response = (
                b"HTTP/1.1 200 OK\r\n"
                b"Content-Type: text/html; charset=utf-8\r\n"
                + f"Content-Length: {len(page)}\r\n".encode("ascii")
                + b"Connection: close\r\n\r\n"
                + page
            )
            writer.write(response)
            await writer.drain()
            if should_stop:
                asyncio.create_task(self.stop())
        except Exception:
            pass
        finally:
            try:
                writer.close()
                await writer.wait_closed()
            except Exception:
                pass
