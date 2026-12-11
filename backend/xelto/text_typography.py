"""Typography and Auto-language fixes before TTS (fork plan E4).

Upstream's normalizer (``services/text_normalization.py``) expands numbers only
for a known language and leaves typographic punctuation alone. Two common
inputs therefore reached the engines raw:

* curly apostrophes and quotes, em/en dashes and the ellipsis character, which
  engines without their own text frontend (CosyVoice in the sidecar) read as
  noise or skip unpredictably;
* any digit under "Auto" (Clone's default), because no language means no
  ``num2words`` pass: "24" stayed "24".

:func:`fold_typography` maps the punctuation to plain ASCII equivalents the
engines handle, and :func:`guess_language` names the language of plain text
when the request did not, so the number pass can run. Both follow the
upstream design rules: conservative (no guess unless the text is clearly one
language), idempotent, and they never touch ``[…]`` markup.
"""

from __future__ import annotations

import re
from typing import Optional

# ── Typography ───────────────────────────────────────────────────────────────

_SINGLE_QUOTES = str.maketrans({"\u2019": "'", "\u2018": "'", "\u201a": "'", "\u02bc": "'"})
_DOUBLE_QUOTES = str.maketrans({"\u201c": '"', "\u201d": '"', "\u201e": '"'})
# No-break, narrow no-break, figure and thin spaces.
_SPACES = str.maketrans({"\u00a0": " ", "\u202f": " ", "\u2007": " ", "\u2009": " "})
_ELLIPSIS = "\u2026"
_DASHES = "\u2014\u2013"  # em and en dash
# Between digits a dash is a range ("10-20"), which the number pass leaves
# alone, so it becomes "-". Opening a line it marks dialogue (Polish, Russian,
# French) and is dropped. Anywhere else it is a spoken pause: a comma.
_DIGIT_DASH = re.compile(rf"(?<=\d)[{_DASHES}](?=\d)")
_LEADING_DASH = re.compile(rf"(^|\n)[^\S\n]*[{_DASHES}][^\S\n]*")
_PAUSE_DASH = re.compile(rf"[^\S\n]*[{_DASHES}][^\S\n]*")
_BRACKETED = re.compile(r"(\[[^\[\]]*\])")


def _pause(match: re.Match[str]) -> str:
    before = match.string[: match.start()]
    after = match.string[match.end():]
    if not after or after.startswith("\n"):
        return ""  # a trailing dash
    if before and before[-1] in ".,;:!?":
        return " "  # the sentence already pauses
    return ", "


def _fold(text: str) -> str:
    out = text.translate(_SINGLE_QUOTES).translate(_DOUBLE_QUOTES).translate(_SPACES)
    out = out.replace(_ELLIPSIS, "...")
    out = _DIGIT_DASH.sub("-", out)
    out = _LEADING_DASH.sub(r"\1", out)
    return _PAUSE_DASH.sub(_pause, out)


def fold_typography(text: str) -> str:
    """Curly quotes, dashes, ellipsis and odd spaces to what engines read well.

    ``[…]`` spans (voice tags, pauses, ``[[respellings]]``) pass through as is.
    """
    if not text:
        return text or ""
    return "".join(
        part if _BRACKETED.fullmatch(part) else _fold(part)
        for part in _BRACKETED.split(text)
    )


# ── Language of plain text ───────────────────────────────────────────────────

# Short function words that are frequent in one language and rare in the others
# on this list. Only languages whose numbers upstream already speaks.
_STOPWORDS: dict[str, frozenset[str]] = {
    "en": frozenset("the and is are was were you your it's this that with of to have has not don't i'm at for on my we be will can what me".split()),
    "pl": frozenset("i w z na nie się jest to że do jak co ale czy mam są być jestem już tak".split()),
    "de": frozenset("der die das und ist nicht ich ein eine mit sie auf für es dem den zu".split()),
    "es": frozenset("el la los las y es que de en un una por para con no lo se".split()),
    "fr": frozenset("le la les et est que de des un une pour pas je vous il ne en au".split()),
    "it": frozenset("il la e è che di un una per non sono gli lo con mi ho".split()),
    "pt": frozenset("o a os as e é que de um uma para não com em do da".split()),
    "nl": frozenset("de het een en is niet ik je van op dat die met zijn".split()),
}
# Letters only one language on the list writes.
_LETTERS: dict[str, re.Pattern[str]] = {
    "pl": re.compile(r"[ąćęłńśźżĄĆĘŁŃŚŹŻ]"),
    "de": re.compile(r"[äßÄ]"),
    "es": re.compile(r"[ñ¿¡Ñ]"),
    "fr": re.compile(r"[œçêîûëŒ]"),
    "pt": re.compile(r"[ãõÃÕ]"),
}
_WORD = re.compile(r"[^\W\d_]+(?:'[^\W\d_]+)?")
_MIN_SCORE = 3


def guess_language(text: str) -> Optional[str]:
    """ISO code of the language plain text is clearly written in, else None.

    Votes: each function word counts 1, each language-unique letter 2. The
    winner needs at least ``_MIN_SCORE`` and twice the runner-up, so mixed or
    short text stays unguessed and keeps its digits (upstream's safe default).
    """
    if not text:
        return None
    plain = _BRACKETED.sub(" ", fold_typography(text))
    words = [w.lower() for w in _WORD.findall(plain)]
    scores = {lang: sum(w in stop for w in words) for lang, stop in _STOPWORDS.items()}
    for lang, letters in _LETTERS.items():
        scores[lang] += 2 * len(letters.findall(plain))
    ranked = sorted(scores.items(), key=lambda item: item[1], reverse=True)
    (best, top), (_, second) = ranked[0], ranked[1]
    if top < _MIN_SCORE or top < 2 * second:
        return None
    return best


def is_auto(language: Optional[str]) -> bool:
    return not language or str(language).strip().lower() == "auto"


def prepare_for_normalization(text: str, language: Optional[str]) -> tuple[str, Optional[str]]:
    """Fold typography and, under Auto, name the text's language for numbers."""
    folded = fold_typography(text)
    if is_auto(language):
        language = guess_language(folded) or language
    return folded, language
