#!/usr/bin/env python3
"""Generate synthetic technical-manual PDFs for demos and tests.

Produces a realistic multi-page manual (title, numbered headings, safety
paragraphs, bullet + numbered lists, a ruled table, a figure with caption)
plus a "v2" variant containing modified, added, and removed content, and an
image-only page variant for OCR exercising.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import fitz  # PyMuPDF

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

BODY = 10.5
H1, H2, TITLE = 16, 13, 22
MARGIN, WIDTH = 54, 595  # A4 portrait points


class PageWriter:
    def __init__(self, doc: fitz.Document) -> None:
        self.doc = doc
        self.page = doc.new_page()
        self.y = MARGIN

    def _ensure(self, needed: float) -> None:
        if self.y + needed > self.page.rect.height - MARGIN:
            self.page = self.doc.new_page()
            self.y = MARGIN

    def text(self, content: str, *, size: float = BODY, bold: bool = False,
             indent: float = 0.0, gap: float = 6.0) -> None:
        font = "hebo" if bold else "helv"
        max_width = WIDTH - 2 * MARGIN - indent
        words, line = content.split(), ""
        lines: list[str] = []
        for word in words:
            candidate = f"{line} {word}".strip()
            if fitz.get_text_length(candidate, fontname=font, fontsize=size) > max_width:
                lines.append(line)
                line = word
            else:
                line = candidate
        lines.append(line)
        self._ensure(len(lines) * (size + 3) + gap)
        for row in lines:
            self.page.insert_text(
                (MARGIN + indent, self.y + size), row, fontsize=size, fontname=font
            )
            self.y += size + 3
        self.y += gap

    def table(self, rows: list[list[str]], *, col_widths: list[float]) -> None:
        row_h = 20.0
        self._ensure(row_h * len(rows) + 12)
        x0, y0 = MARGIN, self.y
        x1 = x0 + sum(col_widths)
        for r in range(len(rows) + 1):
            y = y0 + r * row_h
            self.page.draw_line((x0, y), (x1, y), width=0.7)
        x = x0
        for width in [0.0, *col_widths]:
            x += width
            self.page.draw_line((x, y0), (x, y0 + len(rows) * row_h), width=0.7)
        for r, row in enumerate(rows):
            x = x0
            for c, cell in enumerate(row):
                self.page.insert_text(
                    (x + 5, y0 + r * row_h + 13.5),
                    cell, fontsize=9, fontname="hebo" if r == 0 else "helv",
                )
                x += col_widths[c]
        self.y = y0 + len(rows) * row_h + 12

    def figure(self, caption: str) -> None:
        w, h = 190.0, 96.0
        self._ensure(h + 34)
        rect = fitz.Rect(MARGIN, self.y, MARGIN + w, self.y + h)
        pm = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 60, 30))
        pm.set_rect(pm.irect, (70, 130, 190))
        self.page.insert_image(rect, pixmap=pm)
        self.y += h + 4
        self.text(caption, size=9, gap=10)


def build_manual(path: Path, *, revision: int = 1) -> None:
    doc = fitz.open()
    w = PageWriter(doc)
    w.text("HydroPump HX-300 Operating Manual", size=TITLE, bold=True, gap=14)
    w.text("1. Introduction", size=H1, bold=True)
    w.text(
        "The HydroPump HX-300 is a variable-speed centrifugal pump intended for "
        "light industrial fluid transfer. This manual covers installation, "
        "operation, and maintenance. Operators must read Section 2 before use."
    )
    w.text("1.1 Safety Notices", size=H2, bold=True)
    w.text(
        "WARNING: The pump housing must be earthed before connecting mains power. "
        "Never operate the pump dry for more than 10 seconds, as seal damage "
        "will occur. Always isolate power before removing the impeller cover."
    )
    w.text("2. Installation", size=H1, bold=True)
    w.text("2.1 Mounting Requirements", size=H2, bold=True)
    w.text("The following conditions shall be met prior to commissioning:")
    for item in [
        "Mounting surface must be level within 2 degrees.",
        "Ambient temperature shall remain between 5 and 40 degrees Celsius.",
        "Clearance of at least 150 mm must be maintained around the motor fan.",
    ]:
        w.text(f"\u2022 {item}", indent=10, gap=2)
    w.y += 8
    w.text("2.2 Commissioning Procedure", size=H2, bold=True)
    steps = [
        "Flush the inlet pipework with clean water.",
        "Prime the pump casing until water appears at the vent plug.",
        "Check the direction of rotation matches the arrow on the housing.",
        "Run the pump at 50% speed for 5 minutes and inspect for leaks.",
    ]
    if revision >= 2:
        steps.insert(3, "Verify the pressure relief valve opens at 6.0 bar.")
    for index, step in enumerate(steps, start=1):
        w.text(f"{index}. {step}", indent=10, gap=2)
    w.y += 8
    w.text("3. Technical Specifications", size=H1, bold=True)
    flow = "120 L/min" if revision == 1 else "135 L/min"
    w.table(
        [
            ["Parameter", "Value"],
            ["Max flow rate", flow],
            ["Max head", "32 m"],
            ["Motor power", "1.5 kW"],
        ],
        col_widths=[150, 150],
    )
    w.figure("Figure 1: HX-300 outline dimensions")
    if revision == 1:
        w.text("4. Storage", size=H1, bold=True)
        w.text(
            "For storage longer than one month, drain the casing completely and "
            "rotate the shaft one full turn monthly to prevent seal adhesion."
        )
    else:
        w.text("4. Firmware Update", size=H1, bold=True)
        w.text(
            "Controllers with firmware prior to 2.1 must be updated using the "
            "HX-Link tool before enabling remote start. The update takes "
            "approximately 4 minutes and must not be interrupted."
        )
    doc.save(path)
    doc.close()


def build_scanned_page(path: Path) -> None:
    """A PDF whose only content is a rendered image of text (needs OCR)."""
    source = fitz.open()
    page = source.new_page()
    y = 80
    for line, size, bold in [
        ("5. EMERGENCY SHUTDOWN", 16, True),
        ("Press the red E-STOP button to halt the pump immediately.", 11, False),
        ("The system must be inspected before restart.", 11, False),
    ]:
        page.insert_text((60, y), line, fontsize=size,
                         fontname="hebo" if bold else "helv")
        y += size + 10
    pixmap = page.get_pixmap(matrix=fitz.Matrix(2.4, 2.4), alpha=False)
    source.close()

    out = fitz.open()
    target = out.new_page()
    target.insert_image(fitz.Rect(36, 36, 559, 300), pixmap=pixmap)
    out.save(path)
    out.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate sample manual PDFs")
    parser.add_argument("--out-dir", type=Path, default=Path("data/samples"))
    args = parser.parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    build_manual(args.out_dir / "hx300_manual_v1.pdf", revision=1)
    build_manual(args.out_dir / "hx300_manual_v2.pdf", revision=2)
    build_scanned_page(args.out_dir / "hx300_scanned_page.pdf")
    print(f"Wrote 3 sample PDFs to {args.out_dir}/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
