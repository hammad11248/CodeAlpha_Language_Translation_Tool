"""Core Language Translation Engine package."""

from .clipboard import ClipboardResult, copy_to_clipboard
from .engine import TranslationService, translate_text
from .history import TranslationHistory, TranslationHistoryEntry
from .languages import (
    AUTO_DETECT,
    AUTO_DETECT_CODE,
    SUPPORTED_LANGUAGES,
    Language,
    format_language_name,
    get_language_choices,
    get_source_languages,
    get_supported_languages,
    get_target_languages,
    is_auto_detect,
    resolve_language,
)
from .models import TranslationConfig, TranslationErrorCode, TranslationResult
from .providers import (
    DeepLProvider,
    GoogleCloudProvider,
    GoogleFreeProvider,
    LibreTranslateProvider,
    MyMemoryProvider,
    ProviderError,
    ProviderOutput,
    TranslationProvider,
    create_provider,
)
from .tts import (
    TTS_LANGUAGE_CODES,
    TextToSpeechService,
    TTSErrorCode,
    TTSResult,
    get_tts_supported_languages,
    is_tts_supported,
    synthesize_speech,
)

__all__ = [
    "AUTO_DETECT",
    "AUTO_DETECT_CODE",
    "ClipboardResult",
    "DeepLProvider",
    "GoogleCloudProvider",
    "GoogleFreeProvider",
    "Language",
    "LibreTranslateProvider",
    "MyMemoryProvider",
    "ProviderError",
    "ProviderOutput",
    "SUPPORTED_LANGUAGES",
    "TTS_LANGUAGE_CODES",
    "TTSErrorCode",
    "TTSResult",
    "TextToSpeechService",
    "TranslationConfig",
    "TranslationErrorCode",
    "TranslationHistory",
    "TranslationHistoryEntry",
    "TranslationProvider",
    "TranslationResult",
    "TranslationService",
    "copy_to_clipboard",
    "create_provider",
    "format_language_name",
    "get_language_choices",
    "get_source_languages",
    "get_supported_languages",
    "get_target_languages",
    "get_tts_supported_languages",
    "is_auto_detect",
    "is_tts_supported",
    "resolve_language",
    "synthesize_speech",
    "translate_text",
]
