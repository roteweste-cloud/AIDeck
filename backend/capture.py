"""SteamOS Game Mode & Wayland screenshot capture to /dev/shm (zero Steam gallery clutter)."""
from __future__ import annotations

import base64
from pathlib import Path
from typing import Optional, Tuple

from .deck_env import run_as_deck


SHM_DIR = Path("/dev/shm/aideck")
RAW_PATH = SHM_DIR / "raw.png"
SHOT_PATH = SHM_DIR / "shot.jpg"


async def _scale_to_jpeg(input_path: Path, output_path: Path) -> bool:
    """Scale any screenshot (incl. 3440x1440 ultrawide) to max 1280px width JPEG using ffmpeg -update 1."""
    rc, _, _ = await run_as_deck(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(input_path),
            "-vf",
            "scale='min(1280,iw)':-2",
            "-q:v",
            "4",
            "-update",
            "1",
            str(output_path),
        ],
        timeout=4.0,
    )
    return rc == 0 and output_path.exists() and output_path.stat().st_size > 1000


async def capture_screen() -> Tuple[Optional[Path], Optional[str], Optional[str]]:
    """
    Capture the current screen into /dev/shm/aideck/shot.jpg without touching Steam screenshots.
    Returns (path, base64_jpeg, error_message).
    1. Primary (Game Mode): Gamescope PipeWire node -> ffmpeg scale 1280px
    2. Fallback (Desktop / Wayland): spectacle -b -n -> ffmpeg scale 1280px (-update 1)
    Note: kmsgrab is intentionally omitted (fails on 3440x1440 10-bit AR30).
    """
    SHM_DIR.mkdir(parents=True, exist_ok=True)
    for p in (RAW_PATH, SHOT_PATH):
        if p.exists():
            p.unlink(missing_ok=True)

    # 1. Primary: Gamescope PipeWire capture (Game Mode)
    rc, _, err_gst = await run_as_deck(
        [
            "gst-launch-1.0",
            "pipewiresrc",
            "target-object=gamescope",
            "num-buffers=1",
            "!",
            "videoconvert",
            "!",
            "pngenc",
            "!",
            "filesink",
            f"location={RAW_PATH}",
        ],
        timeout=2.0,
    )
    if rc == 0 and RAW_PATH.exists() and RAW_PATH.stat().st_size > 1000:
        if await _scale_to_jpeg(RAW_PATH, SHOT_PATH):
            RAW_PATH.unlink(missing_ok=True)
            b64 = base64.b64encode(SHOT_PATH.read_bytes()).decode("ascii")
            return SHOT_PATH, b64, None

    # 2. Fallback: spectacle -b -n (verified on SteamOS Wayland 3440x1440)
    rc2, _, err_spec = await run_as_deck(
        ["spectacle", "-b", "-n", "-o", str(RAW_PATH)],
        timeout=3.5,
        extra_env={"WAYLAND_DISPLAY": "wayland-0"},
    )
    if rc2 == 0 and RAW_PATH.exists() and RAW_PATH.stat().st_size > 1000:
        if await _scale_to_jpeg(RAW_PATH, SHOT_PATH):
            RAW_PATH.unlink(missing_ok=True)
            b64 = base64.b64encode(SHOT_PATH.read_bytes()).decode("ascii")
            return SHOT_PATH, b64, None

    err_msg = (
        f"Capture fehlgeschlagen (PipeWire: {err_gst.decode(errors='ignore')[:80]} | "
        f"Spectacle: {err_spec.decode(errors='ignore')[:80]})"
    )
    return None, None, err_msg
