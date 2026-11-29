"""PDF text-layer parser (PyMuPDF).

- Heading levels from font sizes: lines whose dominant font size exceeds the
  body-text size (the most frequent size) become headings; the largest
  distinct size cluster is level 1, the next distinct cluster level 2, and so
  on (max level 6). Bold-at-body-size lines never become headings.
- Tables detected with page.find_tables() -> table blocks with a 2-D rows array.
- Every block carries its 1-based page number.
- Pages whose extracted text is shorter than 20 characters get a stand-in
  block with type "ocr_text" and meta {"needs_ocr": true} for the OCR adapter;
  blocks from normal pages carry meta {"needs_ocr": false}.
- Corrupt or encrypted files raise ParseError; the 60-second timeout guard
  lives in the registry, so a worker never crashes on bad input.
"""
from __future__ import annotations

import pymupdf

from .model import Block, ParsedDocument
from .registry import ParseError, register_parser

NEEDS_OCR_MIN_CHARS = 20
MAX_HEADING_LEVEL = 6


def _span_is_bold(span: dict) -> bool:
    # PyMuPDF span flags: bit 4 (value 16) is bold.
    return bool(span.get("flags", 0) & 16)


def _line_text(line: dict) -> str:
    return "".join(span["text"] for span in line["spans"]).strip()


def _line_size(line: dict) -> float:
    # Dominant size = the largest span in the line (heading spans dominate).
    sizes = [span["size"] for span in line["spans"] if span["text"].strip()]
    return max(sizes) if sizes else 0.0


def _body_size(sizes: list[float]) -> float:
    """Most frequent rounded font size = body text size."""
    if not sizes:
        return 0.0
    counts: dict[float, int] = {}
    for s in sizes:
        counts[round(s * 2) / 2] = counts.get(round(s * 2) / 2, 0) + 1
    return max(counts.items(), key=lambda kv: (kv[1], kv[0]))[0]


def _heading_levels(heading_sizes: list[float]) -> dict[float, int]:
    """Distinct size clusters above body size, descending -> level 1..6."""
    clusters = sorted({round(s * 2) / 2 for s in heading_sizes}, reverse=True)
    return {s: min(i + 1, MAX_HEADING_LEVEL) for i, s in enumerate(clusters)}


def _extract_table_rows(table) -> list[list[str]]:
    rows = table.extract()
    return [[("" if cell is None else str(cell).strip()) for cell in row] for row in rows]


def parse_pdf(file_bytes: bytes) -> ParsedDocument:
    try:
        doc = pymupdf.open(stream=file_bytes, filetype="pdf")
    except Exception as exc:
        raise ParseError(f"corrupt or unreadable PDF: {exc}") from None
    try:
        if doc.is_repaired:
            # MuPDF had to rebuild broken cross-reference tables - treat the
            # file as corrupt rather than risk silently wrong output.
            raise ParseError("corrupt PDF: document requires structural repair")
        if doc.is_encrypted or doc.needs_pass:
            raise ParseError("encrypted PDF: password required")
        if doc.is_closed or doc.page_count == 0:
            raise ParseError("corrupt or empty PDF: no readable pages")

        all_sizes: list[float] = []
        page_lines: list[list[tuple[int, dict]]] = []  # per page: (bbox-order, line)
        page_tables: list[list] = []

        for page in doc:
            tables = page.find_tables()
            table_bboxes = [t.bbox for t in tables.tables]
            d = page.get_text("dict")
            lines: list[tuple[int, dict]] = []
            for bbox_i, block in enumerate(d["blocks"]):
                if block["type"] != 0:  # image blocks skipped (text layer only)
                    continue
                for line in block["lines"]:
                    if _line_text(line):
                        lines.append((bbox_i, line))
                        for span in line["spans"]:
                            if span["text"].strip():
                                all_sizes.append(span["size"])
            page_lines.append(sorted(lines, key=lambda t: (t[0], t[1]["bbox"][1])))
            page_tables.append(tables.tables)

        body = _body_size(all_sizes)
        heading_sizes = [s for s in all_sizes if s > body]
        levels = _heading_levels(heading_sizes)

        blocks: list[Block] = []
        title = ""
        for page_no, (lines, tables) in enumerate(zip(page_lines, page_tables), start=1):
            page_text_chars = sum(len(_line_text(l)) for _, l in lines)
            page_is_scanned = page_text_chars < NEEDS_OCR_MIN_CHARS

            for _, line in lines:
                text = _line_text(line)
                size = round(_line_size(line) * 2) / 2
                if not page_is_scanned and size in levels:
                    blocks.append(Block(
                        type="heading", level=levels[size], text=text, page=page_no,
                        meta={"needs_ocr": False},
                    ))
                    if not title and levels[size] == 1:
                        title = text
                else:
                    blocks.append(Block(
                        type="paragraph", text=text, page=page_no,
                        meta={"needs_ocr": False},
                    ))

            for table in tables:
                blocks.append(Block(
                    type="table", page=page_no, rows=_extract_table_rows(table),
                    meta={"needs_ocr": False},
                ))

            if page_is_scanned:
                blocks.append(Block(
                    type="ocr_text", text="", page=page_no,
                    meta={"needs_ocr": True},
                ))

        if not title:
            first = next((b.text for b in blocks if b.text), "")
            title = first
        return ParsedDocument(title=title, page_count=doc.page_count, blocks=blocks)
    finally:
        doc.close()


register_parser("application/pdf")(parse_pdf)
