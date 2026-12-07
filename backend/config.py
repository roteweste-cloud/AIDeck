"""Settings persistence in DECKY_PLUGIN_SETTINGS_DIR."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict


DEFAULT_SETTINGS: Dict[str, Any] = {
    "overlay_trigger": {
        "type": "keyboard",
        "keys": ["KEY_F13"],
        "label": "F13 (oder frei belegen)",
    },
    "ptt_trigger": {
        "type": "keyboard",
        "keys": ["KEY_F14"],
        "label": "F14 / 🎤-Button im Overlay",
    },
    "overlay_mode": "floating",
    "default_include_screenshot": True,
    "quick_prompts": [
        "Kurz: Was ist hier wichtig?",
        "Wohin muss ich als Nächstes?",
        "Welches Item / welche Wahl ist besser?",
        "Übersetze den Text im Bild kurz.",
        "Spoilerfreier Tipp für diese Stelle.",
    ],
    "gemini_model": "gemini-2.5-flash",
}


class SettingsManager:
    def __init__(self, settings_dir: str):
        self.dir = Path(settings_dir)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.path = self.dir / "settings.json"
        self._data: Dict[str, Any] = dict(DEFAULT_SETTINGS)
        self.load()

    def load(self) -> Dict[str, Any]:
        if self.path.exists():
            try:
                loaded = json.loads(self.path.read_text(encoding="utf-8"))
                self._data = {**DEFAULT_SETTINGS, **loaded}
            except Exception:
                self._data = dict(DEFAULT_SETTINGS)
        return self._data

    def get(self) -> Dict[str, Any]:
        return dict(self._data)

    def update(self, patch: Dict[str, Any]) -> Dict[str, Any]:
        self._data.update(patch)
        self.path.write_text(
            json.dumps(self._data, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        return self.get()
