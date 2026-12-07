"""PipeWire Push-to-Talk audio recorder (16kHz Mono s16 WAV in /dev/shm)."""
from __future__ import annotations

import asyncio
import signal
from pathlib import Path
from typing import Optional

from .deck_env import spawn_as_deck


SHM_DIR = Path("/dev/shm/aideck")
PTT_AUDIO_PATH = SHM_DIR / "ptt.wav"


class AudioRecorder:
    def __init__(self) -> None:
        self._proc: Optional[asyncio.subprocess.Process] = None

    async def start(self) -> tuple[bool, Optional[str]]:
        if self._proc and self._proc.returncode is None:
            return True, None
        SHM_DIR.mkdir(parents=True, exist_ok=True)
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
            return True, None
        except Exception as exc:
            return False, f"pw-record Fehler: {exc}"

    async def stop(self) -> tuple[Optional[Path], Optional[str]]:
        if not self._proc:
            return None, "Keine aktive Aufnahme."
        proc = self._proc
        self._proc = None
        try:
            if proc.returncode is None:
                proc.send_signal(signal.SIGINT)
                try:
                    await asyncio.wait_for(proc.wait(), timeout=2.0)
                except asyncio.TimeoutError:
                    proc.kill()
                    await proc.wait()
        except Exception:
            pass

        if PTT_AUDIO_PATH.exists() and PTT_AUDIO_PATH.stat().st_size > 2000:
            return PTT_AUDIO_PATH, None
        return None, "Aufnahme zu kurz oder leer."
