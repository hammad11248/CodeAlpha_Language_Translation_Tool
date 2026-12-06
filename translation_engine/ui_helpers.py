"""Streamlit-friendly UI and session-state helpers for translation, clipboard, TTS, and history."""

from __future__ import annotations

from collections.abc import MutableMapping
import html
import json
from typing import Any

from .clipboard import ClipboardResult, copy_to_clipboard
from .engine import TranslationService
from .history import TranslationHistory, TranslationHistoryEntry
from .languages import AUTO_DETECT_CODE, format_language_name, is_auto_detect, resolve_language
from .models import TranslationConfig, TranslationErrorCode, TranslationResult
from .tts import TTSResult, TextToSpeechService, is_tts_supported

HISTORY_STATE_KEY = "translation_history"
SOURCE_TEXT_KEY = "translator_source_text"
SOURCE_LANG_KEY = "translator_source_lang"
TARGET_LANG_KEY = "translator_target_lang"
LAST_RESULT_KEY = "translator_last_result"
CLIPBOARD_RESULT_KEY = "translator_clipboard_result"
TTS_CACHE_KEY = "translator_tts_cache"
STATUS_NOTICE_KEY = "translator_status_notice"
STATUS_NOTICE_LEVEL_KEY = "translator_status_notice_level"

PROVIDER_KEY = "translator_provider"
API_KEY_INPUT_KEY = "translator_api_key"
API_URL_INPUT_KEY = "translator_api_url"
MAX_CHARS_KEY = "translator_max_chars"
TIMEOUT_KEY = "translator_timeout_seconds"

SAMPLE_PHRASES: tuple[tuple[str, str, str, str], ...] = (
    (
        "Greeting (English → Spanish)",
        "Hello! Could you help me find the nearest train station?",
        "en",
        "es",
    ),
    (
        "Auto-detect (French → English)",
        "Bonjour ! Où se trouve la gare, s'il vous plaît ?",
        "auto",
        "en",
    ),
    (
        "Auto-detect (German → English)",
        "Das ist eine großartige Idee für unser nächstes Projekt.",
        "auto",
        "en",
    ),
    (
        "RTL output (English → Arabic)",
        "Welcome! Wishing you a peaceful and productive day.",
        "en",
        "ar",
    ),
    (
        "Auto-detect (Japanese → English)",
        "今日はいい天気ですね。お元気ですか？",
        "auto",
        "en",
    ),
)

LANGUAGE_PAIR_PRESETS: tuple[tuple[str, str, str], ...] = (
    ("Auto-detect → English", "auto", "en"),
    ("English → Spanish", "en", "es"),
    ("English → French", "en", "fr"),
    ("English → Arabic (RTL)", "en", "ar"),
    ("English → Japanese", "en", "ja"),
)

PROVIDER_OPTIONS: tuple[tuple[str, str, bool], ...] = (
    ("google_free", "Google Translate (free)", False),
    ("libretranslate", "LibreTranslate", False),
    ("mymemory", "MyMemory", False),
    ("deepl", "DeepL (API key)", True),
    ("google_cloud", "Google Cloud Translation (API key)", True),
)

PROVIDER_LABELS: dict[str, str] = {code: label for code, label, _ in PROVIDER_OPTIONS}
PROVIDER_REQUIRES_KEY: dict[str, bool] = {code: req for code, _, req in PROVIDER_OPTIONS}


def init_translator_state(
    state: MutableMapping[str, Any],
    *,
    default_source: str = AUTO_DETECT_CODE,
    default_target: str = "es",
    max_history: int = 20,
) -> None:
    """Initialize required keys in `st.session_state` (or any dict-like state)."""
    if HISTORY_STATE_KEY not in state or not isinstance(state[HISTORY_STATE_KEY], TranslationHistory):
        state[HISTORY_STATE_KEY] = TranslationHistory(max_entries=max_history)
    state.setdefault(SOURCE_TEXT_KEY, "")
    state.setdefault(SOURCE_LANG_KEY, default_source)
    state.setdefault(TARGET_LANG_KEY, default_target)
    state.setdefault(LAST_RESULT_KEY, None)
    state.setdefault(CLIPBOARD_RESULT_KEY, None)
    state.setdefault(TTS_CACHE_KEY, {})
    state.setdefault(STATUS_NOTICE_KEY, None)
    state.setdefault(STATUS_NOTICE_LEVEL_KEY, "info")
    state.setdefault(PROVIDER_KEY, "google_free")
    state.setdefault(API_KEY_INPUT_KEY, "")
    state.setdefault(API_URL_INPUT_KEY, "")
    state.setdefault(MAX_CHARS_KEY, 5000)
    state.setdefault(TIMEOUT_KEY, 10.0)


def build_config_from_state(state: MutableMapping[str, Any]) -> TranslationConfig:
    """Build a `TranslationConfig` from current UI session state settings."""
    init_translator_state(state)
    api_key = str(state.get(API_KEY_INPUT_KEY, "") or "").strip() or None
    api_url = str(state.get(API_URL_INPUT_KEY, "") or "").strip() or None
    max_chars = int(state.get(MAX_CHARS_KEY, 5000) or 5000)
    timeout = float(state.get(TIMEOUT_KEY, 10.0) or 10.0)
    return TranslationConfig(
        provider=str(state.get(PROVIDER_KEY, "google_free") or "google_free"),
        api_key=api_key,
        api_url=api_url,
        max_chars=max_chars,
        timeout_seconds=timeout,
    )


def get_session_history(
    state: MutableMapping[str, Any],
    *,
    max_history: int = 20,
) -> TranslationHistory:
    """Return the `TranslationHistory` stored in session state, initializing if needed."""
    init_translator_state(state, max_history=max_history)
    return state[HISTORY_STATE_KEY]


def set_status_notice(
    state: MutableMapping[str, Any],
    message: str | None,
    level: str = "info",
) -> None:
    """Set a transient UI status notice (`info`, `success`, `warning`, or `error`)."""
    state[STATUS_NOTICE_KEY] = message
    state[STATUS_NOTICE_LEVEL_KEY] = level


def record_translation_in_state(
    state: MutableMapping[str, Any],
    result: TranslationResult,
    *,
    max_history: int = 20,
) -> TranslationHistoryEntry | None:
    """Store `last_result` and append successful translations to session history."""
    init_translator_state(state, max_history=max_history)
    state[LAST_RESULT_KEY] = result
    state[CLIPBOARD_RESULT_KEY] = None
    history: TranslationHistory = state[HISTORY_STATE_KEY]
    return history.add_result(result)


def apply_sample_phrase_to_state(
    state: MutableMapping[str, Any],
    text: str,
    source_lang: str,
    target_lang: str,
) -> None:
    """Populate a sample phrase and language pair into session state."""
    init_translator_state(state)
    state[SOURCE_TEXT_KEY] = text
    state[SOURCE_LANG_KEY] = source_lang
    state[TARGET_LANG_KEY] = target_lang
    state[LAST_RESULT_KEY] = None
    state[CLIPBOARD_RESULT_KEY] = None
    src_name = format_language_name(source_lang)
    tgt_name = format_language_name(target_lang)
    set_status_notice(
        state,
        f"Loaded sample phrase ({src_name} → {tgt_name}). Select Translate to see the result.",
        "info",
    )


def apply_language_preset_to_state(
    state: MutableMapping[str, Any],
    source_lang: str,
    target_lang: str,
) -> None:
    """Apply a popular source/target language pair preset cleanly."""
    init_translator_state(state)
    state[SOURCE_LANG_KEY] = source_lang
    state[TARGET_LANG_KEY] = target_lang
    src_name = format_language_name(source_lang)
    tgt_name = format_language_name(target_lang)
    set_status_notice(state, f"Language pair set to {src_name} → {tgt_name}.", "info")


def clear_translator_inputs_in_state(state: MutableMapping[str, Any]) -> None:
    """Clear active source text and translation output without erasing history."""
    init_translator_state(state)
    state[SOURCE_TEXT_KEY] = ""
    state[LAST_RESULT_KEY] = None
    state[CLIPBOARD_RESULT_KEY] = None
    set_status_notice(state, "Cleared input text and translation output.", "info")


def swap_languages_in_state(state: MutableMapping[str, Any]) -> bool:
    """Swap source and target languages, handling Auto-detect safely."""
    init_translator_state(state)
    current_src = str(state.get(SOURCE_LANG_KEY, AUTO_DETECT_CODE))
    current_tgt = str(state.get(TARGET_LANG_KEY, "es"))
    last_res: TranslationResult | None = state.get(LAST_RESULT_KEY)
    detected = last_res.detected_source_language if last_res and last_res.success else None

    if is_auto_detect(current_src) and not detected:
        set_status_notice(
            state,
            "Translate text first or choose a specific source language before swapping from Auto-detect.",
            "warning",
        )
        return False

    new_src, new_tgt = TranslationService.swap_languages(
        current_src,
        current_tgt,
        detected_source_lang=detected,
    )
    state[SOURCE_LANG_KEY] = new_src
    state[TARGET_LANG_KEY] = new_tgt
    if last_res and last_res.success and last_res.translated_text:
        state[SOURCE_TEXT_KEY] = last_res.translated_text
        state[LAST_RESULT_KEY] = None
    state[CLIPBOARD_RESULT_KEY] = None
    set_status_notice(
        state,
        f"Swapped languages to {format_language_name(new_src)} → {format_language_name(new_tgt)}.",
        "info",
    )
    return True


def reload_history_entry_into_state(
    state: MutableMapping[str, Any],
    entry_id: str,
) -> bool:
    """Reload a history entry back into active translator state fields."""
    history = get_session_history(state)
    entry = history.get_entry(entry_id)
    if entry is None:
        return False

    state[SOURCE_TEXT_KEY] = entry.source_text
    state[SOURCE_LANG_KEY] = entry.source_language
    state[TARGET_LANG_KEY] = entry.target_language
    state[LAST_RESULT_KEY] = TranslationResult(
        success=True,
        translated_text=entry.translated_text,
        source_text=entry.source_text,
        source_language=entry.source_language,
        target_language=entry.target_language,
        source_language_name=entry.source_language_name,
        target_language_name=entry.target_language_name,
        detected_source_language=entry.detected_source_language,
        detected_source_name=entry.detected_source_name,
        provider=entry.provider,
        status_message=f"Reloaded translation ({entry.language_pair_label}).",
        char_count=len(entry.source_text),
        was_auto_detected=entry.was_auto_detected,
    )
    state[CLIPBOARD_RESULT_KEY] = None
    set_status_notice(state, f"Reloaded translation ({entry.language_pair_label}).", "info")
    return True


def clear_history_in_state(state: MutableMapping[str, Any]) -> int:
    """Clear all recorded session translations and return the removed count."""
    history = get_session_history(state)
    cleared = history.clear()
    if cleared:
        set_status_notice(
            state,
            f"Cleared {cleared} history item{'s' if cleared != 1 else ''}.",
            "info",
        )
    else:
        set_status_notice(state, "Translation history is already empty.", "info")
    return cleared


def get_character_count_status(text: str, max_chars: int) -> tuple[int, float, str, str]:
    """Return `(count, ratio, level, label)` for live character-count visibility."""
    count = len(text or "")
    limit = max(1, max_chars)
    ratio = count / limit
    if count > limit:
        level = "error"
    elif ratio >= 0.85:
        level = "warning"
    else:
        level = "normal"
    label = f"{count:,} / {limit:,} characters"
    return count, ratio, level, label


def get_text_direction(language_code: str | None) -> str:
    """Return `'rtl'` for right-to-left languages (e.g., Arabic, Urdu, Persian), else `'ltr'`."""
    lang = resolve_language(language_code, allow_auto=False)
    if lang is not None and lang.rtl:
        return "rtl"
    return "ltr"


def build_translated_output_html(text: str, target_language_code: str | None) -> str:
    """Render translated text safely with explicit `dir='rtl'` or `dir='ltr'` support."""
    direction = get_text_direction(target_language_code)
    align = "right" if direction == "rtl" else "left"
    escaped = html.escape(text)
    return (
        f'<div dir="{direction}" class="translated-output-box" '
        f'style="direction: {direction}; text-align: {align}; unicode-bidi: plaintext; '
        f'white-space: pre-wrap; word-wrap: break-word; padding: 14px 16px; '
        f'min-height: 170px; border-radius: 8px; border: 1px solid rgba(128, 128, 128, 0.35); '
        f'background: rgba(128, 128, 128, 0.06); font-size: 1rem; line-height: 1.55;">'
        f"{escaped}</div>"
    )


def build_detected_language_badge_html(detected_name: str) -> str:
    """Render a high-visibility pill badge when source language was auto-detected."""
    safe_name = html.escape(detected_name)
    return (
        '<span style="display: inline-block; padding: 3px 10px; border-radius: 999px; '
        'font-size: 0.82rem; font-weight: 600; '
        'background: rgba(31, 119, 180, 0.14); border: 1px solid rgba(31, 119, 180, 0.35);">'
        f"Detected source: {safe_name}</span>"
    )


def build_browser_clipboard_html(
    text: str,
    *,
    button_label: str = "Copy to clipboard",
    element_id: str = "copy_btn",
) -> str:
    """Build a self-contained HTML snippet for browser clipboard copy with inline fallback."""
    safe_label = html.escape(button_label)
    safe_id = html.escape(element_id)
    safe_text_html = html.escape(text)
    js_id = json.dumps(element_id)
    return f"""
    <div style="font-family: sans-serif; display: flex; flex-direction: column; gap: 6px;">
      <div style="display: flex; align-items: center; gap: 10px;">
        <button id="{safe_id}" type="button"
          style="padding: 6px 12px; border-radius: 6px; border: 1px solid #d0d7de;
                 background: #f6f8fa; cursor: pointer; font-size: 13px; font-weight: 500;">
          {safe_label}
        </button>
        <span id="{safe_id}_status" style="font-size: 13px; color: #57606a;"></span>
      </div>
      <div id="{safe_id}_fallback" style="display: none;">
        <textarea id="{safe_id}_textarea" readonly rows="3"
          style="width: 100%; box-sizing: border-box; font-family: inherit; font-size: 13px;
                 padding: 6px; border-radius: 6px; border: 1px solid #d0d7de;"
          onclick="this.select();">{safe_text_html}</textarea>
      </div>
    </div>
    <script>
      (function() {{
        const baseId = {js_id};
        const btn = document.getElementById(baseId);
        const status = document.getElementById(baseId + "_status");
        const fallback = document.getElementById(baseId + "_fallback");
        const textarea = document.getElementById(baseId + "_textarea");
        if (!btn || !textarea) return;
        btn.addEventListener("click", async function() {{
          try {{
            if (navigator.clipboard && navigator.clipboard.writeText) {{
              await navigator.clipboard.writeText(textarea.value);
              status.textContent = "Copied to clipboard.";
              status.style.color = "#1a7f37";
              fallback.style.display = "none";
              return;
            }}
          }} catch (err) {{
            // Fall through to manual copy box.
          }}
          status.textContent = "Clipboard access restricted — select and copy below.";
          status.style.color = "#9a6700";
          fallback.style.display = "block";
        }});
      }})();
    </script>
    """


def classify_result_alert_level(result: TranslationResult) -> str:
    """Map `TranslationResult` outcome to `'success'`, `'warning'`, or `'error'`."""
    if result.success:
        return "success"
    warning_codes = {
        TranslationErrorCode.EMPTY_INPUT,
        TranslationErrorCode.INPUT_TOO_LONG,
        TranslationErrorCode.UNSUPPORTED_SOURCE_LANGUAGE,
        TranslationErrorCode.UNSUPPORTED_TARGET_LANGUAGE,
        TranslationErrorCode.UNSUPPORTED_LANGUAGE_PAIR,
    }
    if result.error_code in warning_codes:
        return "warning"
    return "error"


def render_copy_controls(
    text: str,
    *,
    key_prefix: str = "copy",
) -> None:
    """Render Streamlit clipboard copy controls with a fallback copy box."""
    import streamlit as st

    init_translator_state(st.session_state)
    if not text or not text.strip():
        st.caption("Translate text to enable copying.")
        return

    col1, col2 = st.columns([3, 2])
    with col1:
        clipboard_html = build_browser_clipboard_html(
            text,
            element_id=f"{key_prefix}_browser_btn",
        )
        if hasattr(st, "iframe"):
            st.iframe(clipboard_html, height=95)
        else:
            import streamlit.components.v1 as components

            components.html(clipboard_html, height=95)
    with col2:
        if st.button("System copy / copy box", key=f"{key_prefix}_sys_btn", use_container_width=True):
            res: ClipboardResult = copy_to_clipboard(text)
            st.session_state[CLIPBOARD_RESULT_KEY] = res

    clip_res: ClipboardResult | None = st.session_state.get(CLIPBOARD_RESULT_KEY)
    if clip_res is not None:
        if clip_res.success:
            st.success(clip_res.status_message)
        elif clip_res.fallback_needed:
            st.warning(clip_res.status_message)
            st.code(clip_res.text, language=None)
        else:
            st.info(clip_res.status_message)


def render_tts_controls(
    text: str,
    target_language: str,
    tts_service: TextToSpeechService,
    *,
    key_prefix: str = "tts",
) -> None:
    """Render optional TTS playback controls with graceful unsupported/offline feedback."""
    import streamlit as st

    init_translator_state(st.session_state)
    if not text or not text.strip():
        return

    supported = is_tts_supported(target_language)
    cache: dict[tuple[str, str], TTSResult] = st.session_state[TTS_CACHE_KEY]
    cache_key = (text.strip(), target_language)

    if not supported:
        st.caption("Audio playback is unavailable for the selected target language.")
        return

    if st.button("Listen (audio playback)", key=f"{key_prefix}_play_btn"):
        if cache_key not in cache:
            cache[cache_key] = tts_service.synthesize(text=text, language_code=target_language)

    tts_res = cache.get(cache_key)
    if tts_res is not None:
        if tts_res.success and tts_res.audio_bytes:
            st.audio(tts_res.audio_bytes, format=tts_res.mime_type)
            st.caption(tts_res.status_message)
        else:
            st.warning(tts_res.status_message)


def render_history_panel(state: MutableMapping[str, Any] | None = None) -> None:
    """Render the session translation history list with reload and clear controls."""
    import streamlit as st

    target_state = st.session_state if state is None else state
    history = get_session_history(target_state)

    header_col, clear_col = st.columns([4, 1])
    with header_col:
        st.subheader(f"Recent translations ({len(history)}/{history.max_entries})")
    with clear_col:
        st.button(
            "Clear history",
            key="history_clear_btn",
            disabled=history.is_empty,
            use_container_width=True,
            on_click=clear_history_in_state,
            args=(target_state,),
        )

    if history.is_empty:
        st.caption("Your recent translations in this session will appear here.")
        return

    for entry in history.entries:
        direction = get_text_direction(entry.target_language)
        with st.container(border=True):
            meta_col, btn_col = st.columns([4, 1])
            with meta_col:
                st.markdown(f"**{entry.language_pair_label}** · `{entry.formatted_time}`")
                st.caption(f"Source: {entry.preview_text(70)}")
                if direction == "rtl":
                    st.markdown(
                        f'<div dir="rtl" style="direction: rtl; text-align: right;">{html.escape(entry.translated_text)}</div>',
                        unsafe_allow_html=True,
                    )
                else:
                    st.write(entry.translated_text)
            with btn_col:
                st.button(
                    "Reload",
                    key=f"reload_{entry.id}",
                    use_container_width=True,
                    on_click=reload_history_entry_into_state,
                    args=(target_state, entry.id),
                )
                if st.button("Delete", key=f"delete_{entry.id}", use_container_width=True):
                    history.remove_entry(entry.id)
                    st.rerun()
