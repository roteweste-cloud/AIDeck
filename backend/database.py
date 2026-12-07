"""SQLite per-game persistent chat threads in DECKY_PLUGIN_RUNTIME_DIR."""
from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path
from typing import Any, Dict, List, Optional


MAX_RECOMMENDED_TURNS = 15


class ThreadDatabase:
    def __init__(self, runtime_dir: str):
        self.dir = Path(runtime_dir)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.dir / "threads.db"
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS threads (
                    game_id TEXT PRIMARY KEY,
                    game_name TEXT NOT NULL,
                    provider_meta TEXT DEFAULT '{}',
                    turn_count INTEGER DEFAULT 0,
                    updated_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    game_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    had_screenshot INTEGER DEFAULT 0,
                    had_audio INTEGER DEFAULT 0,
                    created_at REAL NOT NULL
                );
                """
            )

    def get_thread(self, game_id: str, game_name: str) -> Dict[str, Any]:
        now = time.time()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM threads WHERE game_id = ?", (game_id,)
            ).fetchone()
            if not row:
                conn.execute(
                    "INSERT INTO threads (game_id, game_name, provider_meta, turn_count, updated_at) VALUES (?, ?, '{}', 0, ?)",
                    (game_id, game_name, now),
                )
                turn_count = 0
            else:
                turn_count = row["turn_count"]
                if game_name and row["game_name"] != game_name:
                    conn.execute(
                        "UPDATE threads SET game_name = ?, updated_at = ? WHERE game_id = ?",
                        (game_name, now, game_id),
                    )
            msgs = conn.execute(
                "SELECT id, role, content, had_screenshot, had_audio, created_at FROM messages WHERE game_id = ? ORDER BY id ASC LIMIT 60",
                (game_id,),
            ).fetchall()

        return {
            "game_id": game_id,
            "game_name": game_name,
            "turn_count": turn_count,
            "max_recommended_turns": MAX_RECOMMENDED_TURNS,
            "messages": [
                {
                    "id": m["id"],
                    "role": m["role"],
                    "content": m["content"],
                    "had_screenshot": bool(m["had_screenshot"]),
                    "had_audio": bool(m["had_audio"]),
                    "created_at": m["created_at"],
                }
                for m in msgs
            ],
        }

    def get_provider_meta(self, game_id: str) -> Dict[str, Any]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT provider_meta FROM threads WHERE game_id = ?", (game_id,)
            ).fetchone()
            if row and row["provider_meta"]:
                try:
                    return json.loads(row["provider_meta"])
                except Exception:
                    return {}
        return {}

    def save_provider_meta(self, game_id: str, meta: Dict[str, Any]) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE threads SET provider_meta = ?, updated_at = ? WHERE game_id = ?",
                (json.dumps(meta), time.time(), game_id),
            )

    def add_message(
        self,
        game_id: str,
        game_name: str,
        role: str,
        content: str,
        had_screenshot: bool = False,
        had_audio: bool = False,
        increment_turn: bool = False,
    ) -> int:
        now = time.time()
        with self._connect() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO threads (game_id, game_name, provider_meta, turn_count, updated_at) VALUES (?, ?, '{}', 0, ?)",
                (game_id, game_name, now),
            )
            conn.execute(
                "INSERT INTO messages (game_id, role, content, had_screenshot, had_audio, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (game_id, role, content, int(had_screenshot), int(had_audio), now),
            )
            if increment_turn:
                conn.execute(
                    "UPDATE threads SET turn_count = turn_count + 1, updated_at = ? WHERE game_id = ?",
                    (now, game_id),
                )
            row = conn.execute(
                "SELECT turn_count FROM threads WHERE game_id = ?", (game_id,)
            ).fetchone()
            return int(row["turn_count"]) if row else 0

    def reset_thread(self, game_id: str, game_name: str) -> Dict[str, Any]:
        now = time.time()
        with self._connect() as conn:
            conn.execute("DELETE FROM messages WHERE game_id = ?", (game_id,))
            conn.execute(
                "INSERT OR REPLACE INTO threads (game_id, game_name, provider_meta, turn_count, updated_at) VALUES (?, ?, '{}', 0, ?)",
                (game_id, game_name, now),
            )
        return self.get_thread(game_id, game_name)
