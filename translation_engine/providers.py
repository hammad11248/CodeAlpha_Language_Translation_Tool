"""Translation provider backends and structured provider exceptions."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
import os
from typing import Any

import requests

from .languages import AUTO_DETECT_CODE, format_language_name
from .models import TranslationConfig, TranslationErrorCode


class ProviderError(Exception):
    """Base exception raised internally by providers and mapped to TranslationResult."""

    def __init__(self, code: TranslationErrorCode, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class ProviderOutput:
    """Normalized raw output from a translation backend."""

    translated_text: str
    detected_source_language: str | None = None


class TranslationProvider(ABC):
    """Abstract base class for translation backends."""

    name: str = "base"
    requires_api_key: bool = False
    supports_auto_detect: bool = True
    env_key_name: str | None = None

    def resolve_api_key(self, config: TranslationConfig) -> str | None:
        """Resolve an API key from explicit config or environment variables."""
        if config.api_key and config.api_key.strip():
            return config.api_key.strip()
        if self.env_key_name:
            env_val = os.getenv(self.env_key_name, "").strip()
            if env_val:
                return env_val
        return None

    def validate_credentials(self, config: TranslationConfig) -> str | None:
        """Validate credentials before issuing network requests."""
        key = self.resolve_api_key(config)
        if self.requires_api_key and not key:
            env_hint = (
                f" Set the {self.env_key_name} environment variable or pass api_key in TranslationConfig."
                if self.env_key_name
                else " Pass api_key in TranslationConfig."
            )
            raise ProviderError(
                TranslationErrorCode.MISSING_CREDENTIALS,
                f"Missing API credentials for {self.display_name}.{env_hint}",
            )
        return key

    @property
    def display_name(self) -> str:
        return self.name

    def check_language_support(self, source_code: str, target_code: str) -> None:
        """Validate provider-specific support for a source/target pair."""
        if source_code == AUTO_DETECT_CODE and not self.supports_auto_detect:
            raise ProviderError(
                TranslationErrorCode.UNSUPPORTED_LANGUAGE_PAIR,
                f"{self.display_name} does not support automatic source-language detection. "
                "Please select a specific source language or switch to a provider with Auto-detect.",
            )

    @abstractmethod
    def translate(
        self,
        text: str,
        source_code: str,
        target_code: str,
        config: TranslationConfig,
        session: requests.Session,
    ) -> ProviderOutput:
        """Perform translation and return normalized `ProviderOutput`."""

    def _request_json(
        self,
        session: requests.Session,
        method: str,
        url: str,
        config: TranslationConfig,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        data_body: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> Any:
        """Execute an HTTP request with unified retry and error translation."""
        attempts = max(1, config.max_retries + 1)
        last_error: ProviderError | None = None

        for attempt in range(attempts):
            try:
                response = session.request(
                    method=method,
                    url=url,
                    params=params,
                    json=json_body,
                    data=data_body,
                    headers=headers,
                    timeout=config.timeout_seconds,
                )
            except requests.Timeout:
                last_error = ProviderError(
                    TranslationErrorCode.TIMEOUT,
                    f"The translation request timed out after {config.timeout_seconds:.1f}s. "
                    "Please check your connection and try again.",
                )
                if attempt + 1 < attempts:
                    continue
                raise last_error
            except requests.ConnectionError:
                last_error = ProviderError(
                    TranslationErrorCode.NETWORK_ERROR,
                    "Unable to reach the translation service. Please check your internet connection.",
                )
                if attempt + 1 < attempts:
                    continue
                raise last_error
            except requests.RequestException as exc:
                raise ProviderError(
                    TranslationErrorCode.NETWORK_ERROR,
                    f"Network communication error while contacting {self.display_name}: {exc.__class__.__name__}.",
                ) from exc

            self._raise_for_http_status(response)

            try:
                return response.json()
            except ValueError as exc:
                raise ProviderError(
                    TranslationErrorCode.INVALID_RESPONSE,
                    f"Received an unreadable response from {self.display_name}. Please try again.",
                ) from exc

        assert last_error is not None
        raise last_error

    def _raise_for_http_status(self, response: requests.Response) -> None:
        """Map HTTP status codes to clear, user-facing `ProviderError`s."""
        status = response.status_code
        if 200 <= status < 300:
            return
        if status in (401, 403):
            raise ProviderError(
                TranslationErrorCode.MISSING_CREDENTIALS,
                f"Authentication failed for {self.display_name} (HTTP {status}). "
                "Please verify your API key and permissions.",
            )
        if status == 429:
            raise ProviderError(
                TranslationErrorCode.RATE_LIMITED,
                f"{self.display_name} rate limit reached. Please wait a moment and try again.",
            )
        if status == 400:
            detail = _extract_error_message(response)
            if detail and "api key" in detail.lower():
                raise ProviderError(
                    TranslationErrorCode.MISSING_CREDENTIALS,
                    f"{self.display_name} requires a valid API key ({detail}).",
                )
            raise ProviderError(
                TranslationErrorCode.UNSUPPORTED_LANGUAGE_PAIR,
                f"{self.display_name} rejected the translation request"
                + (f": {detail}" if detail else "."),
            )
        if status >= 500:
            raise ProviderError(
                TranslationErrorCode.SERVICE_UNAVAILABLE,
                f"{self.display_name} is temporarily unavailable (HTTP {status}). Please try again shortly.",
            )
        raise ProviderError(
            TranslationErrorCode.SERVICE_UNAVAILABLE,
            f"{self.display_name} returned an unexpected error (HTTP {status}).",
        )


def _extract_error_message(response: requests.Response) -> str | None:
    """Safely extract a brief error message from an HTTP error payload."""
    try:
        payload = response.json()
    except ValueError:
        text = (response.text or "").strip()
        return text[:160] if text else None

    if isinstance(payload, dict):
        for key in ("message", "error", "detail"):
            val = payload.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip()
            if isinstance(val, dict) and isinstance(val.get("message"), str):
                return val["message"].strip()
    return None


class GoogleFreeProvider(TranslationProvider):
    """Google Translate public web endpoint (supports Auto-detect, no API key required)."""

    name = "google_free"
    requires_api_key = False
    supports_auto_detect = True
    DEFAULT_URL = "https://translate.googleapis.com/translate_a/single"

    @property
    def display_name(self) -> str:
        return "Google Translate"

    def translate(
        self,
        text: str,
        source_code: str,
        target_code: str,
        config: TranslationConfig,
        session: requests.Session,
    ) -> ProviderOutput:
        url = config.api_url or self.DEFAULT_URL
        params = {
            "client": "gtx",
            "sl": source_code,
            "tl": target_code,
            "dt": "t",
            "q": text,
        }
        payload = self._request_json(session, "GET", url, config, params=params)
        return _parse_google_gtx_payload(payload, source_code)


def _parse_google_gtx_payload(payload: Any, requested_source: str) -> ProviderOutput:
    """Parse Google GTX nested array payload safely."""
    if not isinstance(payload, list) or not payload or not isinstance(payload[0], list):
        raise ProviderError(
            TranslationErrorCode.INVALID_RESPONSE,
            "Translation service returned an unexpected format. Please try again.",
        )

    segments: list[str] = []
    for item in payload[0]:
        if isinstance(item, list) and item and isinstance(item[0], str):
            segments.append(item[0])

    translated = "".join(segments).strip()
    if not translated:
        raise ProviderError(
            TranslationErrorCode.INVALID_RESPONSE,
            "Translation service returned an empty translation. Please try again.",
        )

    detected_lang: str | None = None
    if requested_source == AUTO_DETECT_CODE:
        if len(payload) > 2 and isinstance(payload[2], str) and payload[2].strip():
            detected_lang = payload[2].strip()
        elif (
            len(payload) > 8
            and isinstance(payload[8], list)
            and payload[8]
            and isinstance(payload[8][0], list)
            and payload[8][0]
            and isinstance(payload[8][0][0], str)
        ):
            detected_lang = payload[8][0][0].strip()

    return ProviderOutput(
        translated_text=translated,
        detected_source_language=detected_lang,
    )


class LibreTranslateProvider(TranslationProvider):
    """LibreTranslate REST API provider (supports self-hosted or hosted API key)."""

    name = "libretranslate"
    requires_api_key = False
    supports_auto_detect = True
    env_key_name = "LIBRETRANSLATE_API_KEY"
    DEFAULT_URL = "https://libretranslate.com/translate"

    @property
    def display_name(self) -> str:
        return "LibreTranslate"

    def translate(
        self,
        text: str,
        source_code: str,
        target_code: str,
        config: TranslationConfig,
        session: requests.Session,
    ) -> ProviderOutput:
        url = config.api_url or os.getenv("LIBRETRANSLATE_URL") or self.DEFAULT_URL
        api_key = self.resolve_api_key(config)
        body: dict[str, Any] = {
            "q": text,
            "source": source_code,
            "target": target_code,
            "format": "text",
        }
        if api_key:
            body["api_key"] = api_key

        payload = self._request_json(session, "POST", url, config, json_body=body)
        if not isinstance(payload, dict) or not isinstance(payload.get("translatedText"), str):
            raise ProviderError(
                TranslationErrorCode.INVALID_RESPONSE,
                "LibreTranslate returned an unexpected response.",
            )

        detected_lang: str | None = None
        if source_code == AUTO_DETECT_CODE:
            detected_info = payload.get("detectedLanguage")
            if isinstance(detected_info, dict) and isinstance(detected_info.get("language"), str):
                detected_lang = detected_info["language"].strip() or None

        return ProviderOutput(
            translated_text=payload["translatedText"].strip(),
            detected_source_language=detected_lang,
        )


class DeepLProvider(TranslationProvider):
    """DeepL REST API v2 provider (requires DEEPL_API_KEY)."""

    name = "deepl"
    requires_api_key = True
    supports_auto_detect = True
    env_key_name = "DEEPL_API_KEY"

    _SOURCE_CODE_MAP: dict[str, str] = {
        "en": "EN",
        "es": "ES",
        "fr": "FR",
        "de": "DE",
        "it": "IT",
        "pt": "PT",
        "ru": "RU",
        "zh-CN": "ZH",
        "zh-TW": "ZH",
        "ja": "JA",
        "ko": "KO",
        "ar": "AR",
        "tr": "TR",
        "nl": "NL",
        "pl": "PL",
        "uk": "UK",
        "id": "ID",
        "sv": "SV",
        "el": "EL",
    }
    _TARGET_CODE_MAP: dict[str, str] = {
        **_SOURCE_CODE_MAP,
        "en": "EN-US",
        "pt": "PT-PT",
        "zh-CN": "ZH-HANS",
        "zh-TW": "ZH-HANT",
    }

    @property
    def display_name(self) -> str:
        return "DeepL"

    def check_language_support(self, source_code: str, target_code: str) -> None:
        super().check_language_support(source_code, target_code)
        if source_code != AUTO_DETECT_CODE and source_code not in self._SOURCE_CODE_MAP:
            raise ProviderError(
                TranslationErrorCode.UNSUPPORTED_LANGUAGE_PAIR,
                f"{self.display_name} does not currently support source language '{format_language_name(source_code)}'.",
            )
        if target_code not in self._TARGET_CODE_MAP:
            raise ProviderError(
                TranslationErrorCode.UNSUPPORTED_LANGUAGE_PAIR,
                f"{self.display_name} does not currently support target language '{format_language_name(target_code)}'.",
            )

    def translate(
        self,
        text: str,
        source_code: str,
        target_code: str,
        config: TranslationConfig,
        session: requests.Session,
    ) -> ProviderOutput:
        api_key = self.validate_credentials(config)
        assert api_key is not None

        default_url = (
            "https://api-free.deepl.com/v2/translate"
            if api_key.endswith(":fx")
            else "https://api.deepl.com/v2/translate"
        )
        url = config.api_url or default_url
        body: dict[str, Any] = {
            "text": [text],
            "target_lang": self._TARGET_CODE_MAP[target_code],
        }
        if source_code != AUTO_DETECT_CODE:
            body["source_lang"] = self._SOURCE_CODE_MAP[source_code]

        payload = self._request_json(
            session,
            "POST",
            url,
            config,
            json_body=body,
            headers={"Authorization": f"DeepL-Auth-Key {api_key}"},
        )
        translations = payload.get("translations") if isinstance(payload, dict) else None
        if not isinstance(translations, list) or not translations or not isinstance(translations[0], dict):
            raise ProviderError(
                TranslationErrorCode.INVALID_RESPONSE,
                "DeepL returned an unexpected response.",
            )

        first = translations[0]
        translated = first.get("text")
        if not isinstance(translated, str) or not translated.strip():
            raise ProviderError(
                TranslationErrorCode.INVALID_RESPONSE,
                "DeepL returned an empty translation.",
            )

        detected_raw = first.get("detected_source_language")
        detected_lang = detected_raw.lower() if isinstance(detected_raw, str) and detected_raw.strip() else None
        if detected_lang == "zh":
            detected_lang = "zh-CN"

        return ProviderOutput(
            translated_text=translated.strip(),
            detected_source_language=detected_lang,
        )


class GoogleCloudProvider(TranslationProvider):
    """Google Cloud Translation v2 API provider (requires GOOGLE_TRANSLATE_API_KEY)."""

    name = "google_cloud"
    requires_api_key = True
    supports_auto_detect = True
    env_key_name = "GOOGLE_TRANSLATE_API_KEY"
    DEFAULT_URL = "https://translation.googleapis.com/language/translate/v2"

    @property
    def display_name(self) -> str:
        return "Google Cloud Translation"

    def translate(
        self,
        text: str,
        source_code: str,
        target_code: str,
        config: TranslationConfig,
        session: requests.Session,
    ) -> ProviderOutput:
        api_key = self.validate_credentials(config)
        assert api_key is not None

        url = config.api_url or self.DEFAULT_URL
        body: dict[str, Any] = {
            "q": text,
            "target": target_code,
            "format": "text",
        }
        if source_code != AUTO_DETECT_CODE:
            body["source"] = source_code

        payload = self._request_json(
            session,
            "POST",
            url,
            config,
            params={"key": api_key},
            json_body=body,
        )
        data = payload.get("data") if isinstance(payload, dict) else None
        translations = data.get("translations") if isinstance(data, dict) else None
        if not isinstance(translations, list) or not translations or not isinstance(translations[0], dict):
            raise ProviderError(
                TranslationErrorCode.INVALID_RESPONSE,
                "Google Cloud Translation returned an unexpected response.",
            )

        first = translations[0]
        translated = first.get("translatedText")
        if not isinstance(translated, str) or not translated.strip():
            raise ProviderError(
                TranslationErrorCode.INVALID_RESPONSE,
                "Google Cloud Translation returned an empty translation.",
            )

        detected = first.get("detectedSourceLanguage")
        detected_lang = detected.strip() if isinstance(detected, str) and detected.strip() else None
        return ProviderOutput(
            translated_text=translated.strip(),
            detected_source_language=detected_lang,
        )


class MyMemoryProvider(TranslationProvider):
    """MyMemory Translation API (no key required; requires explicit source language)."""

    name = "mymemory"
    requires_api_key = False
    supports_auto_detect = False
    env_key_name = "MYMEMORY_API_KEY"
    DEFAULT_URL = "https://api.mymemory.translated.net/get"

    @property
    def display_name(self) -> str:
        return "MyMemory"

    def translate(
        self,
        text: str,
        source_code: str,
        target_code: str,
        config: TranslationConfig,
        session: requests.Session,
    ) -> ProviderOutput:
        url = config.api_url or self.DEFAULT_URL
        params: dict[str, Any] = {
            "q": text,
            "langpair": f"{source_code}|{target_code}",
        }
        api_key = self.resolve_api_key(config)
        if api_key:
            params["key"] = api_key

        payload = self._request_json(session, "GET", url, config, params=params)
        if not isinstance(payload, dict):
            raise ProviderError(
                TranslationErrorCode.INVALID_RESPONSE,
                "MyMemory returned an unexpected response.",
            )

        status = payload.get("responseStatus")
        if status == 429:
            raise ProviderError(
                TranslationErrorCode.RATE_LIMITED,
                "MyMemory daily or rate limit reached. Please try again later.",
            )
        if isinstance(status, int) and status >= 400:
            details = payload.get("responseDetails") or "Unsupported language pair or invalid request."
            raise ProviderError(
                TranslationErrorCode.UNSUPPORTED_LANGUAGE_PAIR,
                f"MyMemory could not translate this request: {details}",
            )

        response_data = payload.get("responseData")
        translated = response_data.get("translatedText") if isinstance(response_data, dict) else None
        if not isinstance(translated, str) or not translated.strip():
            raise ProviderError(
                TranslationErrorCode.INVALID_RESPONSE,
                "MyMemory returned an empty translation.",
            )

        return ProviderOutput(translated_text=translated.strip(), detected_source_language=None)


PROVIDER_REGISTRY: dict[str, type[TranslationProvider]] = {
    GoogleFreeProvider.name: GoogleFreeProvider,
    LibreTranslateProvider.name: LibreTranslateProvider,
    DeepLProvider.name: DeepLProvider,
    GoogleCloudProvider.name: GoogleCloudProvider,
    MyMemoryProvider.name: MyMemoryProvider,
}


def create_provider(provider_name: str) -> TranslationProvider:
    """Instantiate a registered provider by name or raise a clear ProviderError."""
    normalized = (provider_name or "").strip().lower()
    provider_cls = PROVIDER_REGISTRY.get(normalized)
    if provider_cls is None:
        available = ", ".join(sorted(PROVIDER_REGISTRY))
        raise ProviderError(
            TranslationErrorCode.INVALID_INPUT,
            f"Unknown translation provider '{provider_name}'. Available providers: {available}.",
        )
    return provider_cls()
