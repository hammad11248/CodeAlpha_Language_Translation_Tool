# Language Translation Tool

A modular Python translation engine and interactive Streamlit web application featuring automatic source-language detection, curated multilingual support with right-to-left (RTL) rendering, resilient text-to-speech (TTS) playback, clipboard copy with fallback, and bounded session translation history.

## Features

- **Clean Service Architecture (`translation_engine`)**: Reusable, UI-agnostic `TranslationService` and `translate_text()` API decoupled from the Streamlit frontend.
- **Curated Languages & Auto-detect**: Supports 25 popular languages with clear display names, native names, aliases, RTL flags (`ar`, `ur`, `fa`), and `Auto-detect` source resolution.
- **Multiple Provider Backends**:
  - `google_free` (default, no API key required, supports Auto-detect)
  - `libretranslate` (supports custom/self-hosted URL and optional `LIBRETRANSLATE_API_KEY`)
  - `mymemory` (explicit source language)
  - `deepl` (`DEEPL_API_KEY`)
  - `google_cloud` (`GOOGLE_TRANSLATE_API_KEY`)
- **Graceful Error Handling**: Empty/whitespace inputs, character-limit violations, unsupported languages/pairs, missing API credentials, rate limits (HTTP 429), timeouts, and network outages return structured `TranslationResult` objects with clear status messages instead of raw tracebacks.
- **Interactive Helpers**:
  - **Copy to clipboard**: Browser clipboard integration with an inline fallback copy box when clipboard access is restricted.
  - **Optional TTS audio playback**: `TextToSpeechService` returns playable `audio/mpeg` bytes and reports unsupported languages or offline failures cleanly.
  - **Bounded session history**: `TranslationHistory` keeps the most recent translations (default 20) with one-click reload, delete, and clear actions.
- **HCI-Polished Streamlit UI (`app.py`)**: Side-by-side layout, live character counter, detected-language badge, clickable language-pair presets and quick-try sample phrases, smart language swap, RTL output direction (`dir="rtl"`), and sidebar provider settings.

## Project Structure

```text
.
├── app.py                              # Streamlit web application
├── verify.py                           # Verification script + test runner
├── requirements.txt                    # Core Python dependencies
├── pyproject.toml                      # Package metadata & optional extras
├── .env.example                        # Optional provider environment variables
├── .streamlit/config.toml              # Streamlit defaults
├── .github/workflows/ci.yml            # GitHub Actions CI workflow
├── translation_engine/
│   ├── __init__.py                     # Public package exports
│   ├── languages.py                    # Curated language catalog & lookup helpers
│   ├── models.py                       # TranslationConfig, TranslationResult, error codes
│   ├── providers.py                    # Provider backends & HTTP error mapping
│   ├── engine.py                       # TranslationService & translate_text()
│   ├── clipboard.py                    # Resilient clipboard helper & fallback result
│   ├── tts.py                          # TextToSpeechService & language support map
│   ├── history.py                      # Bounded TranslationHistory management
│   └── ui_helpers.py                   # Streamlit session-state & UI components
└── tests/
    ├── test_translation_engine.py      # Engine, language, and provider error tests
    ├── test_interactive_helpers.py     # Clipboard, TTS, and history tests
    └── test_streamlit_ui.py            # Headless Streamlit AppTest UI flow tests
```

## Quick Start

### 1. Clone and install dependencies

```bash
git clone <your-repo-url>
cd "Language Translation Tool"
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate

pip install -r requirements.txt
```

### 2. Run the Streamlit app

```bash
streamlit run app.py
```

### 3. Optional API credentials

The default `google_free` provider works without an API key. To use DeepL, Google Cloud Translation, or a hosted LibreTranslate key, copy `.env.example` or export the relevant variable before running:

```bash
cp .env.example .env
```

Or enter your API key directly in the app's **Provider & settings** sidebar.

## Programmatic Usage

```python
from translation_engine import TranslationConfig, TranslationService, translate_text

# Quick one-off translation with Auto-detect
result = translate_text("Bonjour tout le monde", target_lang="en", source_lang="auto")
if result.success:
    print(result.translated_text)
    print(result.status_message)
else:
    print(f"[{result.error_code}] {result.status_message}")

# Reusable service with custom configuration
with TranslationService(TranslationConfig(max_chars=2000, timeout_seconds=8.0)) as service:
    res = service.translate("Hello, how are you?", source_lang="en", target_lang="es")
    print(res.to_dict())
```

## Running Tests & Verification

Run the offline verification checks and full unit + UI test suite (`unittest` + Streamlit `AppTest`):

```bash
python verify.py
```

Or run `unittest` directly:

```bash
python -m unittest discover -s tests -v
```

To also run an online smoke test against the live endpoint (requires internet access):

```bash
python verify.py --live
```

## License

This project is licensed under the [MIT License](LICENSE).
