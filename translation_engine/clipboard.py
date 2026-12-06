"""Resilient copy-to-clipboard helpers with graceful fallback reporting."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable


@dataclass(frozen=True)
class ClipboardResult:
    """Structured outcome of a clipboard copy attempt."""

    success: bool
    text: str
    method: str
    status_message: str
    fallback_needed: bool = False


ClipboardBackend = Callable[[str], None]


def _copy_with_pyperclip(text: str) -> bool:
    try:
        import pyperclip  # type: ignore[import-not-found]

        pyperclip.copy(text)
        return True
    except Exception:
        return False


def _copy_with_tkinter(text: str) -> bool:
    root = None
    try:
        import tkinter as tk

        root = tk.Tk()
        root.withdraw()
        root.clipboard_clear()
        root.clipboard_append(text)
        root.update()
        return True
    except Exception:
        return False
    finally:
        if root is not None:
            try:
                root.destroy()
            except Exception:
                pass


def copy_to_clipboard(
    text: str,
    *,
    backend: ClipboardBackend | None = None,
    allow_system_clipboard: bool = True,
) -> ClipboardResult:
    """Attempt to copy text to the clipboard without raising unhandled exceptions.

    When clipboard access is restricted (e.g., headless server or browser sandbox),
    returns `success=False` and `fallback_needed=True` with a clear status message so
    the UI can display a manual copy box.
    """
    if not isinstance(text, str) or not text.strip():
        return ClipboardResult(
            success=False,
            text="",
            method="none",
            status_message="Nothing to copy — translate some text first.",
            fallback_needed=False,
        )

    if backend is not None:
        try:
            backend(text)
            return ClipboardResult(
                success=True,
                text=text,
                method="custom",
                status_message="Copied translation to clipboard.",
                fallback_needed=False,
            )
        except Exception:
            return ClipboardResult(
                success=False,
                text=text,
                method="fallback",
                status_message=(
                    "Clipboard access is restricted in this environment. "
                    "Use the copy box below to copy manually."
                ),
                fallback_needed=True,
            )

    if allow_system_clipboard:
        if _copy_with_pyperclip(text):
            return ClipboardResult(
                success=True,
                text=text,
                method="pyperclip",
                status_message="Copied translation to clipboard.",
                fallback_needed=False,
            )
        if _copy_with_tkinter(text):
            return ClipboardResult(
                success=True,
                text=text,
                method="tkinter",
                status_message="Copied translation to clipboard.",
                fallback_needed=False,
            )

    return ClipboardResult(
        success=False,
        text=text,
        method="fallback",
        status_message=(
            "Direct clipboard access is unavailable here. "
            "Use the copy box below to copy the translated text."
        ),
        fallback_needed=True,
    )
