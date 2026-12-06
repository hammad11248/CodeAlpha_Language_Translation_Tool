"""Lightweight bounded session translation history."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from .models import TranslationResult


@dataclass(frozen=True)
class TranslationHistoryEntry:
    """Single recorded translation in session history."""

    id: str
    source_text: str
    translated_text: str
    source_language: str
    target_language: str
    source_language_name: str
    target_language_name: str
    timestamp: str
    detected_source_language: str | None = None
    detected_source_name: str | None = None
    was_auto_detected: bool = False
    provider: str = "google_free"

    @property
    def language_pair_label(self) -> str:
        """Human-readable direction label, showing detected language when auto-detected."""
        if self.was_auto_detected and self.detected_source_name:
            src_label = f"{self.detected_source_name} (auto)"
        else:
            src_label = self.source_language_name
        return f"{src_label} → {self.target_language_name}"

    @property
    def formatted_time(self) -> str:
        """Compact local/UTC time label for history cards."""
        try:
            dt = datetime.fromisoformat(self.timestamp)
            return dt.astimezone().strftime("%H:%M:%S")
        except ValueError:
            return self.timestamp

    def preview_text(self, max_len: int = 48) -> str:
        """Truncated single-line source preview for compact lists."""
        collapsed = " ".join(self.source_text.split())
        if len(collapsed) <= max_len:
            return collapsed
        return collapsed[: max_len - 1].rstrip() + "…"

    def to_dict(self) -> dict[str, Any]:
        """Serialize entry into JSON-friendly primitives."""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TranslationHistoryEntry:
        """Reconstruct a history entry from a dictionary."""
        return cls(
            id=str(data["id"]),
            source_text=str(data["source_text"]),
            translated_text=str(data["translated_text"]),
            source_language=str(data["source_language"]),
            target_language=str(data["target_language"]),
            source_language_name=str(data.get("source_language_name", data["source_language"])),
            target_language_name=str(data.get("target_language_name", data["target_language"])),
            timestamp=str(data["timestamp"]),
            detected_source_language=data.get("detected_source_language"),
            detected_source_name=data.get("detected_source_name"),
            was_auto_detected=bool(data.get("was_auto_detected", False)),
            provider=str(data.get("provider", "google_free")),
        )


class TranslationHistory:
    """Bounded in-memory translation history ordered newest-first."""

    def __init__(
        self,
        max_entries: int = 20,
        *,
        deduplicate_consecutive: bool = True,
    ) -> None:
        if max_entries < 1:
            raise ValueError("max_entries must be at least 1.")
        self.max_entries = max_entries
        self.deduplicate_consecutive = deduplicate_consecutive
        self._entries: list[TranslationHistoryEntry] = []

    def __len__(self) -> int:
        return len(self._entries)

    @property
    def is_empty(self) -> bool:
        return len(self._entries) == 0

    @property
    def entries(self) -> list[TranslationHistoryEntry]:
        """Return a shallow copy of entries in newest-first order."""
        return list(self._entries)

    def add_result(
        self,
        result: TranslationResult,
        *,
        timestamp: datetime | None = None,
    ) -> TranslationHistoryEntry | None:
        """Record a successful `TranslationResult` and enforce `max_entries`."""
        if not result.success or not result.translated_text.strip():
            return None

        ts = (timestamp or datetime.now(timezone.utc)).isoformat()

        if self.deduplicate_consecutive and self._entries:
            latest = self._entries[0]
            if (
                latest.source_text == result.source_text
                and latest.source_language == result.source_language
                and latest.target_language == result.target_language
                and latest.translated_text == result.translated_text
            ):
                updated = TranslationHistoryEntry(
                    id=latest.id,
                    source_text=result.source_text,
                    translated_text=result.translated_text,
                    source_language=result.source_language,
                    target_language=result.target_language,
                    source_language_name=result.source_language_name,
                    target_language_name=result.target_language_name,
                    timestamp=ts,
                    detected_source_language=result.detected_source_language,
                    detected_source_name=result.detected_source_name,
                    was_auto_detected=result.was_auto_detected,
                    provider=result.provider,
                )
                self._entries[0] = updated
                return updated

        entry = TranslationHistoryEntry(
            id=uuid4().hex[:8],
            source_text=result.source_text,
            translated_text=result.translated_text,
            source_language=result.source_language,
            target_language=result.target_language,
            source_language_name=result.source_language_name,
            target_language_name=result.target_language_name,
            timestamp=ts,
            detected_source_language=result.detected_source_language,
            detected_source_name=result.detected_source_name,
            was_auto_detected=result.was_auto_detected,
            provider=result.provider,
        )
        self._entries.insert(0, entry)
        if len(self._entries) > self.max_entries:
            del self._entries[self.max_entries :]
        return entry

    def get_entry(self, entry_id: str) -> TranslationHistoryEntry | None:
        """Look up a history entry by its ID."""
        for entry in self._entries:
            if entry.id == entry_id:
                return entry
        return None

    def to_reload_payload(self, entry_id: str) -> dict[str, Any] | None:
        """Return fields needed to reload an entry back into the translator UI."""
        entry = self.get_entry(entry_id)
        if entry is None:
            return None
        return {
            "source_text": entry.source_text,
            "translated_text": entry.translated_text,
            "source_language": entry.source_language,
            "target_language": entry.target_language,
            "source_language_name": entry.source_language_name,
            "target_language_name": entry.target_language_name,
            "detected_source_language": entry.detected_source_language,
            "detected_source_name": entry.detected_source_name,
            "was_auto_detected": entry.was_auto_detected,
        }

    def remove_entry(self, entry_id: str) -> bool:
        """Remove a single entry by ID; returns True if removed."""
        for idx, entry in enumerate(self._entries):
            if entry.id == entry_id:
                del self._entries[idx]
                return True
        return False

    def clear(self) -> int:
        """Clear all history entries and return the number of cleared items."""
        count = len(self._entries)
        self._entries.clear()
        return count

    def to_list(self) -> list[dict[str, Any]]:
        """Serialize all entries to a list of dictionaries."""
        return [entry.to_dict() for entry in self._entries]

    @classmethod
    def from_list(
        cls,
        items: list[dict[str, Any]],
        *,
        max_entries: int = 20,
    ) -> TranslationHistory:
        """Restore a `TranslationHistory` instance from serialized dictionaries."""
        history = cls(max_entries=max_entries)
        for item in items[:max_entries]:
            history._entries.append(TranslationHistoryEntry.from_dict(item))
        return history
