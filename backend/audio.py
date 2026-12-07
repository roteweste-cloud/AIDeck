"""PipeWire Push-to-Talk audio recorder (16kHz Mono s16 WAV in /dev/shm)."""
from __future__ import annotations

import asyncio
import signal
from pathlib import Path
from typing import Optional

from .deck_env import ensure_deck_dir, spawn_as_deck


SHM_DIR = Path("/dev/shm/aideck")
PTT_AUDIO_PATH = SHM_DIR / "ptt.wav"


class AudioRecorder:
    def __init__(self) -> None:
        self._proc: Optional[asyncio.subprocess.Process] = None

    async def start(self) -> tuple[bool, Optional[str]]:
        if self._proc and self._proc.returncode is None:
            return True, None
        ensure_deck_dir(SHM_DIR)
        PTT_AUDIO_PATH.unlink(missing_ok=True)
        try:
            self._proc = await spawn_as_deck(
                [
                    "pw-record",
                    "--rate",
                    "16000",
                    "--channels",
                    "1",
                    "--format",
                    "s16",
                    str(PTT_AUDIO_PATH),
                ]
            )
            await asyncio.sleep(0.15)
            if self._proc.returncode is not None:
                err_out = ""
                if self._proc.stderr:
                    err_out = (await self._proc.stderr.read()).decode(errors="ignore").strip()
                self._proc = None
                return False, f"pw-record beendet: {err_out or 'Unbekannter Fehler'}"
            return True, None
        except Exception as exc:
            return False, f"pw-record Fehler: {exc}"

    async def stop(self) -> tuple[Optional[Path], Optional[str]]:
        if not self._proc:
            return None, "Keine aktive Aufnahme."
        proc = self._proc
        self._proc = None
        err_out = ""
        try:
            if proc.returncode is None:
                proc.send_signal(signal.SIGINT)
                try:
                    _, stderr_bytes = await asyncio.wait_for(proc.communicate(), timeout=2.5)
                    err_out = (stderr_bytes or b"").decode(errors="ignore").strip()
                except asyncio.TimeoutError:
                    proc.kill()
                    await proc.wait()
            elif proc.stderr:
                err_out = (await proc.stderr.read()).decode(errors="ignore").strip()
        except Exception:
            pass

        if PTT_AUDIO_PATH.exists() and PTT_AUDIO_PATH.stat().st_size > 1000:
            return PTT_AUDIO_PATH, None
        return None, f"Aufnahme zu kurz oder leer. {err_out[:100]}".strip()
