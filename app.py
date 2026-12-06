"""Streamlit UI for the Language Translation Tool."""

from __future__ import annotations

import streamlit as st

from translation_engine import (
    AUTO_DETECT_CODE,
    TextToSpeechService,
    TranslationService,
    format_language_name,
    get_source_languages,
    get_target_languages,
)
from translation_engine.ui_helpers import (
    API_KEY_INPUT_KEY,
    API_URL_INPUT_KEY,
    LANGUAGE_PAIR_PRESETS,
    LAST_RESULT_KEY,
    MAX_CHARS_KEY,
    PROVIDER_KEY,
    PROVIDER_LABELS,
    PROVIDER_OPTIONS,
    PROVIDER_REQUIRES_KEY,
    SAMPLE_PHRASES,
    SOURCE_LANG_KEY,
    SOURCE_TEXT_KEY,
    STATUS_NOTICE_KEY,
    STATUS_NOTICE_LEVEL_KEY,
    TARGET_LANG_KEY,
    TIMEOUT_KEY,
    apply_language_preset_to_state,
    apply_sample_phrase_to_state,
    build_config_from_state,
    build_detected_language_badge_html,
    build_translated_output_html,
    classify_result_alert_level,
    clear_translator_inputs_in_state,
    get_character_count_status,
    get_text_direction,
    init_translator_state,
    record_translation_in_state,
    render_copy_controls,
    render_history_panel,
    render_tts_controls,
    swap_languages_in_state,
)


def _render_sidebar_settings() -> None:
    """Render optional provider and advanced engine settings in the sidebar."""
    with st.sidebar:
        st.header("Provider & settings")
        st.caption("Configure the translation backend, credentials, and limits.")

        provider_codes = [code for code, _, _ in PROVIDER_OPTIONS]
        st.selectbox(
            "Translation provider",
            options=provider_codes,
            format_func=lambda c: PROVIDER_LABELS[c],
            key=PROVIDER_KEY,
        )

        active_provider = st.session_state[PROVIDER_KEY]
        requires_key = PROVIDER_REQUIRES_KEY.get(active_provider, False)
        if requires_key:
            st.text_input(
                "API key",
                key=API_KEY_INPUT_KEY,
                type="password",
                placeholder="Enter provider API key or set env var",
                help="Required for this provider unless set in your environment variables.",
            )
        elif active_provider == "libretranslate":
            st.text_input(
                "API key (optional)",
                key=API_KEY_INPUT_KEY,
                type="password",
                placeholder="Optional for self-hosted instances",
            )

        with st.expander("Advanced settings", expanded=False):
            st.text_input(
                "Custom endpoint URL (optional)",
                key=API_URL_INPUT_KEY,
                placeholder="Leave blank to use provider default",
            )
            st.number_input(
                "Max input characters",
                min_value=50,
                max_value=20000,
                step=250,
                key=MAX_CHARS_KEY,
            )
            st.number_input(
                "Request timeout (seconds)",
                min_value=2.0,
                max_value=60.0,
                step=1.0,
                key=TIMEOUT_KEY,
            )


def _render_quick_try_bar() -> None:
    """Render clickable language-pair presets and quick-try sample phrases."""
    st.markdown("**Popular language pairs**")
    preset_cols = st.columns(len(LANGUAGE_PAIR_PRESETS))
    for col, (label, src, tgt) in zip(preset_cols, LANGUAGE_PAIR_PRESETS):
        with col:
            st.button(
                label,
                key=f"preset_{src}_{tgt}",
                use_container_width=True,
                on_click=apply_language_preset_to_state,
                args=(st.session_state, src, tgt),
            )

    with st.expander("Quick-try sample phrases", expanded=False):
        st.caption("Select a sample phrase to populate the input and language pair in one click.")
        sample_cols = st.columns(len(SAMPLE_PHRASES))
        for idx, (col, (label, phrase, src, tgt)) in enumerate(zip(sample_cols, SAMPLE_PHRASES)):
            with col:
                st.button(
                    label,
                    key=f"sample_phrase_{idx}",
                    use_container_width=True,
                    on_click=apply_sample_phrase_to_state,
                    args=(st.session_state, phrase, src, tgt),
                )


def main() -> None:
    st.set_page_config(page_title="Language translation tool", page_icon="🌐", layout="wide")
    init_translator_state(st.session_state, default_source=AUTO_DETECT_CODE, default_target="es")

    _render_sidebar_settings()
    config = build_config_from_state(st.session_state)

    source_langs = get_source_languages(include_auto=True)
    target_langs = get_target_languages()
    source_codes = [lang.code for lang in source_langs]
    target_codes = [lang.code for lang in target_langs]
    source_labels = {lang.code: lang.display_label for lang in source_langs}
    target_labels = {lang.code: lang.display_label for lang in target_langs}

    if st.session_state[SOURCE_LANG_KEY] not in source_codes:
        st.session_state[SOURCE_LANG_KEY] = AUTO_DETECT_CODE
    if st.session_state[TARGET_LANG_KEY] not in target_codes:
        st.session_state[TARGET_LANG_KEY] = "es"

    st.title("Language translation tool")
    provider_label = PROVIDER_LABELS.get(config.provider, config.provider)
    active_src_name = format_language_name(st.session_state[SOURCE_LANG_KEY])
    active_tgt_name = format_language_name(st.session_state[TARGET_LANG_KEY])
    st.caption(
        f"Active provider: {provider_label} · "
        f"Language pair: {active_src_name} → {active_tgt_name} · "
        f"Limit: {config.max_chars:,} characters"
    )

    notice = st.session_state.pop(STATUS_NOTICE_KEY, None)
    notice_level = st.session_state.pop(STATUS_NOTICE_LEVEL_KEY, "info")
    if notice:
        if notice_level == "warning":
            st.warning(notice)
        elif notice_level == "error":
            st.error(notice)
        elif notice_level == "success":
            st.success(notice)
        else:
            st.info(notice)

    _render_quick_try_bar()
    st.divider()

    service = TranslationService(config=config)
    tts_service = TextToSpeechService(timeout_seconds=config.timeout_seconds)

    try:
        col_src, col_swap, col_tgt = st.columns([5, 2, 5])
        with col_src:
            st.selectbox(
                "Source language",
                options=source_codes,
                format_func=lambda c: source_labels[c],
                key=SOURCE_LANG_KEY,
            )
        with col_swap:
            st.write("")
            st.write("")
            st.button(
                "⇄ Swap languages",
                key="swap_languages_btn",
                help="Swap source and target languages (uses detected language when Auto-detect succeeded)",
                use_container_width=True,
                on_click=swap_languages_in_state,
                args=(st.session_state,),
            )
        with col_tgt:
            st.selectbox(
                "Target language",
                options=target_codes,
                format_func=lambda c: target_labels[c],
                key=TARGET_LANG_KEY,
            )

        input_col, output_col = st.columns(2, gap="large")
        with input_col:
            src_dir = get_text_direction(st.session_state[SOURCE_LANG_KEY])
            direction_hint = " (right-to-left)" if src_dir == "rtl" else ""
            st.subheader(f"Source text{direction_hint}")
            st.text_area(
                "Text to translate",
                key=SOURCE_TEXT_KEY,
                height=190,
                placeholder="Type or paste text here, or pick a quick-try sample above...",
                label_visibility="collapsed",
            )

            _, _, count_level, count_label = get_character_count_status(
                st.session_state[SOURCE_TEXT_KEY],
                config.max_chars,
            )
            if count_level == "error":
                st.error(f"Character limit exceeded: {count_label}")
            elif count_level == "warning":
                st.warning(f"Approaching limit: {count_label}")
            else:
                st.caption(count_label)

            btn_translate_col, btn_clear_col = st.columns([3, 1])
            with btn_translate_col:
                if st.button("Translate", key="translate_btn", type="primary", use_container_width=True):
                    result = service.translate(
                        text=st.session_state[SOURCE_TEXT_KEY],
                        source_lang=st.session_state[SOURCE_LANG_KEY],
                        target_lang=st.session_state[TARGET_LANG_KEY],
                    )
                    record_translation_in_state(st.session_state, result)
            with btn_clear_col:
                st.button(
                    "Clear text",
                    key="clear_text_btn",
                    use_container_width=True,
                    on_click=clear_translator_inputs_in_state,
                    args=(st.session_state,),
                )

        with output_col:
            tgt_dir = get_text_direction(st.session_state[TARGET_LANG_KEY])
            tgt_hint = " (RTL)" if tgt_dir == "rtl" else ""
            st.subheader(f"Translated output{tgt_hint}")

            last_res = st.session_state.get(LAST_RESULT_KEY)
            if last_res is None:
                st.markdown(
                    build_translated_output_html(
                        "Your translated text will appear here.",
                        st.session_state[TARGET_LANG_KEY],
                    ),
                    unsafe_allow_html=True,
                )
                st.caption("Select Translate when you are ready.")
            elif last_res.success:
                if last_res.was_auto_detected and last_res.detected_source_name:
                    st.markdown(
                        build_detected_language_badge_html(last_res.detected_source_name),
                        unsafe_allow_html=True,
                    )
                st.markdown(
                    build_translated_output_html(
                        last_res.translated_text,
                        last_res.target_language,
                    ),
                    unsafe_allow_html=True,
                )
                st.success(last_res.status_message)
                render_copy_controls(last_res.translated_text, key_prefix="main_copy")
                render_tts_controls(
                    last_res.translated_text,
                    last_res.target_language,
                    tts_service,
                    key_prefix="main_tts",
                )
            else:
                st.markdown(
                    build_translated_output_html("", st.session_state[TARGET_LANG_KEY]),
                    unsafe_allow_html=True,
                )
                alert_level = classify_result_alert_level(last_res)
                if alert_level == "warning":
                    st.warning(last_res.status_message)
                else:
                    st.error(last_res.status_message)

        st.divider()
        render_history_panel(st.session_state)
    finally:
        service.close()
        tts_service.close()


if __name__ == "__main__":
    main()
