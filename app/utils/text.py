"""Text normalisation and analysis helpers shared across modules."""

from __future__ import annotations

import re
import unicodedata

_WS_RE = re.compile(r"\s+")
_HYPHEN_BREAK_RE = re.compile(r"(\w)-\s*$")

#: Bullet glyphs recognised as unordered-list markers.
BULLET_CHARS = "\u2022\u25aa\u25cf\u25e6\u2023\u2043\u25a0\u25b8-\u2013\u2212*"

BULLET_ITEM_RE = re.compile(rf"^\s*[{re.escape(BULLET_CHARS)}]\s+(?P<body>\S.*)$")
NUMBERED_ITEM_RE = re.compile(
    r"^\s*(?:\(?(?P<num>\d{1,3})[.)]|\(?(?P<alpha>[a-z])[.)]|\(?(?P<roman>[ivxlc]{1,6})[.)])\s+(?P<body>\S.*)$",
    re.IGNORECASE,
)
HEADING_NUMBER_RE = re.compile(r"^\s*(?P<label>(?:\d{1,2})(?:\.\d{1,2})*)[.)]?\s+(?P<title>\S.*)$")
APPENDIX_RE = re.compile(r"^\s*(?P<label>Appendix\s+[A-Z])\b[:.]?\s*(?P<title>.*)$", re.IGNORECASE)
CAPTION_RE = re.compile(r"^\s*(?P<kind>figure|fig\.?|table)\s+(?P<num>\d+[A-Za-z]?)\s*[:.\u2013-]?\s*(?P<title>.*)$", re.IGNORECASE)

REQUIREMENT_KEYWORDS = (
    "must", "shall", "should", "required", "ensure", "never", "always",
    "do not", "warning", "caution", "danger", "verify", "prohibited",
)


def collapse_ws(text: str) -> str:
    """Collapse all whitespace runs to single spaces and strip ends."""
    return _WS_RE.sub(" ", text).strip()


def normalize_for_hash(text: str) -> str:
    """Normalise text for stable content hashing across versions.

    Applies NFKC unicode normalisation, lowercases, and collapses
    whitespace so incidental layout differences do not change hashes.
    """
    return collapse_ws(unicodedata.normalize("NFKC", text).lower())


def join_wrapped_lines(lines: list[str]) -> str:
    """Join physically wrapped lines into one logical paragraph.

    De-hyphenates words split across line breaks (``comput-`` + ``ing`` ->
    ``computing``) and joins remaining lines with single spaces.
    """
    out: list[str] = []
    for raw in lines:
        line = raw.rstrip()
        if not line:
            continue
        if out and _HYPHEN_BREAK_RE.search(out[-1]) and line[:1].islower():
            out[-1] = _HYPHEN_BREAK_RE.sub(r"\1", out[-1]) + line.lstrip()
        else:
            out.append(line.strip())
    return collapse_ws(" ".join(out))


def contains_requirement_language(text: str) -> bool:
    """Heuristic: does this text read like a testable requirement?"""
    lowered = f" {text.lower()} "
    return any(f" {kw}" in lowered for kw in REQUIREMENT_KEYWORDS)


def truncate(text: str, limit: int = 240) -> str:
    """Truncate text to ``limit`` characters with an ellipsis marker."""
    text = text.strip()
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "\u2026"


#: Extraction-time character fixes: typographic ligatures and special
#: glyphs that would otherwise break substring search and readability.
_CHAR_FIXES = {
    "\ufb00": "ff", "\ufb01": "fi", "\ufb02": "fl",
    "\ufb03": "ffi", "\ufb04": "ffl",
    "\u2011": "-",   # non-breaking hyphen
    "\u00a0": " ",   # no-break space
}
_CHAR_FIX_RE = re.compile("|".join(map(re.escape, _CHAR_FIXES)))


def fix_extracted_chars(text: str) -> str:
    """Replace ligatures/special glyphs in text extracted from PDFs.

    The CT-200 manual (like many print-optimised PDFs) encodes 'ffi'-style
    ligatures as single glyphs; without this fix, searching for 'cuff'
    would never match the stored 'cu\ufb00' text.
    """
    return _CHAR_FIX_RE.sub(lambda m: _CHAR_FIXES[m.group(0)], text)
