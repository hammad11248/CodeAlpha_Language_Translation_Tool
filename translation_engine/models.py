"""Data models, error codes, and configuration for the translation engine."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class TranslationErrorCode(str, Enum):
    """Structured error codes for UI/caller handling without inspecting tracebacks."""

    EMPTY_INPUT = "empty_input"
    INVALID_INPUT = "invalid_input"
    INPUT_TOO_LONG = "input_too_long"
    UNSUPPORTED_SOURCE_LANGUAGE = "unsupported_source_language"
    UNSUPPORTED_TARGET_LANGUAGE = "unsupported_target_language"
    UNSUPPORTED_LANGUAGE_PAIR = "unsupported_language_pair"
    MISSING_CREDENTIALS = "missing_credentials"
    RATE_LIMITED = "rate_limited"
    NETWORK_ERROR = "network_error"
    TIMEOUT = "timeout"
    SERVICE_UNAVAILABLE = "service_unavailable"
    INVALID_RESPONSE = "invalid_response"
    UNKNOWN_ERROR = "unknown_error"


@dataclass(frozen=True)
class TranslationConfig:
    """Configuration for `TranslationService`."""

    provider: str = "google_free"
    api_key: str | None = None
    api_url: str | None = None
    timeout_seconds: float = 10.0
    max_chars: int = 5000
    max_retries: int = 1
    preserve_whitespace: bool = False
    allow_same_language: bool = True
    unsupported_pairs: frozenset[tuple[str, str]] = field(default_factory=frozenset)


@dataclass(frozen=True)
class TranslationResult:
    """Structured outcome returned by every translation call."""

    success: bool
    translated_text: str
    source_text: str
    source_language: str
    target_language: str
    source_language_name: str
    target_language_name: str
    provider: str
    status_message: str
    detected_source_language: str | None = None
    detected_source_name: str | None = None
    error_code: TranslationErrorCode | None = None
    char_count: int = 0
    was_auto_detected: bool = False

    def to_dict(self) -> dict[str, object]:
        """Serialize the result into plain JSON-friendly primitives."""
        return {
            "success": self.success,
            "translated_text": self.translated_text,
            "source_text": self.source_text,
            "source_language": self.source_language,
            "target_language": self.target_language,
            "source_language_name": self.source_language_name,
            "target_language_name": self.target_language_name,
            "detected_source_language": self.detected_source_language,
            "detected_source_name": self.detected_source_name,
            "provider": self.provider,
            "status_message": self.status_message,
            "error_code": self.error_code.value if self.error_code else None,
            "char_count": self.char_count,
            "was_auto_detected": self.was_auto_detected,
        }
