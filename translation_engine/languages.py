"""Curated language definitions and lookup helpers for the translation engine."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Language:
    """Represents a supported language option."""

    code: str
    name: str
    native_name: str
    rtl: bool = False
    aliases: tuple[str, ...] = field(default_factory=tuple)

    @property
    def display_label(self) -> str:
        """Human-friendly label suitable for dropdowns and status messages."""
        if self.code == AUTO_DETECT_CODE:
            return self.name
        if self.native_name and self.native_name.lower() != self.name.lower():
            return f"{self.name} ({self.native_name})"
        return self.name


AUTO_DETECT_CODE = "auto"

AUTO_DETECT = Language(
    code=AUTO_DETECT_CODE,
    name="Auto-detect",
    native_name="Detect automatically",
    aliases=("auto-detect", "autodetect", "detect", "automatic"),
)

# Curated list of widely used languages with standard ISO 639-1 / BCP-47 codes.
SUPPORTED_LANGUAGES: tuple[Language, ...] = (
    Language("en", "English", "English", aliases=("eng",)),
    Language("es", "Spanish", "Español", aliases=("spa", "espanol")),
    Language("fr", "French", "Français", aliases=("fra", "fre", "francais")),
    Language("de", "German", "Deutsch", aliases=("deu", "ger")),
    Language("it", "Italian", "Italiano", aliases=("ita",)),
    Language("pt", "Portuguese", "Português", aliases=("por", "portugues")),
    Language("ru", "Russian", "Русский", aliases=("rus",)),
    Language(
        "zh-CN",
        "Chinese (Simplified)",
        "简体中文",
        aliases=("zh", "zh-hans", "chinese", "simplified chinese", "zh_cn"),
    ),
    Language(
        "zh-TW",
        "Chinese (Traditional)",
        "繁體中文",
        aliases=("zh-hant", "traditional chinese", "zh_tw"),
    ),
    Language("ja", "Japanese", "日本語", aliases=("jpn", "jp")),
    Language("ko", "Korean", "한국어", aliases=("kor", "kr")),
    Language("ar", "Arabic", "العربية", rtl=True, aliases=("ara",)),
    Language("hi", "Hindi", "हिन्दी", aliases=("hin",)),
    Language("ur", "Urdu", "اردو", rtl=True, aliases=("urd",)),
    Language("bn", "Bengali", "বাংলা", aliases=("ben", "bangla")),
    Language("tr", "Turkish", "Türkçe", aliases=("tur",)),
    Language("nl", "Dutch", "Nederlands", aliases=("nld", "dut")),
    Language("pl", "Polish", "Polski", aliases=("pol",)),
    Language("uk", "Ukrainian", "Українська", aliases=("ukr",)),
    Language("vi", "Vietnamese", "Tiếng Việt", aliases=("vie",)),
    Language("th", "Thai", "ไทย", aliases=("tha",)),
    Language("id", "Indonesian", "Bahasa Indonesia", aliases=("ind",)),
    Language("sv", "Swedish", "Svenska", aliases=("swe",)),
    Language("el", "Greek", "Ελληνικά", aliases=("ell", "gre")),
    Language("fa", "Persian", "فارسی", rtl=True, aliases=("fas", "per", "farsi")),
)

_BY_CODE: dict[str, Language] = {lang.code.lower(): lang for lang in SUPPORTED_LANGUAGES}
_LOOKUP_INDEX: dict[str, Language] = {}

for _lang in SUPPORTED_LANGUAGES:
    _LOOKUP_INDEX[_lang.code.lower()] = _lang
    _LOOKUP_INDEX[_lang.name.lower()] = _lang
    if _lang.native_name:
        _LOOKUP_INDEX[_lang.native_name.lower()] = _lang
    for _alias in _lang.aliases:
        _LOOKUP_INDEX[_alias.lower()] = _lang

_AUTO_KEYS: set[str] = {
    AUTO_DETECT.code.lower(),
    AUTO_DETECT.name.lower(),
    *(alias.lower() for alias in AUTO_DETECT.aliases),
}


def get_supported_languages() -> list[Language]:
    """Return all curated target/source languages (excluding Auto-detect)."""
    return list(SUPPORTED_LANGUAGES)


def get_source_languages(include_auto: bool = True) -> list[Language]:
    """Return languages valid for source selection, with Auto-detect first by default."""
    if include_auto:
        return [AUTO_DETECT, *SUPPORTED_LANGUAGES]
    return list(SUPPORTED_LANGUAGES)


def get_target_languages() -> list[Language]:
    """Return languages valid for target selection."""
    return list(SUPPORTED_LANGUAGES)


def get_language_choices(include_auto: bool = False) -> list[tuple[str, str]]:
    """Return `(display_name, code)` tuples suitable for UI selectors."""
    languages = get_source_languages(include_auto=include_auto)
    return [(lang.name, lang.code) for lang in languages]


def is_auto_detect(identifier: str | None) -> bool:
    """Return True if the given language identifier refers to Auto-detect."""
    if not isinstance(identifier, str):
        return False
    return identifier.strip().lower() in _AUTO_KEYS


def resolve_language(identifier: str | None, *, allow_auto: bool = False) -> Language | None:
    """Resolve a language code, display name, or alias into a `Language` object.

    Returns `None` if the identifier is empty or not in the curated catalog.
    """
    if not isinstance(identifier, str):
        return None
    normalized = identifier.strip().lower()
    if not normalized:
        return None
    if normalized in _AUTO_KEYS:
        return AUTO_DETECT if allow_auto else None
    if normalized in _BY_CODE:
        return _BY_CODE[normalized]
    return _LOOKUP_INDEX.get(normalized)


def format_language_name(code: str | None) -> str:
    """Return a clean human-readable name for a language code or fallback gracefully."""
    if not isinstance(code, str) or not code.strip():
        return "Unknown"
    if is_auto_detect(code):
        return AUTO_DETECT.name
    lang = resolve_language(code, allow_auto=False)
    if lang is not None:
        return lang.name
    # Handle regional subtags like "en-US" or "es-419" if returned by auto-detection.
    base_code = code.split("-", 1)[0].split("_", 1)[0]
    base_lang = resolve_language(base_code, allow_auto=False)
    if base_lang is not None:
        return f"{base_lang.name} ({code})"
    return code
