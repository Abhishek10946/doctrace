"""Ruled-table extraction via PyMuPDF's table finder."""

from __future__ import annotations

from typing import Any

from app.core.logging import get_logger
from app.models.enums import ContentSource, NodeType
from app.parser.elements import Element
from app.utils.text import collapse_ws, fix_extracted_chars, truncate

logger = get_logger("parser.tables")


def _clean_cell(value: Any) -> str:
    return fix_extracted_chars(collapse_ws(str(value))) if value is not None else ""


def _contained(inner: tuple[float, ...], outer: tuple[float, ...]) -> bool:
    """True when ``inner``'s centre lies within ``outer`` and it is smaller."""
    cx, cy = (inner[0] + inner[2]) / 2, (inner[1] + inner[3]) / 2
    inner_area = (inner[2] - inner[0]) * (inner[3] - inner[1])
    outer_area = (outer[2] - outer[0]) * (outer[3] - outer[1])
    return (
        outer[0] <= cx <= outer[2]
        and outer[1] <= cy <= outer[3]
        and inner_area < outer_area
    )


def extract_tables(page: Any, page_number: int) -> list[Element]:
    """Detect ruled tables on a page and return TABLE elements.

    PyMuPDF's finder over-detects: aligned words inside a real table are
    reported as micro-tables of their own. Candidates are therefore
    filtered twice — structural minimums (≥2 rows and ≥2 columns), then a
    containment pass dropping any candidate whose centre lies inside a
    larger surviving candidate. Each element carries the full cell grid in
    ``rows`` (later persisted to the document store) and a compact text
    preview used for search, hashing and LLM context.
    """
    if not hasattr(page, "find_tables"):  # very old PyMuPDF
        return []
    try:
        finder = page.find_tables()
    except Exception as exc:  # noqa: BLE001 - fitz raises bare Exceptions
        logger.warning("Table detection failed on page %d: %s", page_number, exc)
        return []

    candidates: list[tuple[tuple[float, ...], list[list[str]]]] = []
    for table in getattr(finder, "tables", []) or []:
        try:
            raw_rows = table.extract()
        except Exception as exc:  # noqa: BLE001
            logger.warning("Table extraction failed on page %d: %s", page_number, exc)
            continue
        rows = [[_clean_cell(cell) for cell in row] for row in raw_rows]
        rows = [row for row in rows if any(row)]
        if len(rows) < 2 or max((len(r) for r in rows), default=0) < 2:
            continue
        candidates.append((tuple(table.bbox), rows))

    kept = [
        (bbox, rows)
        for bbox, rows in candidates
        if not any(_contained(bbox, other) for other, _ in candidates if other != bbox)
    ]
    if len(candidates) != len(kept):
        logger.debug(
            "Page %d: dropped %d nested table fragments",
            page_number, len(candidates) - len(kept),
        )

    elements: list[Element] = []
    for bbox, rows in kept:
        # The node text is the flattened grid (not a preview): hashing then
        # reflects real cell content, a new row registers as a modification
        # with a meaningful word-diff, and search can find values like "E6".
        flat = "\n".join(" | ".join(row) for row in rows)
        elements.append(
            Element(
                type=NodeType.TABLE,
                text=truncate(flat, 1500),
                page=page_number,
                rows=rows,
                bbox=bbox,  # type: ignore[arg-type]
                source=ContentSource.NATIVE,
                meta={"n_rows": len(rows), "n_cols": max(len(r) for r in rows)},
            )
        )
    return elements


def rows_as_markdown(rows: list[list[str]], max_rows: int = 12) -> str:
    """Render a cell grid as a GitHub-style markdown table for LLM context."""
    if not rows:
        return ""
    width = max(len(r) for r in rows)
    norm = [r + [""] * (width - len(r)) for r in rows[: max_rows + 1]]
    out = ["| " + " | ".join(norm[0]) + " |", "|" + "---|" * width]
    out += ["| " + " | ".join(r) + " |" for r in norm[1:]]
    if len(rows) - 1 > max_rows:
        out.append(f"| ... {len(rows) - 1 - max_rows} more rows ... |")
    return "\n".join(out)
