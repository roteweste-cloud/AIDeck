"""Abstract provider interface so ChatGPT / Claude can be added later cleanly."""
from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, AsyncIterator, Dict, Optional


SYSTEM_BREVITY_PROMPT = (
    "Du bist ein extrem knapper Gaming-Assistent für das Steam Deck. "
    "Antworte immer auf Deutsch, maximal 2 bis 3 kurze Sätze oder 3 knappe Stichpunkte. "
    "Kein Smalltalk, keine Einleitung, keine Spoiler außer explizit gefragt. "
    "Beziehe dich direkt auf das Spiel und den Screenshot."
)


class BaseAIProvider(ABC):
    name: str = "base"

    @abstractmethod
    async def get_auth_status(self) -> Dict[str, Any]:
        ...

    @abstractmethod
    async def send_turn_stream(
        self,
        game_name: str,
        prompt: str,
        provider_meta: Dict[str, Any],
        is_first_turn: bool,
        image_path: Optional[Path] = None,
        audio_path: Optional[Path] = None,
    ) -> AsyncIterator[tuple[str, Optional[Dict[str, Any]]]]:
        """Yield (text_delta, updated_provider_meta_or_none)."""
        ...
