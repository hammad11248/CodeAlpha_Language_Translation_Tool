"""Core translation service orchestrating validation, providers, and UX-friendly results."""

from __future__ import annotations

from typing import Any

import requests

from .languages import (
    AUTO_DETECT,
    AUTO_DETECT_CODE,
    Language,
    format_language_name,
    get_language_choices,
    get_source_languages,
    get_target_languages,
    is_auto_detect,
    resolve_language,
)
from .models import TranslationConfig, TranslationErrorCode, TranslationResult
from .providers import ProviderError, TranslationProvider, create_provider


class TranslationService:
    """Reusable, UI-agnostic service for validating and translating text."""

    def __init__(
        self,
        config: TranslationConfig | None = None,
        provider: TranslationProvider | None = None,
        session: requests.Session | None = None,
    ) -> None:
        self.config = config or TranslationConfig()
        self._owns_session = session is None
        self._session = session or requests.Session()
        self._provider = provider or create_provider(self.config.provider)

    def __enter__(self) -> TranslationService:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        """Close the internal HTTP session if created by this service."""
        if self._owns_session:
            self._session.close()

    @property
    def provider_name(self) -> str:
        """Return the active provider identifier."""
        return self._provider.name

    @staticmethod
    def list_source_languages(include_auto: bool = True) -> list[Language]:
        """Return curated source languages (with Auto-detect first by default)."""
        return get_source_languages(include_auto=include_auto)

    @staticmethod
    def list_target_languages() -> list[Language]:
        """Return curated target languages."""
        return get_target_languages()

    @staticmethod
    def list_language_choices(include_auto: bool = False) -> list[tuple[str, str]]:
        """Return `(display_name, code)` tuples for UI dropdowns."""
        return get_language_choices(include_auto=include_auto)

    @staticmethod
    def swap_languages(
        source_lang: str,
        target_lang: str,
        detected_source_lang: str | None = None,
    ) -> tuple[str, str]:
        """Swap source and target language codes cleanly for a UI swap action.

        If source is `auto` and a `detected_source_lang` is available (and valid as a target),
        the target becomes that detected language while the new source becomes the prior target.
        """
        tgt = resolve_language(target_lang, allow_auto=False)
        tgt_code = tgt.code if tgt else target_lang

        if is_auto_detect(source_lang):
            if detected_source_lang:
                detected = resolve_language(detected_source_lang, allow_auto=False)
                if detected is not None:
                    return tgt_code, detected.code
            return tgt_code, tgt_code

        src = resolve_language(source_lang, allow_auto=False)
        src_code = src.code if src else source_lang
        return tgt_code, src_code

    def translate(
        self,
        text: str,
        source_lang: str = AUTO_DETECT_CODE,
        target_lang: str = "en",
    ) -> TranslationResult:
        """Validate inputs, perform translation, and always return a clean `TranslationResult`."""
        # 1. Validate input text type, emptiness, and length.
        if not isinstance(text, str):
            return self._error_result(
                source_text="",
                source_lang=str(source_lang or AUTO_DETECT_CODE),
                target_lang=str(target_lang or ""),
                error_code=TranslationErrorCode.INVALID_INPUT,
                message="Input text must be a string.",
            )

        prepared_text = text if self.config.preserve_whitespace else text.strip()
        if not prepared_text or not text.strip():
            return self._error_result(
                source_text=text,
                source_lang=str(source_lang or AUTO_DETECT_CODE),
                target_lang=str(target_lang or ""),
                error_code=TranslationErrorCode.EMPTY_INPUT,
                message="Please enter some text to translate.",
            )

        char_count = len(prepared_text)
        if self.config.max_chars > 0 and char_count > self.config.max_chars:
            return self._error_result(
                source_text=prepared_text,
                source_lang=str(source_lang or AUTO_DETECT_CODE),
                target_lang=str(target_lang or ""),
                error_code=TranslationErrorCode.INPUT_TOO_LONG,
                message=(
                    f"Input text is too long ({char_count:,} characters). "
                    f"Maximum allowed is {self.config.max_chars:,} characters."
                ),
                char_count=char_count,
            )

        # 2. Validate source and target languages.
        src_obj = resolve_language(source_lang, allow_auto=True)
        if src_obj is None:
            return self._error_result(
                source_text=prepared_text,
                source_lang=str(source_lang or ""),
                target_lang=str(target_lang or ""),
                error_code=TranslationErrorCode.UNSUPPORTED_SOURCE_LANGUAGE,
                message=(
                    f"Unsupported source language '{source_lang}'. "
                    "Please choose a supported language or Auto-detect."
                ),
                char_count=char_count,
            )

        if is_auto_detect(target_lang):
            return self._error_result(
                source_text=prepared_text,
                source_lang=src_obj.code,
                target_lang=AUTO_DETECT_CODE,
                source_name=src_obj.name,
                target_name=AUTO_DETECT.name,
                error_code=TranslationErrorCode.UNSUPPORTED_TARGET_LANGUAGE,
                message=(
                    "Auto-detect cannot be used as the target language. "
                    "Please select a specific target language."
                ),
                char_count=char_count,
            )

        tgt_obj = resolve_language(target_lang, allow_auto=False)
        if tgt_obj is None:
            return self._error_result(
                source_text=prepared_text,
                source_lang=src_obj.code,
                target_lang=str(target_lang or ""),
                source_name=src_obj.name,
                error_code=TranslationErrorCode.UNSUPPORTED_TARGET_LANGUAGE,
                message=(
                    f"Unsupported target language '{target_lang}'. "
                    "Please select a supported target language."
                ),
                char_count=char_count,
            )

        # 3. Check configured unsupported language pairs.
        pair_key = (src_obj.code.lower(), tgt_obj.code.lower())
        normalized_blocked = {
            (a.lower(), b.lower()) for a, b in self.config.unsupported_pairs
        }
        if pair_key in normalized_blocked:
            return self._error_result(
                source_text=prepared_text,
                source_lang=src_obj.code,
                target_lang=tgt_obj.code,
                source_name=src_obj.name,
                target_name=tgt_obj.name,
                error_code=TranslationErrorCode.UNSUPPORTED_LANGUAGE_PAIR,
                message=(
                    f"Translating from {src_obj.name} to {tgt_obj.name} "
                    "is not supported by the current configuration."
                ),
                char_count=char_count,
            )

        # 4. Handle identical explicit source and target languages.
        if src_obj.code != AUTO_DETECT_CODE and src_obj.code == tgt_obj.code:
            if self.config.allow_same_language:
                return TranslationResult(
                    success=True,
                    translated_text=prepared_text,
                    source_text=prepared_text,
                    source_language=src_obj.code,
                    target_language=tgt_obj.code,
                    source_language_name=src_obj.name,
                    target_language_name=tgt_obj.name,
                    provider=self.provider_name,
                    status_message=(
                        f"Source and target languages are both {tgt_obj.name}; "
                        "returned original text."
                    ),
                    char_count=char_count,
                )
            return self._error_result(
                source_text=prepared_text,
                source_lang=src_obj.code,
                target_lang=tgt_obj.code,
                source_name=src_obj.name,
                target_name=tgt_obj.name,
                error_code=TranslationErrorCode.UNSUPPORTED_LANGUAGE_PAIR,
                message=f"Source and target languages cannot both be {tgt_obj.name}.",
                char_count=char_count,
            )

        # 5. Validate provider-level support & credentials, then execute translation.
        try:
            self._provider.check_language_support(src_obj.code, tgt_obj.code)
            self._provider.validate_credentials(self.config)
            output = self._provider.translate(
                text=prepared_text,
                source_code=src_obj.code,
                target_code=tgt_obj.code,
                config=self.config,
                session=self._session,
            )
        except ProviderError as exc:
            return self._error_result(
                source_text=prepared_text,
                source_lang=src_obj.code,
                target_lang=tgt_obj.code,
                source_name=src_obj.name,
                target_name=tgt_obj.name,
                error_code=exc.code,
                message=exc.message,
                char_count=char_count,
            )
        except Exception:
            return self._error_result(
                source_text=prepared_text,
                source_lang=src_obj.code,
                target_lang=tgt_obj.code,
                source_name=src_obj.name,
                target_name=tgt_obj.name,
                error_code=TranslationErrorCode.UNKNOWN_ERROR,
                message="An unexpected error occurred while translating. Please try again.",
                char_count=char_count,
            )

        # 6. Build clean success response with auto-detection metadata.
        detected_code, detected_name = self._normalize_detected_language(
            src_obj.code, output.detected_source_language
        )
        was_auto_detected = src_obj.code == AUTO_DETECT_CODE and detected_code is not None

        if src_obj.code == AUTO_DETECT_CODE:
            if detected_name:
                status_message = (
                    f"Translated from {detected_name} (auto-detected) to {tgt_obj.name}."
                )
            else:
                status_message = f"Translated to {tgt_obj.name}."
        else:
            status_message = f"Translated from {src_obj.name} to {tgt_obj.name}."

        return TranslationResult(
            success=True,
            translated_text=output.translated_text,
            source_text=prepared_text,
            source_language=src_obj.code,
            target_language=tgt_obj.code,
            source_language_name=src_obj.name,
            target_language_name=tgt_obj.name,
            detected_source_language=detected_code,
            detected_source_name=detected_name,
            provider=self.provider_name,
            status_message=status_message,
            error_code=None,
            char_count=char_count,
            was_auto_detected=was_auto_detected,
        )

    @staticmethod
    def _normalize_detected_language(
        requested_source: str,
        raw_detected: str | None,
    ) -> tuple[str | None, str | None]:
        if requested_source != AUTO_DETECT_CODE or not raw_detected:
            return None, None
        resolved = resolve_language(raw_detected, allow_auto=False)
        if resolved is not None:
            return resolved.code, resolved.name
        return raw_detected, format_language_name(raw_detected)

    def _error_result(
        self,
        *,
        source_text: str,
        source_lang: str,
        target_lang: str,
        error_code: TranslationErrorCode,
        message: str,
        source_name: str | None = None,
        target_name: str | None = None,
        char_count: int = 0,
    ) -> TranslationResult:
        return TranslationResult(
            success=False,
            translated_text="",
            source_text=source_text,
            source_language=source_lang,
            target_language=target_lang,
            source_language_name=source_name or format_language_name(source_lang),
            target_language_name=target_name or format_language_name(target_lang),
            provider=self.provider_name,
            status_message=message,
            error_code=error_code,
            char_count=char_count,
            was_auto_detected=False,
        )


def translate_text(
    text: str,
    target_lang: str = "en",
    source_lang: str = AUTO_DETECT_CODE,
    **config_kwargs: Any,
) -> TranslationResult:
    """Convenience function for one-off translations without manually managing a service."""
    config = TranslationConfig(**config_kwargs) if config_kwargs else TranslationConfig()
    try:
        with TranslationService(config=config) as service:
            return service.translate(text=text, source_lang=source_lang, target_lang=target_lang)
    except ProviderError as exc:
        return TranslationResult(
            success=False,
            translated_text="",
            source_text=text if isinstance(text, str) else "",
            source_language=str(source_lang),
            target_language=str(target_lang),
            source_language_name=format_language_name(source_lang),
            target_language_name=format_language_name(target_lang),
            provider=config.provider,
            status_message=exc.message,
            error_code=exc.code,
            char_count=len(text.strip()) if isinstance(text, str) else 0,
            was_auto_detected=False,
        )
