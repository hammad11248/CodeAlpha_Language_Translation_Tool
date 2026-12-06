"""Verification script for the Language Translation Tool core engine.

Run offline checks (default):
    python verify.py

Run unit tests + live online smoke test:
    python verify.py --live
"""

from __future__ import annotations

import argparse
import os
import sys
import unittest
from unittest.mock import MagicMock, patch

import requests

from translation_engine import (
    TextToSpeechService,
    TranslationConfig,
    TranslationHistory,
    TranslationService,
    copy_to_clipboard,
    get_language_choices,
    translate_text,
)


def run_demo_checks() -> bool:
    """Run readable end-to-end verification scenarios using a mocked HTTP session."""
    print("=== Core Translation Engine Verification ===\n")
    print(f"Curated target languages available: {len(get_language_choices(include_auto=False))}")

    mock_session = MagicMock(spec=requests.Session)
    service = TranslationService(session=mock_session)

    # 1. Standard translation
    resp_std = MagicMock(spec=requests.Response, status_code=200)
    resp_std.json.return_value = [[["Hola, ¿cómo estás?", "Hello, how are you?", None, None, 10]], None, "en"]
    mock_session.request.return_value = resp_std
    std = service.translate("Hello, how are you?", source_lang="en", target_lang="es")
    print(f"[1] Standard (en -> es): success={std.success} | '{std.translated_text}' | {std.status_message}")

    # 2. Auto-detect translation
    resp_auto = MagicMock(spec=requests.Response, status_code=200)
    resp_auto.json.return_value = [[["Thank you very much", "Muchas gracias", None, None, 10]], None, "es"]
    mock_session.request.return_value = resp_auto
    auto = service.translate("Muchas gracias", source_lang="auto", target_lang="en")
    print(
        f"[2] Auto-detect (auto -> en): success={auto.success} | '{auto.translated_text}' "
        f"| detected={auto.detected_source_name} ({auto.detected_source_language}) | {auto.status_message}"
    )

    # 3. Empty / whitespace input
    empty = service.translate("   \n\t ", source_lang="auto", target_lang="fr")
    print(f"[3] Empty input: success={empty.success} | code={empty.error_code.value} | {empty.status_message}")

    # 4. Overly long input
    short_limit = TranslationService(config=TranslationConfig(max_chars=15), session=mock_session)
    too_long = short_limit.translate("This sentence exceeds fifteen characters.", source_lang="en", target_lang="de")
    print(f"[4] Too long input: success={too_long.success} | code={too_long.error_code.value} | {too_long.status_message}")

    # 5. Invalid / unsupported language
    bad_lang = service.translate("Hello", source_lang="en", target_lang="auto")
    print(f"[5] Invalid target ('auto'): success={bad_lang.success} | code={bad_lang.error_code.value} | {bad_lang.status_message}")

    # 6. Missing API credentials
    with patch.dict(os.environ, {}, clear=True):
        deepl_no_key = TranslationService(config=TranslationConfig(provider="deepl", api_key=""))
        missing_cred = deepl_no_key.translate("Hello", source_lang="en", target_lang="fr")
    print(f"[6] Missing credentials: success={missing_cred.success} | code={missing_cred.error_code.value} | {missing_cred.status_message}")

    # 7. Rate limit handling
    resp_429 = MagicMock(spec=requests.Response, status_code=429, text="Too Many Requests")
    resp_429.json.side_effect = ValueError()
    mock_session.request.return_value = resp_429
    rate_limited = service.translate("Hello", source_lang="en", target_lang="fr")
    print(f"[7] Rate limit (HTTP 429): success={rate_limited.success} | code={rate_limited.error_code.value} | {rate_limited.status_message}")

    # 8. Clipboard fallback when restricted
    def _blocked_clip(_: str) -> None:
        raise RuntimeError("Clipboard restricted")

    clip_fallback = copy_to_clipboard(std.translated_text, backend=_blocked_clip)
    print(f"[8] Clipboard fallback: success={clip_fallback.success} | fallback_needed={clip_fallback.fallback_needed} | {clip_fallback.status_message}")

    # 9. TTS unsupported language + offline handling
    tts_mock_session = MagicMock(spec=requests.Session)
    tts_mock_session.request.side_effect = requests.ConnectionError("offline")
    tts = TextToSpeechService(provider="google_tts", session=tts_mock_session)
    tts_unsupported = tts.synthesize("سلام", "fa")
    tts_offline = tts.synthesize("Hola", "es")
    print(f"[9] TTS unsupported ('fa'): success={tts_unsupported.success} | {tts_unsupported.status_message}")
    print(f"[10] TTS offline ('es'): success={tts_offline.success} | {tts_offline.status_message}")

    # 11. Bounded session history + reload + clear
    history = TranslationHistory(max_entries=15)
    entry = history.add_result(auto)
    reload_payload = history.to_reload_payload(entry.id) if entry else None
    cleared_count = history.clear()
    print(
        f"[11] Session history: recorded={entry is not None} | reload_ok={reload_payload is not None} "
        f"| cleared={cleared_count} | remaining={len(history)}\n"
    )

    return all(
        [
            std.success,
            auto.success and auto.was_auto_detected,
            not empty.success,
            not too_long.success,
            not bad_lang.success,
            not missing_cred.success,
            not rate_limited.success,
            (not clip_fallback.success) and clip_fallback.fallback_needed,
            not tts_unsupported.success,
            not tts_offline.success,
            (entry is not None) and (reload_payload is not None) and cleared_count == 1 and len(history) == 0,
        ]
    )


def run_live_smoke_test() -> None:
    """Optional live network check (requires internet access)."""
    print("=== Live Network Smoke Test ===")
    res1 = translate_text("Hello world", target_lang="es", source_lang="en")
    print(f"Live en -> es: success={res1.success} | '{res1.translated_text}' | {res1.status_message}")

    res2 = translate_text("Bonjour tout le monde", target_lang="en", source_lang="auto")
    print(f"Live auto -> en: success={res2.success} | '{res2.translated_text}' | {res2.status_message}\n")


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify the Language Translation Tool core engine.")
    parser.add_argument("--live", action="store_true", help="Also run live network translation checks.")
    args = parser.parse_args()

    ok_demo = run_demo_checks()

    print("=== Running Unit Test Suite ===")
    suite = unittest.defaultTestLoader.discover("tests")
    runner = unittest.TextTestRunner(verbosity=2)
    test_result = runner.run(suite)

    if args.live:
        print()
        run_live_smoke_test()

    return 0 if (ok_demo and test_result.wasSuccessful()) else 1


if __name__ == "__main__":
    sys.exit(main())
