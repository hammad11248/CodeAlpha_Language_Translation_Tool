"""End-to-end Streamlit UI flow tests using `streamlit.testing.v1.AppTest`."""

from __future__ import annotations

import json
import os
from pathlib import Path
import unittest
from unittest.mock import MagicMock, patch

import requests
from streamlit.testing.v1 import AppTest

APP_PATH = str(Path(__file__).resolve().parent.parent / "app.py")


def _mock_http_response(payload: object, status_code: int = 200) -> MagicMock:
    resp = MagicMock(spec=requests.Response)
    resp.status_code = status_code
    resp.json.return_value = payload
    resp.text = json.dumps(payload)
    return resp


class StreamlitUITests(unittest.TestCase):
    def test_initial_render_status_and_character_counter(self) -> None:
        at = AppTest.from_file(APP_PATH, default_timeout=10)
        at.run()

        self.assertFalse(at.exception)
        titles = [t.value for t in at.title]
        self.assertIn("Language translation tool", titles)

        captions = " ".join(c.value for c in at.caption)
        self.assertIn("Active provider: Google Translate (free)", captions)
        self.assertIn("0 / 5,000 characters", captions)

    def test_empty_input_shows_warning_without_crashing(self) -> None:
        at = AppTest.from_file(APP_PATH, default_timeout=10)
        at.run()

        at.button(key="translate_btn").click().run()
        self.assertFalse(at.exception)
        warnings = [w.value for w in at.warning]
        self.assertTrue(any("enter some text" in w.lower() for w in warnings))

    def test_sample_phrase_auto_detect_swap_clear_and_history_flows(self) -> None:
        at = AppTest.from_file(APP_PATH, default_timeout=10)
        at.run()

        # 1. Swapping from Auto-detect before translating shows a helpful warning
        at.button(key="swap_languages_btn").click().run()
        self.assertFalse(at.exception)
        self.assertTrue(
            any("before swapping from auto-detect" in w.value.lower() for w in at.warning)
        )

        # 2. Load quick-try French -> English sample phrase
        at.button(key="sample_phrase_1").click().run()
        self.assertFalse(at.exception)
        self.assertIn("Bonjour", at.session_state["translator_source_text"])
        self.assertEqual(at.session_state["translator_source_lang"], "auto")
        self.assertEqual(at.session_state["translator_target_lang"], "en")

        # 3. Translate with mocked HTTP response (auto-detected French)
        mock_resp = _mock_http_response(
            [[["Hello! Where is the train station, please?", "Bonjour !", None, None, 10]], None, "fr"]
        )
        with patch("requests.Session.request", return_value=mock_resp):
            at.button(key="translate_btn").click().run()

        self.assertFalse(at.exception)
        self.assertTrue(
            any("French (auto-detected)" in s.value for s in at.success)
        )
        markdown_text = " ".join(m.value for m in at.markdown)
        self.assertIn("Detected source: French", markdown_text)
        self.assertIn("Hello! Where is the train station, please?", markdown_text)
        self.assertEqual(len(at.session_state["translation_history"]), 1)

        # 4. Smart swap after Auto-detect turns (auto -> en, detected fr) into (en -> fr)
        at.button(key="swap_languages_btn").click().run()
        self.assertFalse(at.exception)
        self.assertEqual(at.session_state["translator_source_lang"], "en")
        self.assertEqual(at.session_state["translator_target_lang"], "fr")
        self.assertEqual(
            at.session_state["translator_source_text"],
            "Hello! Where is the train station, please?",
        )

        # 5. Clear text clears active input/output while preserving history
        at.button(key="clear_text_btn").click().run()
        self.assertFalse(at.exception)
        self.assertEqual(at.session_state["translator_source_text"], "")
        self.assertIsNone(at.session_state["translator_last_result"])
        self.assertEqual(len(at.session_state["translation_history"]), 1)

        # 6. Reload from history restores source & translated text, then Clear history empties it
        entry_id = at.session_state["translation_history"].entries[0].id
        at.button(key=f"reload_{entry_id}").click().run()
        self.assertFalse(at.exception)
        self.assertIn("Bonjour", at.session_state["translator_source_text"])
        self.assertIsNotNone(at.session_state["translator_last_result"])

        at.button(key="history_clear_btn").click().run()
        self.assertFalse(at.exception)
        self.assertEqual(len(at.session_state["translation_history"]), 0)

    def test_rtl_preset_and_output_direction(self) -> None:
        at = AppTest.from_file(APP_PATH, default_timeout=10)
        at.run()

        at.button(key="preset_en_ar").click().run()
        self.assertEqual(at.session_state["translator_source_lang"], "en")
        self.assertEqual(at.session_state["translator_target_lang"], "ar")

        at.text_area(key="translator_source_text").set_value("Welcome!").run()
        mock_resp = _mock_http_response(
            [[["مرحباً!", "Welcome!", None, None, 10]], None, "en"]
        )
        with patch("requests.Session.request", return_value=mock_resp):
            at.button(key="translate_btn").click().run()

        self.assertFalse(at.exception)
        markdown_text = " ".join(m.value for m in at.markdown)
        self.assertIn('dir="rtl"', markdown_text)
        self.assertIn("مرحباً!", markdown_text)

    def test_missing_api_key_in_sidebar_shows_error_alert(self) -> None:
        at = AppTest.from_file(APP_PATH, default_timeout=10)
        at.run()

        at.sidebar.selectbox(key="translator_provider").set_value("deepl").run()
        at.text_area(key="translator_source_text").set_value("Hello").run()
        with patch.dict(os.environ, {}, clear=True):
            at.button(key="translate_btn").click().run()

        self.assertFalse(at.exception)
        errors = [e.value for e in at.error]
        self.assertTrue(any("missing api credentials" in e.lower() for e in errors))


if __name__ == "__main__":
    unittest.main()
