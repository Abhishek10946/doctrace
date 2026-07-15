"""PDF parsing orchestrator.

Coordinates the full extraction pipeline for one file:

1. Pass 1 — font statistics (body size, heading tiers) and repeated
   header/footer "page furniture" detection across pages.
2. Pass 2 — per page: ruled tables, figures (image blocks), styled text
   lines classified into headings/lists/paragraphs, OCR fallback for pages
   with no usable text layer, then caption attachment.
3. Title promotion and hierarchy reconstruction into a node tree.

The parser is deterministic and side-effect free: it reads a path and
returns a :class:`ParsedDocument`.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any

from app.core.config import Settings
from app.core.exceptions import ParserError
from app.core.logging import get_logger
from app.models.enums import ContentSource, NodeType
from app.ocr.detector import needs_ocr, ocr_page
from app.ocr.engine import OCREngine
from app.parser.captions import attach_captions
from app.parser.classify import classify_lines, classify_plain_text
from app.parser.elements import Element, Line, ParsedDocument
from app.parser.fonts import FontProfile, build_font_profile
from app.parser.hierarchy import build_tree
from app.parser.tables import extract_tables
from app.utils.text import collapse_ws, fix_extracted_chars

logger = get_logger("parser.pdf")

_BOLD_FLAG = 1 << 4
_FURNITURE_BAND_PT = 52.0
_FURNITURE_MIN_PAGES = 4
_FURNITURE_PAGE_RATIO = 0.6
_MIN_FIGURE_EDGE_PT = 18.0


def _rect_contains(outer: tuple[float, float, float, float], inner: tuple[float, float, float, float]) -> bool:
    cx = (inner[0] + inner[2]) / 2
    cy = (inner[1] + inner[3]) / 2
    return outer[0] <= cx <= outer[2] and outer[1] <= cy <= outer[3]


def _normalise_furniture(text: str) -> str:
    return "".join("#" if ch.isdigit() else ch for ch in collapse_ws(text).lower())


class PDFParser:
    """Parses a PDF file into a structural node tree."""

    def __init__(self, settings: Settings, ocr_engine: OCREngine | None = None) -> None:
        self._settings = settings
        self._ocr = ocr_engine

    # ------------------------------------------------------------------ API
    def parse(self, path: Path) -> ParsedDocument:
        """Parse ``path`` and return the reconstructed document structure.

        Raises:
            ParserError: If the file cannot be opened or contains no pages.
        """
        import fitz  # PyMuPDF

        try:
            doc = fitz.open(path)
        except Exception as exc:  # noqa: BLE001 - fitz raises RuntimeError et al.
            raise ParserError(f"Cannot open PDF: {exc}") from exc

        with doc:
            if doc.needs_pass:
                raise ParserError(
                    "PDF is encrypted / password-protected and cannot be parsed."
                )
            if doc.page_count == 0:
                raise ParserError("PDF contains no pages.")
            profile, furniture = self._survey(doc)
            elements, ocr_pages, warnings = self._extract_elements(doc, profile, furniture)
            title_eid = self._pick_title(elements, profile)
            roots = build_tree(elements, title_eid=title_eid)
            title = next(
                (e.text for e in elements if e.eid == title_eid), None
            )
            parsed = ParsedDocument(
                roots=roots,
                page_count=doc.page_count,
                ocr_pages=ocr_pages,
                title=title,
                font_profile=profile.to_dict(),
                warnings=warnings,
            )
        logger.info(
            "Parsed %s: %d pages, %d nodes, %d OCR pages",
            path.name, parsed.page_count, len(parsed.all_nodes()), len(ocr_pages),
        )
        return parsed

    # ------------------------------------------------------------ pass one
    def _survey(self, doc: Any) -> tuple[FontProfile, set[str]]:
        """Collect font statistics and repeated header/footer lines."""
        size_chars: Counter[float] = Counter()
        band_hits: Counter[str] = Counter()
        for page in doc:
            height = page.rect.height
            data = page.get_text("dict")
            for block in data.get("blocks", []):
                if block.get("type") != 0:
                    continue
                for line in block.get("lines", []):
                    text = "".join(s.get("text", "") for s in line.get("spans", []))
                    if not text.strip():
                        continue
                    for span in line.get("spans", []):
                        span_text = span.get("text", "").strip()
                        if span_text:
                            size_chars[round(span.get("size", 10.0) * 2) / 2] += len(span_text)
                    y0, y1 = line["bbox"][1], line["bbox"][3]
                    if y0 < _FURNITURE_BAND_PT or y1 > height - _FURNITURE_BAND_PT:
                        band_hits[_normalise_furniture(text)] += 1

        furniture: set[str] = set()
        if self._settings.header_footer_filter and doc.page_count >= _FURNITURE_MIN_PAGES:
            threshold = max(2, int(doc.page_count * _FURNITURE_PAGE_RATIO))
            furniture = {key for key, hits in band_hits.items() if key and hits >= threshold}
            if furniture:
                logger.debug("Filtering %d repeated header/footer lines", len(furniture))
        return build_font_profile(size_chars), furniture

    # ------------------------------------------------------------ pass two
    def _extract_elements(
        self, doc: Any, profile: FontProfile, furniture: set[str]
    ) -> tuple[list[Element], list[int], list[str]]:
        elements: list[Element] = []
        ocr_pages: list[int] = []
        warnings: list[str] = []

        for page in doc:
            page_number = page.number + 1
            page_elements: list[Element] = []

            tables = extract_tables(page, page_number)
            table_boxes = [t.bbox for t in tables if t.bbox is not None]

            page_elements.extend(self._figures(page, page_number))

            lines = self._styled_lines(page, furniture, table_boxes)
            page_elements.extend(classify_lines(lines, page_number, profile))
            page_elements.extend(tables)

            native_chars = sum(len(e.text) for e in page_elements if e.type is not NodeType.FIGURE)
            if (
                self._settings.ocr_enabled
                and native_chars < self._settings.ocr_min_native_chars
                and needs_ocr(page, self._settings.ocr_min_native_chars)
            ):
                page_elements.extend(self._run_ocr(page, page_number, ocr_pages, warnings))

            page_elements.sort(key=lambda e: (e.bbox[1] if e.bbox else 0.0, e.bbox[0] if e.bbox else 0.0))
            attach_captions(page_elements)
            elements.extend(page_elements)
        return elements, ocr_pages, warnings

    def _styled_lines(
        self,
        page: Any,
        furniture: set[str],
        table_boxes: list[tuple[float, float, float, float]],
    ) -> list[Line]:
        height = page.rect.height
        lines: list[Line] = []
        data = page.get_text("dict", sort=True)
        for block in data.get("blocks", []):
            if block.get("type") != 0:
                continue
            for raw in block.get("lines", []):
                spans = [s for s in raw.get("spans", []) if s.get("text", "").strip()]
                if not spans:
                    continue
                text = fix_extracted_chars("".join(s["text"] for s in raw.get("spans", [])))
                bbox = raw["bbox"]
                if any(_rect_contains(tb, tuple(bbox)) for tb in table_boxes):
                    continue  # rendered inside a detected table
                in_band = bbox[1] < _FURNITURE_BAND_PT or bbox[3] > height - _FURNITURE_BAND_PT
                if in_band and _normalise_furniture(text) in furniture:
                    continue
                lines.append(
                    Line(
                        text=text,
                        x0=bbox[0], y0=bbox[1], x1=bbox[2], y1=bbox[3],
                        size=max(s.get("size", 10.0) for s in spans),
                        bold=any(s.get("flags", 0) & _BOLD_FLAG for s in spans),
                    )
                )
        return lines

    def _figures(self, page: Any, page_number: int) -> list[Element]:
        out: list[Element] = []
        data = page.get_text("dict")
        for block in data.get("blocks", []):
            if block.get("type") != 1:
                continue
            bbox = tuple(block["bbox"])
            if bbox[2] - bbox[0] < _MIN_FIGURE_EDGE_PT or bbox[3] - bbox[1] < _MIN_FIGURE_EDGE_PT:
                continue  # decorative rules / icons
            out.append(
                Element(
                    type=NodeType.FIGURE,
                    text="",
                    page=page_number,
                    bbox=bbox,  # type: ignore[arg-type]
                    meta={
                        "width": round(bbox[2] - bbox[0], 1),
                        "height": round(bbox[3] - bbox[1], 1),
                    },
                )
            )
        return out

    def _run_ocr(
        self, page: Any, page_number: int, ocr_pages: list[int], warnings: list[str]
    ) -> list[Element]:
        if self._ocr is None or not self._ocr.is_available():
            warnings.append(
                f"Page {page_number} appears image-only but OCR is unavailable; skipped."
            )
            logger.warning("OCR needed on page %d but engine unavailable", page_number)
            return []
        text = ocr_page(
            page, self._ocr, dpi=self._settings.ocr_dpi, language=self._settings.ocr_language
        )
        if not text.strip():
            warnings.append(f"OCR produced no text on page {page_number}.")
            return []
        ocr_pages.append(page_number)
        return classify_plain_text(text, page_number, source=ContentSource.OCR)

    # ------------------------------------------------------------- helpers
    @staticmethod
    def _pick_title(elements: list[Element], profile: FontProfile) -> int | None:
        """Promote the largest first-page heading to the document title."""
        first_page_headings = [
            e for e in elements
            if e.page == 1 and e.type in (NodeType.SECTION, NodeType.SUBSECTION)
            and e.label is None and e.size is not None
        ]
        if not first_page_headings:
            return None
        best = max(first_page_headings, key=lambda e: e.size or 0.0)
        others = [e.size or 0.0 for e in first_page_headings if e.eid != best.eid]
        if (best.size or 0.0) >= profile.body_size + 1.0 and (
            not others or (best.size or 0.0) > max(others)
        ):
            return best.eid
        return None
