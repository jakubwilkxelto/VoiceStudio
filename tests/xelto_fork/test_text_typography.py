"""Fork plan E4: typography and Auto-language numbers before TTS."""

from __future__ import annotations

import pytest

from services.pronunciation import prepare_speech_text
from services.text_normalization import normalize_for_tts
from xelto.text_typography import fold_typography, guess_language

APOS = "’"
EM = "—"
EN = "–"


@pytest.mark.parametrize(
    ("raw", "folded"),
    [
        (f"don{APOS}t", "don't"),
        (f"A {EM} B", "A, B"),
        (f"A{EM}B", "A, B"),
        (f"Wait. {EM} No", "Wait. No"),
        (f"pages 10{EN}12", "pages 10-12"),
        (f"{EM} Tak {EM} powiedział.\n{EM} Nie!", "Tak, powiedział.\nNie!"),
        ("“ok” „tak”", '"ok" "tak"'),
        ("wait…", "wait..."),
        ("10 km", "10 km"),
        (f"end {EM}", "end"),
        # Markup keeps its own characters.
        (f"[[x{EM}y]] a {EM} b [pause 300ms]", f"[[x{EM}y]] a, b [pause 300ms]"),
    ],
)
def test_fold_typography(raw, folded):
    assert fold_typography(raw) == folded
    assert fold_typography(folded) == folded


@pytest.mark.parametrize(
    ("text", "language"),
    [
        ("Mam 24 lata i jestem tu już od rana", "pl"),
        (f"Don{APOS}t call me at 24, I{APOS}m busy", "en"),
        ("Ich habe 24 Katzen und das ist nicht genug", "de"),
        ("24", None),  # nothing to go by
        ("OK 24", None),
        ("the and is i w z na", None),  # no clear winner
    ],
)
def test_guess_language(text, language):
    assert guess_language(text) == language


def test_auto_expands_numbers_in_the_guessed_language():
    assert normalize_for_tts("Mam 24 lata i jestem tu już", "Auto") == (
        "Mam dwadzieścia cztery lata i jestem tu już"
    )
    assert normalize_for_tts(f"Don{APOS}t {EM} call me at 24", None) == (
        "Don't, call me at twenty-four"
    )
    # An explicit language still wins over the guess.
    assert normalize_for_tts("Mam 24 lata i jestem tu już", "en").startswith("Mam twenty-four")
    # Unclear text keeps its digits, as upstream does without a language.
    assert normalize_for_tts("OK 24", None) == "OK 24"


def test_every_pipeline_gets_it_through_prepare_speech_text():
    assert prepare_speech_text(f"It{APOS}s 24 {EM} fine, isn{APOS}t it", "English", dictionary=False) == (
        "It's twenty-four, fine, isn't it"
    )


def test_the_normalization_switch_turns_it_off(monkeypatch):
    monkeypatch.setenv("OMNIVOICE_TEXT_NORMALIZATION", "0")
    raw = f"Don{APOS}t {EM} 24"
    assert normalize_for_tts(raw, None) == raw


def test_a_failure_falls_back_to_the_raw_text(monkeypatch):
    import services.text_normalization as tn

    def boom(*_args):
        raise RuntimeError("boom")

    monkeypatch.setattr(tn, "_xelto_prepare_for_normalization", boom)
    raw = f"Don{APOS}t 24"
    assert normalize_for_tts(raw, "en") == raw
