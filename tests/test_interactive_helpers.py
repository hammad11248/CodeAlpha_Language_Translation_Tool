"""Unit tests for clipboard, TTS, session history, and UI state helpers."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import unittest
from unittest.mock import MagicMock

import requests

from translation_engine import (
    TextToSpeechService,
    TTSErrorCode,
    TranslationErrorCode,
    TranslationHistory,
    TranslationResult,
    copy_to_clipboard,
    is_tts_supported,
)
from translation_engine.ui_helpers import (
    LAST_RESULT_KEY,
    SOURCE_LANG_KEY,
    SOURCE_TEXT_KEY,
    TARGET_LANG_KEY,
    build_browser_clipboard_html,
    clear_history_in_state,
    get_session_history,
    record_translation_in_state,
    reload_history_entry_into_state,
)


def _sample_result(
    source_text: str = "Bonjour",
    translated_text: str = "Hello",
    source_lang: str = "auto",
    target_lang: str = "en",
    source_name: str = "Auto-detect",
    target_name: str = "English",
    detected_code: str | None = "fr",
    detected_name: str | None = "French",
    success: bool = True,
) -> TranslationResult:
    return TranslationResult(
        success=success,
        translated_text=translated_text if success else "",
        source_text=source_text,
        source_language=source_lang,
        target_language=target_lang,
        source_language_name=source_name,
        target_language_name=target_name,
        detected_source_language=detected_code,
        detected_source_name=detected_name,
        provider="google_free",
        status_message="Translated." if success else "Failed.",
        error_code=None if success else TranslationErrorCode.NETWORK_ERROR,
        char_count=len(source_text),
        was_auto_detected=bool(source_lang == "auto" and detected_code),
    )


class ClipboardHelperTests(unittest.TestCase):
    def test_empty_text_rejected_cleanly(self) -> None:
        res = copy_to_clipboard("   ")
        self.assertFalse(res.success)
        self.assertFalse(res.fallback_needed)
        self.assertIn("Nothing to copy", res.status_message)

    def test_successful_backend_copy(self) -> None:
        captured: list[str] = []
        res = copy_to_clipboard("Hola mundo", backend=captured.append)
        self.assertTrue(res.success)
        self.assertFalse(res.fallback_needed)
        self.assertEqual(captured, ["Hola mundo"])
        self.assertIn("Copied", res.status_message)

    def test_restricted_clipboard_returns_fallback_without_raising(self) -> None:
        def broken_backend(_: str) -> None:
            raise RuntimeError("No clipboard access")

        res = copy_to_clipboard("Hola mundo", backend=broken_backend)
        self.assertFalse(res.success)
        self.assertTrue(res.fallback_needed)
        self.assertEqual(res.text, "Hola mundo")
        self.assertIn("copy box", res.status_message.lower())

    def test_browser_clipboard_html_escapes_and_includes_fallback(self) -> None:
        snippet = build_browser_clipboard_html('Hello "</script><script>alert(1)')
        self.assertIn("navigator.clipboard", snippet)
        self.assertIn("fallback", snippet)
        self.assertNotIn('</script><script>alert(1)', snippet)


class TTSHelperTests(unittest.TestCase):
    def test_tts_language_support_check(self) -> None:
        self.assertTrue(is_tts_supported("es"))
        self.assertTrue(is_tts_supported("zh-CN"))
        self.assertFalse(is_tts_supported("auto"))
        self.assertFalse(is_tts_supported("fa"))
        self.assertFalse(is_tts_supported("xx"))

    def test_empty_and_unsupported_language_never_raise(self) -> None:
        session = MagicMock(spec=requests.Session)
        tts = TextToSpeechService(provider="google_tts", session=session)

        empty = tts.synthesize("   ", "es")
        self.assertFalse(empty.success)
        self.assertEqual(empty.error_code, TTSErrorCode.EMPTY_INPUT)

        unsupported = tts.synthesize("سلام", "fa")
        self.assertFalse(unsupported.success)
        self.assertEqual(unsupported.error_code, TTSErrorCode.UNSUPPORTED_LANGUAGE)
        self.assertIn("not supported", unsupported.status_message.lower())
        session.request.assert_not_called()

    def test_too_long_input_for_tts(self) -> None:
        tts = TextToSpeechService(provider="google_tts", max_chars=10, session=MagicMock(spec=requests.Session))
        res = tts.synthesize("This is longer than ten chars", "en")
        self.assertFalse(res.success)
        self.assertEqual(res.error_code, TTSErrorCode.INPUT_TOO_LONG)

    def test_tts_http_success_returns_audio_bytes(self) -> None:
        session = MagicMock(spec=requests.Session)
        resp = MagicMock(spec=requests.Response)
        resp.status_code = 200
        resp.content = b"ID3-fake-mp3-bytes"
        resp.headers = {"Content-Type": "audio/mpeg"}
        session.request.return_value = resp

        tts = TextToSpeechService(provider="google_tts", session=session)
        res = tts.synthesize("Hola", "es")

        self.assertTrue(res.success)
        self.assertEqual(res.audio_bytes, b"ID3-fake-mp3-bytes")
        self.assertEqual(res.mime_type, "audio/mpeg")
        self.assertEqual(res.language_name, "Spanish")

    def test_tts_offline_timeout_rate_limit_and_broken_synthesizer(self) -> None:
        session = MagicMock(spec=requests.Session)
        tts = TextToSpeechService(provider="google_tts", session=session)

        session.request.side_effect = requests.ConnectionError("offline")
        offline = tts.synthesize("Hola", "es")
        self.assertFalse(offline.success)
        self.assertEqual(offline.error_code, TTSErrorCode.NETWORK_ERROR)
        self.assertIn("offline", offline.status_message.lower())

        session.request.side_effect = requests.Timeout("timeout")
        timed_out = tts.synthesize("Hola", "es")
        self.assertFalse(timed_out.success)
        self.assertEqual(timed_out.error_code, TTSErrorCode.TIMEOUT)

        session.request.side_effect = None
        resp_429 = MagicMock(spec=requests.Response, status_code=429, content=b"", headers={})
        session.request.return_value = resp_429
        limited = tts.synthesize("Hola", "es")
        self.assertFalse(limited.success)
        self.assertEqual(limited.error_code, TTSErrorCode.RATE_LIMITED)

        def failing_synth(_: str, __: str) -> bytes:
            raise OSError("audio device missing")

        custom_tts = TextToSpeechService(synthesizer=failing_synth)
        broken = custom_tts.synthesize("Hola", "es")
        self.assertFalse(broken.success)
        self.assertEqual(broken.error_code, TTSErrorCode.SYNTHESIS_FAILED)


class TranslationHistoryTests(unittest.TestCase):
    def test_history_records_bounds_and_ignores_failures(self) -> None:
        history = TranslationHistory(max_entries=3)
        self.assertIsNone(history.add_result(_sample_result(success=False)))
        self.assertTrue(history.is_empty)

        base = datetime(2026, 12, 6, 10, 0, tzinfo=timezone.utc)
        for idx in range(5):
            history.add_result(
                _sample_result(source_text=f"Text {idx}", translated_text=f"Trans {idx}"),
                timestamp=base + timedelta(minutes=idx),
            )

        self.assertEqual(len(history), 3)
        self.assertEqual([e.source_text for e in history.entries], ["Text 4", "Text 3", "Text 2"])
        self.assertEqual(history.entries[0].language_pair_label, "French (auto) → English")

    def test_deduplicate_consecutive_and_serialization_roundtrip(self) -> None:
        history = TranslationHistory(max_entries=15)
        e1 = history.add_result(_sample_result(source_text="Hola", translated_text="Hello"))
        e2 = history.add_result(_sample_result(source_text="Hola", translated_text="Hello"))
        self.assertIsNotNone(e1)
        self.assertIsNotNone(e2)
        self.assertEqual(len(history), 1)
        self.assertEqual(e1.id, e2.id)

        restored = TranslationHistory.from_list(history.to_list(), max_entries=15)
        self.assertEqual(len(restored), 1)
        self.assertEqual(restored.entries[0].translated_text, "Hello")

    def test_ui_state_reload_and_clear(self) -> None:
        state: dict[str, object] = {}
        entry = record_translation_in_state(
            state,
            _sample_result(
                source_text="Guten Tag",
                translated_text="Good day",
                source_lang="de",
                target_lang="en",
                source_name="German",
                target_name="English",
                detected_code=None,
                detected_name=None,
            ),
        )
        self.assertIsNotNone(entry)
        assert entry is not None

        # Simulate user typing something else
        state[SOURCE_TEXT_KEY] = "Something else"
        state[SOURCE_LANG_KEY] = "auto"
        state[TARGET_LANG_KEY] = "fr"

        ok = reload_history_entry_into_state(state, entry.id)
        self.assertTrue(ok)
        self.assertEqual(state[SOURCE_TEXT_KEY], "Guten Tag")
        self.assertEqual(state[SOURCE_LANG_KEY], "de")
        self.assertEqual(state[TARGET_LANG_KEY], "en")
        self.assertEqual(state[LAST_RESULT_KEY].translated_text, "Good day")

        cleared = clear_history_in_state(state)
        self.assertEqual(cleared, 1)
        self.assertTrue(get_session_history(state).is_empty)


if __name__ == "__main__":
    unittest.main()
