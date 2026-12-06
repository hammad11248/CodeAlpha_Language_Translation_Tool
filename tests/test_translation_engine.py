"""Unit tests for the core Language Translation Engine."""

from __future__ import annotations

import json
import os
import unittest
from unittest.mock import MagicMock, patch

import requests

from translation_engine import (
    AUTO_DETECT,
    AUTO_DETECT_CODE,
    TranslationConfig,
    TranslationErrorCode,
    TranslationResult,
    TranslationService,
    get_language_choices,
    get_source_languages,
    get_target_languages,
    resolve_language,
    translate_text,
)


def _mock_response(status_code: int = 200, payload: object = None, text: str = "") -> MagicMock:
    resp = MagicMock(spec=requests.Response)
    resp.status_code = status_code
    if payload is not None:
        resp.json.return_value = payload
        resp.text = json.dumps(payload)
    else:
        resp.json.side_effect = ValueError("No JSON")
        resp.text = text
    return resp


class LanguageCatalogTests(unittest.TestCase):
    def test_curated_languages_and_auto_detect(self) -> None:
        sources = get_source_languages(include_auto=True)
        targets = get_target_languages()

        self.assertEqual(sources[0], AUTO_DETECT)
        self.assertNotIn(AUTO_DETECT, targets)
        self.assertGreaterEqual(len(targets), 20)

        choices = get_language_choices(include_auto=True)
        self.assertEqual(choices[0], ("Auto-detect", "auto"))

    def test_resolve_language_by_code_name_and_alias(self) -> None:
        self.assertEqual(resolve_language("EN").code, "en")
        self.assertEqual(resolve_language("Spanish").code, "es")
        self.assertEqual(resolve_language("zh").code, "zh-CN")
        self.assertEqual(resolve_language("Auto-detect", allow_auto=True).code, AUTO_DETECT_CODE)
        self.assertIsNone(resolve_language("auto", allow_auto=False))
        self.assertIsNone(resolve_language("klingon", allow_auto=True))


class TranslationServiceTests(unittest.TestCase):
    def _make_service(
        self,
        session: MagicMock | None = None,
        **config_kwargs: object,
    ) -> TranslationService:
        config = TranslationConfig(**config_kwargs) if config_kwargs else TranslationConfig()
        return TranslationService(config=config, session=session or MagicMock(spec=requests.Session))

    def test_standard_translation_by_code_and_display_name(self) -> None:
        session = MagicMock(spec=requests.Session)
        session.request.return_value = _mock_response(
            200,
            payload=[[["Hola mundo", "Hello world", None, None, 10]], None, "en"],
        )
        service = self._make_service(session=session)

        result = service.translate("  Hello world  ", source_lang="English", target_lang="es")

        self.assertIsInstance(result, TranslationResult)
        self.assertTrue(result.success)
        self.assertEqual(result.translated_text, "Hola mundo")
        self.assertEqual(result.source_language, "en")
        self.assertEqual(result.target_language, "es")
        self.assertEqual(result.source_language_name, "English")
        self.assertEqual(result.target_language_name, "Spanish")
        self.assertFalse(result.was_auto_detected)
        self.assertIsNone(result.error_code)
        self.assertEqual(result.status_message, "Translated from English to Spanish.")

    def test_auto_detection_translation(self) -> None:
        session = MagicMock(spec=requests.Session)
        session.request.return_value = _mock_response(
            200,
            payload=[[["Good morning", "Bonjour", None, None, 10]], None, "fr"],
        )
        service = self._make_service(session=session)

        result = service.translate("Bonjour", source_lang="auto", target_lang="en")

        self.assertTrue(result.success)
        self.assertEqual(result.translated_text, "Good morning")
        self.assertTrue(result.was_auto_detected)
        self.assertEqual(result.detected_source_language, "fr")
        self.assertEqual(result.detected_source_name, "French")
        self.assertEqual(
            result.status_message,
            "Translated from French (auto-detected) to English.",
        )

    def test_same_source_and_target_returns_original_cleanly(self) -> None:
        session = MagicMock(spec=requests.Session)
        service = self._make_service(session=session)

        result = service.translate("Hello", source_lang="en", target_lang="en")

        self.assertTrue(result.success)
        self.assertEqual(result.translated_text, "Hello")
        self.assertIn("both English", result.status_message)
        session.request.assert_not_called()

    def test_swap_languages_with_and_without_auto_detect(self) -> None:
        self.assertEqual(
            TranslationService.swap_languages("en", "es"),
            ("es", "en"),
        )
        self.assertEqual(
            TranslationService.swap_languages("auto", "en", detected_source_lang="ja"),
            ("en", "ja"),
        )

    def test_empty_and_whitespace_inputs(self) -> None:
        service = self._make_service()
        for bad_text in ("", "   ", "\n\t  "):
            res = service.translate(bad_text, source_lang="auto", target_lang="es")
            self.assertFalse(res.success)
            self.assertEqual(res.error_code, TranslationErrorCode.EMPTY_INPUT)
            self.assertEqual(res.translated_text, "")
            self.assertIn("enter some text", res.status_message.lower())

    def test_non_string_input(self) -> None:
        service = self._make_service()
        res = service.translate(None, source_lang="auto", target_lang="es")  # type: ignore[arg-type]
        self.assertFalse(res.success)
        self.assertEqual(res.error_code, TranslationErrorCode.INVALID_INPUT)

    def test_overly_long_input(self) -> None:
        service = self._make_service(max_chars=20)
        res = service.translate("a" * 25, source_lang="en", target_lang="es")
        self.assertFalse(res.success)
        self.assertEqual(res.error_code, TranslationErrorCode.INPUT_TOO_LONG)
        self.assertIn("25", res.status_message)
        self.assertIn("20", res.status_message)

    def test_unsupported_languages_and_auto_as_target(self) -> None:
        service = self._make_service()

        bad_source = service.translate("Hello", source_lang="xx", target_lang="es")
        self.assertFalse(bad_source.success)
        self.assertEqual(bad_source.error_code, TranslationErrorCode.UNSUPPORTED_SOURCE_LANGUAGE)

        auto_target = service.translate("Hello", source_lang="en", target_lang="auto")
        self.assertFalse(auto_target.success)
        self.assertEqual(auto_target.error_code, TranslationErrorCode.UNSUPPORTED_TARGET_LANGUAGE)
        self.assertIn("target language", auto_target.status_message.lower())

        bad_target = service.translate("Hello", source_lang="en", target_lang="zz")
        self.assertFalse(bad_target.success)
        self.assertEqual(bad_target.error_code, TranslationErrorCode.UNSUPPORTED_TARGET_LANGUAGE)

    def test_unsupported_language_pair_config_and_provider(self) -> None:
        blocked = self._make_service(unsupported_pairs=frozenset({("en", "ar")}))
        res = blocked.translate("Hello", source_lang="en", target_lang="ar")
        self.assertFalse(res.success)
        self.assertEqual(res.error_code, TranslationErrorCode.UNSUPPORTED_LANGUAGE_PAIR)

        # MyMemory does not support auto-detect
        mymemory = self._make_service(provider="mymemory")
        res_mm = mymemory.translate("Hello", source_lang="auto", target_lang="es")
        self.assertFalse(res_mm.success)
        self.assertEqual(res_mm.error_code, TranslationErrorCode.UNSUPPORTED_LANGUAGE_PAIR)

        # DeepL does not support Hindi
        deepl = self._make_service(provider="deepl", api_key="dummy:fx")
        res_dl = deepl.translate("Hello", source_lang="en", target_lang="hi")
        self.assertFalse(res_dl.success)
        self.assertEqual(res_dl.error_code, TranslationErrorCode.UNSUPPORTED_LANGUAGE_PAIR)

    def test_missing_api_credentials_handled_gracefully(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            for provider in ("deepl", "google_cloud"):
                service = self._make_service(provider=provider)
                res = service.translate("Hello", source_lang="en", target_lang="es")
                self.assertFalse(res.success)
                self.assertEqual(res.error_code, TranslationErrorCode.MISSING_CREDENTIALS)
                self.assertIn("Missing API credentials", res.status_message)

    def test_rate_limit_network_timeout_and_bad_json_never_raise(self) -> None:
        session = MagicMock(spec=requests.Session)
        service = self._make_service(session=session, max_retries=0)

        # 429 Rate limit
        session.request.return_value = _mock_response(429, text="Too Many Requests")
        res_429 = service.translate("Hello", source_lang="en", target_lang="es")
        self.assertFalse(res_429.success)
        self.assertEqual(res_429.error_code, TranslationErrorCode.RATE_LIMITED)
        self.assertIn("rate limit", res_429.status_message.lower())

        # Timeout
        session.request.side_effect = requests.Timeout("timed out")
        res_timeout = service.translate("Hello", source_lang="en", target_lang="es")
        self.assertFalse(res_timeout.success)
        self.assertEqual(res_timeout.error_code, TranslationErrorCode.TIMEOUT)

        # Connection error
        session.request.side_effect = requests.ConnectionError("dns failure")
        res_conn = service.translate("Hello", source_lang="en", target_lang="es")
        self.assertFalse(res_conn.success)
        self.assertEqual(res_conn.error_code, TranslationErrorCode.NETWORK_ERROR)

        # Malformed JSON payload
        session.request.side_effect = None
        session.request.return_value = _mock_response(200, payload={"unexpected": "shape"})
        res_bad = service.translate("Hello", source_lang="en", target_lang="es")
        self.assertFalse(res_bad.success)
        self.assertEqual(res_bad.error_code, TranslationErrorCode.INVALID_RESPONSE)

    def test_translate_text_unknown_provider_returns_clean_error(self) -> None:
        res = translate_text("Hello", target_lang="es", provider="nonexistent_provider")
        self.assertFalse(res.success)
        self.assertEqual(res.error_code, TranslationErrorCode.INVALID_INPUT)
        self.assertIn("Unknown translation provider", res.status_message)


if __name__ == "__main__":
    unittest.main()
