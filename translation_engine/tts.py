"""Optional, resilient text-to-speech (TTS) synthesis helpers."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import io
from typing import Callable

import requests

from .languages import Language, format_language_name, is_auto_detect, resolve_language


class TTSErrorCode(str, Enum):
    """Structured error codes for TTS synthesis failures."""

    EMPTY_INPUT = "empty_input"
    INPUT_TOO_LONG = "input_too_long"
    UNSUPPORTED_LANGUAGE = "unsupported_language"
    ENGINE_UNAVAILABLE = "engine_unavailable"
    NETWORK_ERROR = "network_error"
    TIMEOUT = "timeout"
    RATE_LIMITED = "rate_limited"
    SYNTHESIS_FAILED = "synthesis_failed"


@dataclass(frozen=True)
class TTSResult:
    """Structured result for TTS audio synthesis."""

    success: bool
    audio_bytes: bytes | None
    mime_type: str
    language_code: str
    language_name: str
    provider: str
    status_message: str
    error_code: TTSErrorCode | None = None


# Mapping from our curated language codes to Google TTS / gTTS language tags.
# Languages omitted here (e.g., Persian 'fa') are reported as unsupported cleanly.
TTS_LANGUAGE_CODES: dict[str, str] = {
    "en": "en",
    "es": "es",
    "fr": "fr",
    "de": "de",
    "it": "it",
    "pt": "pt",
    "ru": "ru",
    "zh-CN": "zh-CN",
    "zh-TW": "zh-TW",
    "ja": "ja",
    "ko": "ko",
    "ar": "ar",
    "hi": "hi",
    "ur": "ur",
    "bn": "bn",
    "tr": "tr",
    "nl": "nl",
    "pl": "pl",
    "uk": "uk",
    "vi": "vi",
    "th": "th",
    "id": "id",
    "sv": "sv",
    "el": "el",
}


def is_tts_supported(language_code: str | None) -> bool:
    """Return True if the given language code is supported for TTS playback."""
    if not isinstance(language_code, str) or is_auto_detect(language_code):
        return False
    lang = resolve_language(language_code, allow_auto=False)
    if lang is None:
        return False
    return lang.code in TTS_LANGUAGE_CODES


def get_tts_supported_languages() -> list[Language]:
    """Return curated languages that support TTS playback."""
    supported: list[Language] = []
    for code in TTS_LANGUAGE_CODES:
        lang = resolve_language(code, allow_auto=False)
        if lang is not None:
            supported.append(lang)
    return supported


TTSSynthesizer = Callable[[str, str], bytes]


class TextToSpeechService:
    """Resilient TTS synthesis service returning playable MP3 bytes or clean errors."""

    GOOGLE_TTS_URL = "https://translate.google.com/translate_tts"

    def __init__(
        self,
        *,
        provider: str = "auto",
        timeout_seconds: float = 8.0,
        max_chars: int = 500,
        session: requests.Session | None = None,
        synthesizer: TTSSynthesizer | None = None,
    ) -> None:
        self.provider = (provider or "auto").strip().lower()
        self.timeout_seconds = timeout_seconds
        self.max_chars = max_chars
        self._owns_session = session is None
        self._session = session or requests.Session()
        self._synthesizer = synthesizer

    def __enter__(self) -> TextToSpeechService:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        """Close the internal HTTP session if owned by this instance."""
        if self._owns_session:
            self._session.close()

    def synthesize(self, text: str, language_code: str) -> TTSResult:
        """Synthesize `text` in `language_code` into audio bytes without raising exceptions."""
        if not isinstance(text, str) or not text.strip():
            return self._error(
                language_code=str(language_code or ""),
                error_code=TTSErrorCode.EMPTY_INPUT,
                message="No translated text is available for audio playback.",
            )

        cleaned = text.strip()
        if self.max_chars > 0 and len(cleaned) > self.max_chars:
            return self._error(
                language_code=str(language_code or ""),
                error_code=TTSErrorCode.INPUT_TOO_LONG,
                message=(
                    f"Audio playback is limited to {self.max_chars:,} characters "
                    f"(text has {len(cleaned):,})."
                ),
            )

        if not isinstance(language_code, str) or is_auto_detect(language_code):
            return self._error(
                language_code=str(language_code or ""),
                error_code=TTSErrorCode.UNSUPPORTED_LANGUAGE,
                message="Please select a specific target language for audio playback.",
            )

        lang_obj = resolve_language(language_code, allow_auto=False)
        resolved_code = lang_obj.code if lang_obj else language_code.strip()
        lang_name = lang_obj.name if lang_obj else format_language_name(resolved_code)

        if resolved_code not in TTS_LANGUAGE_CODES:
            return self._error(
                language_code=resolved_code,
                language_name=lang_name,
                error_code=TTSErrorCode.UNSUPPORTED_LANGUAGE,
                message=f"Text-to-speech playback is not supported for {lang_name}.",
            )

        tts_lang = TTS_LANGUAGE_CODES[resolved_code]

        if self._synthesizer is not None:
            return self._run_custom_synthesizer(cleaned, resolved_code, lang_name, tts_lang)

        if self.provider == "gtts":
            return self._synthesize_with_gtts(cleaned, resolved_code, lang_name, tts_lang)

        if self.provider == "auto":
            gtts_result = self._try_gtts_if_installed(cleaned, resolved_code, lang_name, tts_lang)
            if gtts_result is not None:
                return gtts_result

        return self._synthesize_with_google_http(cleaned, resolved_code, lang_name, tts_lang)

    def _run_custom_synthesizer(
        self,
        text: str,
        resolved_code: str,
        lang_name: str,
        tts_lang: str,
    ) -> TTSResult:
        assert self._synthesizer is not None
        try:
            audio = self._synthesizer(text, tts_lang)
        except Exception:
            return self._error(
                language_code=resolved_code,
                language_name=lang_name,
                error_code=TTSErrorCode.SYNTHESIS_FAILED,
                message=f"Audio synthesis failed for {lang_name}.",
            )
        if not isinstance(audio, (bytes, bytearray)) or not audio:
            return self._error(
                language_code=resolved_code,
                language_name=lang_name,
                error_code=TTSErrorCode.SYNTHESIS_FAILED,
                message="Audio synthesis returned empty audio data.",
            )
        return TTSResult(
            success=True,
            audio_bytes=bytes(audio),
            mime_type="audio/mpeg",
            language_code=resolved_code,
            language_name=lang_name,
            provider="custom",
            status_message=f"Audio ready in {lang_name}.",
        )

    def _try_gtts_if_installed(
        self,
        text: str,
        resolved_code: str,
        lang_name: str,
        tts_lang: str,
    ) -> TTSResult | None:
        try:
            import gtts  # type: ignore[import-not-found]  # noqa: F401
        except ImportError:
            return None
        return self._synthesize_with_gtts(text, resolved_code, lang_name, tts_lang)

    def _synthesize_with_gtts(
        self,
        text: str,
        resolved_code: str,
        lang_name: str,
        tts_lang: str,
    ) -> TTSResult:
        try:
            from gtts import gTTS  # type: ignore[import-not-found]
        except ImportError:
            return self._error(
                language_code=resolved_code,
                language_name=lang_name,
                error_code=TTSErrorCode.ENGINE_UNAVAILABLE,
                message="The gTTS package is not installed; text-to-speech is unavailable.",
            )

        try:
            buffer = io.BytesIO()
            tts = gTTS(text=text, lang=tts_lang)
            tts.write_to_fp(buffer)
            audio = buffer.getvalue()
            if not audio:
                return self._error(
                    language_code=resolved_code,
                    language_name=lang_name,
                    error_code=TTSErrorCode.SYNTHESIS_FAILED,
                    message="Audio synthesis produced no output.",
                )
            return TTSResult(
                success=True,
                audio_bytes=audio,
                mime_type="audio/mpeg",
                language_code=resolved_code,
                language_name=lang_name,
                provider="gtts",
                status_message=f"Audio ready in {lang_name}.",
            )
        except ValueError:
            return self._error(
                language_code=resolved_code,
                language_name=lang_name,
                error_code=TTSErrorCode.UNSUPPORTED_LANGUAGE,
                message=f"Text-to-speech is not supported for {lang_name}.",
            )
        except Exception:
            return self._error(
                language_code=resolved_code,
                language_name=lang_name,
                error_code=TTSErrorCode.NETWORK_ERROR,
                message="Unable to generate speech audio right now (service offline or unreachable).",
            )

    def _synthesize_with_google_http(
        self,
        text: str,
        resolved_code: str,
        lang_name: str,
        tts_lang: str,
    ) -> TTSResult:
        params = {
            "ie": "UTF-8",
            "client": "tw-ob",
            "tl": tts_lang,
            "q": text,
        }
        try:
            response = self._session.request(
                method="GET",
                url=self.GOOGLE_TTS_URL,
                params=params,
                timeout=self.timeout_seconds,
            )
        except requests.Timeout:
            return self._error(
                language_code=resolved_code,
                language_name=lang_name,
                error_code=TTSErrorCode.TIMEOUT,
                message="Audio synthesis timed out. Please try again.",
            )
        except requests.ConnectionError:
            return self._error(
                language_code=resolved_code,
                language_name=lang_name,
                error_code=TTSErrorCode.NETWORK_ERROR,
                message="Text-to-speech is unavailable while offline or unreachable.",
            )
        except requests.RequestException:
            return self._error(
                language_code=resolved_code,
                language_name=lang_name,
                error_code=TTSErrorCode.NETWORK_ERROR,
                message="Unable to reach the text-to-speech service.",
            )
        except Exception:
            return self._error(
                language_code=resolved_code,
                language_name=lang_name,
                error_code=TTSErrorCode.SYNTHESIS_FAILED,
                message="Audio synthesis failed unexpectedly.",
            )

        status = response.status_code
        if status == 429:
            return self._error(
                language_code=resolved_code,
                language_name=lang_name,
                error_code=TTSErrorCode.RATE_LIMITED,
                message="Text-to-speech rate limit reached. Please wait a moment and try again.",
            )
        if status in (400, 404):
            return self._error(
                language_code=resolved_code,
                language_name=lang_name,
                error_code=TTSErrorCode.UNSUPPORTED_LANGUAGE,
                message=f"Text-to-speech playback is not supported for {lang_name}.",
            )
        if status >= 400:
            return self._error(
                language_code=resolved_code,
                language_name=lang_name,
                error_code=TTSErrorCode.ENGINE_UNAVAILABLE,
                message=f"Text-to-speech service is temporarily unavailable (HTTP {status}).",
            )

        audio = getattr(response, "content", b"")
        content_type = ""
        headers = getattr(response, "headers", None)
        if isinstance(headers, dict):
            content_type = str(headers.get("Content-Type", "")).lower()

        if not isinstance(audio, (bytes, bytearray)) or not audio:
            return self._error(
                language_code=resolved_code,
                language_name=lang_name,
                error_code=TTSErrorCode.SYNTHESIS_FAILED,
                message="Audio synthesis returned empty audio data.",
            )
        if content_type and "audio" not in content_type and "octet-stream" not in content_type:
            return self._error(
                language_code=resolved_code,
                language_name=lang_name,
                error_code=TTSErrorCode.SYNTHESIS_FAILED,
                message="Audio service returned an unexpected non-audio response.",
            )

        return TTSResult(
            success=True,
            audio_bytes=bytes(audio),
            mime_type="audio/mpeg",
            language_code=resolved_code,
            language_name=lang_name,
            provider="google_tts",
            status_message=f"Audio ready in {lang_name}.",
        )

    def _error(
        self,
        *,
        language_code: str,
        error_code: TTSErrorCode,
        message: str,
        language_name: str | None = None,
    ) -> TTSResult:
        return TTSResult(
            success=False,
            audio_bytes=None,
            mime_type="audio/mpeg",
            language_code=language_code,
            language_name=language_name or format_language_name(language_code),
            provider=self.provider,
            status_message=message,
            error_code=error_code,
        )


def synthesize_speech(
    text: str,
    language_code: str,
    *,
    provider: str = "auto",
    timeout_seconds: float = 8.0,
    max_chars: int = 500,
) -> TTSResult:
    """Convenience wrapper for one-off speech synthesis."""
    with TextToSpeechService(
        provider=provider,
        timeout_seconds=timeout_seconds,
        max_chars=max_chars,
    ) as service:
        return service.synthesize(text=text, language_code=language_code)
