"""Helpers for running PipeWire, Wayland, and Flatpak commands in the `deck` user context."""
from __future__ import annotations

import asyncio
import os
import pwd
from pathlib import Path
from typing import Dict, List, Optional, Tuple


DECK_USER = os.environ.get("DECKY_USER", "deck")
DECK_HOME = os.environ.get("DECKY_USER_HOME", f"/home/{DECK_USER}")


def get_deck_uid_gid() -> Tuple[int, int]:
    try:
        pw = pwd.getpwnam(DECK_USER)
        return pw.pw_uid, pw.pw_gid
    except KeyError:
        return 1000, 1000


def ensure_deck_dir(path: Path) -> None:
    """Create directory and ensure user `deck` can write to it even when backend runs as root."""
    path.mkdir(parents=True, exist_ok=True)
    if os.geteuid() == 0:
        uid, gid = get_deck_uid_gid()
        try:
            os.chown(path, uid, gid)
            os.chmod(path, 0o775)
        except Exception:
            pass


def build_deck_env(extra: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    uid, _ = get_deck_uid_gid()
    env = os.environ.copy()
    env["HOME"] = DECK_HOME
    env["USER"] = DECK_USER
    env["LOGNAME"] = DECK_USER
    env["XDG_RUNTIME_DIR"] = f"/run/user/{uid}"
    env.setdefault("DBUS_SESSION_BUS_ADDRESS", f"unix:path=/run/user/{uid}/bus")
    env.setdefault("WAYLAND_DISPLAY", "wayland-0")
    if extra:
        env.update(extra)
    return env


def _drop_privileges_fn():
    uid, gid = get_deck_uid_gid()

    def _preexec():
        if os.geteuid() == 0:
            os.setgid(gid)
            os.setuid(uid)

    return _preexec


async def run_as_deck(
    cmd: List[str],
    timeout: float = 5.0,
    extra_env: Optional[Dict[str, str]] = None,
) -> Tuple[int, bytes, bytes]:
    env = build_deck_env(extra_env)
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env=env,
        preexec_fn=_drop_privileges_fn() if os.geteuid() == 0 else None,
    )
    try:
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        return proc.returncode or 0, stdout, stderr
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        return -1, b"", b"timeout"


async def spawn_as_deck(
    cmd: List[str],
    extra_env: Optional[Dict[str, str]] = None,
) -> asyncio.subprocess.Process:
    env = build_deck_env(extra_env)
    return await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.PIPE,
        env=env,
        preexec_fn=_drop_privileges_fn() if os.geteuid() == 0 else None,
    )
