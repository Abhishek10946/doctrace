"""Line-stream classification: headings, list items, paragraphs.

Consumes styled :class:`Line` objects for one page and emits classified
:class:`Element` objects. Heuristics combine typography (size/bold from the
:class:`FontProfile`) with lexical patterns (section numbering, bullet
glyphs, ordinal markers) so documents with flat styling still parse.
"""

from __future__ import annotations

from app.models.enums import ContentSource, ListKind, NodeType
from app.parser.elements import Element, Line
from app.parser.fonts import FontProfile
from app.utils.text import (
    APPENDIX_RE,
    BULLET_ITEM_RE,
    HEADING_NUMBER_RE,
    NUMBERED_ITEM_RE,
    collapse_ws,
    join_wrapped_lines,
)

_MAX_HEADING_CHARS = 110
_LIST_CONTINUATION_INDENT = 6.0


def _looks_like_heading(line: Line, profile: FontProfile) -> tuple[bool, int | None, str | None]:
    """Return ``(is_heading, level, label)`` for a single line."""
    text = collapse_ws(line.text)
    if not text or len(text) > _MAX_HEADING_CHARS:
        return False, None, None

    appendix = APPENDIX_RE.match(text)
    if appendix and (line.bold or profile.is_heading_size(line.size)):
        return True, 1, appendix.group("label").title()

    numbered = HEADING_NUMBER_RE.match(text)
    dotted = bool(numbered and "." in numbered.group("label"))
    styled = line.bold or profile.is_heading_size(line.size)

    if numbered and styled:
        label = numbered.group("label")
        title = numbered.group("title")
        # Guard against numbered *list* items masquerading as headings:
        # headings do not end mid-sentence.
        if title and not title.rstrip().endswith((".", ";", ",")) or dotted:
            return True, label.count(".") + 1, label

    if dotted and numbered:
        # "2.3 Something" is a heading even in flat-styled documents.
        title = numbered.group("title")
        if title and title[:1].isupper():
            return True, numbered.group("label").count(".") + 1, numbered.group("label")

    if profile.is_heading_size(line.size) and text[:1].isupper() and not text.endswith("."):
        return True, profile.level_for_size(line.size), None

    return False, None, None


def _match_list_item(text: str) -> tuple[ListKind, str] | None:
    bullet = BULLET_ITEM_RE.match(text)
    if bullet:
        return ListKind.BULLET, bullet.group("body")
    numbered = NUMBERED_ITEM_RE.match(text)
    if numbered:
        return ListKind.NUMBERED, numbered.group("body")
    return None


def classify_lines(
    lines: list[Line],
    page: int,
    profile: FontProfile,
    source: ContentSource = ContentSource.NATIVE,
) -> list[Element]:
    """Fold a page's line stream into classified elements.

    Adjacent list items of the same kind coalesce into one ``LIST`` element;
    wrapped continuation lines (indented past the marker column) merge into
    the preceding item. Non-heading, non-list runs merge into paragraphs.
    """
    elements: list[Element] = []
    para_lines: list[Line] = []
    open_list: Element | None = None
    list_marker_x0: float = 0.0
    previous_line: Line | None = None

    def flush_paragraph() -> None:
        nonlocal para_lines
        if not para_lines:
            return
        text = join_wrapped_lines([ln.text for ln in para_lines])
        if text:
            first, last = para_lines[0], para_lines[-1]
            elements.append(
                Element(
                    type=NodeType.PARAGRAPH,
                    text=text,
                    page=page,
                    bbox=(
                        min(ln.x0 for ln in para_lines),
                        first.y0,
                        max(ln.x1 for ln in para_lines),
                        last.y1,
                    ),
                    size=max(ln.size for ln in para_lines),
                    bold=all(ln.bold for ln in para_lines),
                    source=source,
                )
            )
        para_lines = []

    def close_list() -> None:
        nonlocal open_list
        if open_list is not None:
            open_list.text = "\n".join(open_list.items)
            elements.append(open_list)
            open_list = None

    for line in lines:
        text = collapse_ws(line.text)
        if not text:
            continue

        is_heading, level, label = _looks_like_heading(line, profile)
        if is_heading:
            flush_paragraph()
            close_list()
            heading_text = collapse_ws(
                HEADING_NUMBER_RE.sub(lambda m: m.group("title"), text, count=1)
                if label and not label.lower().startswith("appendix")
                else text
            )
            elements.append(
                Element(
                    type=NodeType.SECTION if (level or 1) <= 1 else NodeType.SUBSECTION,
                    text=heading_text,
                    page=page,
                    level=level,
                    label=label,
                    bbox=line.bbox,
                    size=line.size,
                    bold=line.bold,
                    source=source,
                )
            )
            previous_line = line
            continue

        item = _match_list_item(text)
        if item is not None:
            kind, body = item
            flush_paragraph()
            if open_list is not None and open_list.list_kind is not kind:
                close_list()
            if open_list is None:
                open_list = Element(
                    type=NodeType.LIST,
                    text="",
                    page=page,
                    list_kind=kind,
                    bbox=line.bbox,
                    source=source,
                )
                list_marker_x0 = line.x0
            open_list.items.append(collapse_ws(body))
            if open_list.bbox is not None:
                bx0, by0, bx1, by1 = open_list.bbox
                open_list.bbox = (
                    min(bx0, line.x0), min(by0, line.y0),
                    max(bx1, line.x1), max(by1, line.y1),
                )
            previous_line = line
            continue

        if open_list is not None and not line.bold:
            tight_gap = (
                previous_line is not None
                and (line.y0 - previous_line.y1) < 0.65 * line.size
            )
            if line.x0 > list_marker_x0 + _LIST_CONTINUATION_INDENT or tight_gap:
                # Wrapped continuation of the previous list item.
                open_list.items[-1] = collapse_ws(open_list.items[-1] + " " + text)
                previous_line = line
                continue

        close_list()
        para_lines.append(line)
        previous_line = line

    flush_paragraph()
    close_list()
    return _merge_wrapped_headings(elements)


def _merge_wrapped_headings(elements: list[Element]) -> list[Element]:
    """Merge headings that wrap across multiple physical lines.

    A document title such as ``CardioTrack CT-200 Home Blood / Pressure
    Monitor — Technical & / User Manual`` arrives as three same-size,
    unlabeled heading lines. Consecutive heading elements merge when the
    follower has no numeric label, matches the leader's font size, and sits
    within 1.6 line-heights vertically.
    """
    merged: list[Element] = []
    for element in elements:
        previous = merged[-1] if merged else None
        if (
            previous is not None
            and element.type in (NodeType.SECTION, NodeType.SUBSECTION)
            and previous.type in (NodeType.SECTION, NodeType.SUBSECTION)
            and element.label is None
            and element.size is not None
            and previous.size is not None
            and abs(element.size - previous.size) < 0.6
            and element.bbox is not None
            and previous.bbox is not None
            and -0.5 * element.size
            <= (element.bbox[1] - previous.bbox[3])
            < 1.6 * element.size
        ):
            previous.text = collapse_ws(f"{previous.text} {element.text}")
            previous.bbox = (
                min(previous.bbox[0], element.bbox[0]),
                previous.bbox[1],
                max(previous.bbox[2], element.bbox[2]),
                element.bbox[3],
            )
            continue
        merged.append(element)
    return merged


# --- Plain-text classification (OCR output) ---------------------------------

_CAPS_HEADING_MAX = 60


def classify_plain_text(
    text: str,
    page: int,
    source: ContentSource = ContentSource.OCR,
) -> list[Element]:
    """Classify style-less text (OCR output) into elements.

    Without typography, heading detection relies purely on lexical shape:
    dotted/plain numeric section labels followed by a title-cased or
    upper-cased phrase, or short ALL-CAPS lines. Bullet and numbered list
    grouping mirrors :func:`classify_lines`.
    """
    import re

    elements: list[Element] = []
    for block in re.split(r"\n\s*\n", text):
        lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
        if not lines:
            continue
        para_buf: list[str] = []
        open_list: Element | None = None

        def flush_para() -> None:
            nonlocal para_buf
            if para_buf:
                body = join_wrapped_lines(para_buf)
                if body:
                    elements.append(
                        Element(type=NodeType.PARAGRAPH, text=body, page=page, source=source)
                    )
                para_buf = []

        def close_list() -> None:
            nonlocal open_list
            if open_list is not None:
                open_list.text = "\n".join(open_list.items)
                elements.append(open_list)
                open_list = None

        for raw in lines:
            line = collapse_ws(raw)
            numbered = HEADING_NUMBER_RE.match(line)
            title = numbered.group("title") if numbered else ""
            is_numbered_heading = bool(
                numbered
                and len(line) <= _MAX_HEADING_CHARS
                and title
                and not title.rstrip().endswith((".", ";", ","))
                and (title.isupper() or title[:1].isupper())
                and (
                    "." in numbered.group("label")
                    or title.isupper()
                    or title.istitle()
                )
            )
            is_caps_heading = (
                line.isupper()
                and line[:1].isalpha()
                and 3 < len(line) <= _CAPS_HEADING_MAX
                and not _match_list_item(line)
            )
            if is_numbered_heading or is_caps_heading:
                flush_para()
                close_list()
                label = numbered.group("label") if is_numbered_heading and numbered else None
                level = (label.count(".") + 1) if label else 1
                elements.append(
                    Element(
                        type=NodeType.SECTION if level <= 1 else NodeType.SUBSECTION,
                        text=title if is_numbered_heading else line,
                        page=page,
                        level=level,
                        label=label,
                        source=source,
                    )
                )
                continue

            item = _match_list_item(line)
            if item is not None:
                kind, body = item
                flush_para()
                if open_list is not None and open_list.list_kind is not kind:
                    close_list()
                if open_list is None:
                    open_list = Element(
                        type=NodeType.LIST, text="", page=page, list_kind=kind, source=source
                    )
                open_list.items.append(body)
                continue

            if open_list is not None:
                open_list.items[-1] = collapse_ws(open_list.items[-1] + " " + line)
                continue
            para_buf.append(line)

        flush_para()
        close_list()
    return elements
