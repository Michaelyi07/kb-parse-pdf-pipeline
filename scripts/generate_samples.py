"""Generate the two fictional sample PDFs and their expected ParsedDocument snapshots.

Sample 1 (sample_report.pdf): 3-page report with three font-size clusters
(20pt title / 15pt section / 12.5pt subsection / 10.5pt body) and an embedded
3x4 table -> heading levels {1, 2, 3} all appear.

Sample 2 (sample_policy_mixed.pdf): 2-page two-column-style policy text plus
one full-page image page (a rendered page re-inserted as an image, no text
layer) -> that page must be flagged needs_ocr=true.

Both documents are fully fictional. Running this script regenerates samples
AND expected snapshots; the snapshot tests compare parser output against the
checked-in expected JSON.
"""
from __future__ import annotations

import json
from pathlib import Path

import pymupdf

from kb_parse.pdf_parser import parse_pdf

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = ROOT / "samples"
EXPECTED = ROOT / "expected"


def _write_report(path: Path) -> None:
    doc = pymupdf.open()
    page = doc.new_page()  # A4-ish default 595x842
    y = 80
    page.insert_text((72, y), "Quarterly Operations Report Q3", fontsize=20)
    y += 60
    page.insert_text((72, y), "1. Delivery Performance", fontsize=15)
    y += 40
    page.insert_text((72, y), "Shipments grew steadily through the quarter.", fontsize=10.5)
    y += 25
    page.insert_text((72, y), "Backlog was cleared two weeks ahead of plan.", fontsize=10.5)
    y += 45
    page.insert_text((72, y), "1.1 Regional Breakdown", fontsize=12.5)
    y += 40
    # embedded table: draw grid lines + cell text so find_tables() detects it.
    # The generator self-checks the detection result below and aborts if the
    # table is not fully recovered, so a silently-truncated snapshot can never
    # be committed.
    cols_x = [72, 190, 308, 426, 523]
    rows_y = [y + i * 28 for i in range(6)]  # 5 data rows need 6 horizontal rules
    data = [
        ["Region", "Shipments", "On-time", "Returns"],
        ["North", "1240", "96.4%", "12"],
        ["South", "980", "94.1%", "21"],
        ["East", "1510", "97.8%", "9"],
        ["West", "760", "92.5%", "17"],
    ]
    for ry in rows_y:
        page.draw_line((cols_x[0], ry), (cols_x[-1], ry), color=(0, 0, 0), width=1.0)
    for cx in cols_x:
        page.draw_line((cx, rows_y[0]), (cx, rows_y[-1]), color=(0, 0, 0), width=1.0)
    for r, row in enumerate(data):
        for c, cell in enumerate(row):
            page.insert_text((cols_x[c] + 5, rows_y[r] + 19), cell, fontsize=10.5)
    y = rows_y[-1] + 45

    page2 = doc.new_page()
    y2 = 80
    page2.insert_text((72, y2), "2. Cost Structure", fontsize=15)
    y2 += 40
    page2.insert_text((72, y2), "Fulfilment cost per order fell by 4 percent.", fontsize=10.5)
    y2 += 25
    page2.insert_text((72, y2), "Packaging accounted for most of the saving.", fontsize=10.5)
    y2 += 45
    page2.insert_text((72, y2), "2.1 Outlook", fontsize=12.5)
    y2 += 40
    page2.insert_text((72, y2), "Q4 volume is forecast to rise by one fifth.", fontsize=10.5)

    doc.save(str(path))
    doc.close()


def _write_policy_mixed(path: Path) -> None:
    doc = pymupdf.open()
    p1 = doc.new_page()
    y = 80
    p1.insert_text((60, y), "Community Garden Policy", fontsize=18)
    y += 55
    p1.insert_text((60, y), "1. Plot Allocation", fontsize=13)
    y += 35
    p1.insert_text((60, y), "Plots are granted for one growing season at a time.", fontsize=10.5)
    y += 22
    p1.insert_text((330, y), "Renewal requests open forty days before expiry.", fontsize=10.5)
    y += 22
    p1.insert_text((60, y), "2. Water Usage", fontsize=13)
    y += 35
    p1.insert_text((60, y), "Hoses must be fitted with a shut-off nozzle.", fontsize=10.5)
    y += 22
    p1.insert_text((330, y), "Rain barrels are provided at every second row.", fontsize=10.5)

    p2 = doc.new_page()
    y = 80
    p2.insert_text((60, y), "3. Compost Rules", fontsize=13)
    y += 35
    p2.insert_text((60, y), "Only plant waste may enter the shared bins.", fontsize=10.5)
    y += 22
    p2.insert_text((330, y), "Meat and dairy are collected separately.", fontsize=10.5)
    y += 22
    p2.insert_text((60, y), "4. Tool Shed", fontsize=13)
    y += 35
    p2.insert_text((60, y), "Return cleaned tools to the labelled shelves.", fontsize=10.5)
    y += 22
    p2.insert_text((330, y), "Report broken equipment to the coordinator.", fontsize=10.5)

    # page 3: full-page image with no text layer (render page 2, re-insert as image)
    pix = p2.get_pixmap(dpi=72)
    p3 = doc.new_page()
    p3.insert_image(p3.rect, pixmap=pix)

    doc.save(str(path))
    doc.close()


def main() -> None:
    SAMPLES.mkdir(exist_ok=True)
    EXPECTED.mkdir(exist_ok=True)
    jobs = [
        (SAMPLES / "sample_report.pdf", _write_report),
        (SAMPLES / "sample_policy_mixed.pdf", _write_policy_mixed),
    ]
    for path, writer in jobs:
        writer(path)
        raw = path.read_bytes()
        parsed = parse_pdf(raw)
        expected = EXPECTED / (path.stem + ".expected.json")
        expected.write_text(
            json.dumps(parsed.model_dump(), indent=2, ensure_ascii=False), encoding="utf-8"
        )
        levels = sorted({b.level for b in parsed.blocks if b.type == "heading" and b.level})
        print(f"{path.name}: pages={parsed.page_count} blocks={len(parsed.blocks)} "
              f"heading_levels={levels}")

    # self-check: the report's table must be FULLY recovered (5 rows x 4 cols)
    report = json.loads((EXPECTED / "sample_report.expected.json").read_text(encoding="utf-8"))
    tables = [b for b in report["blocks"] if b["type"] == "table"]
    assert tables, "table block missing from parsed report"
    rows = tables[0]["rows"]
    assert len(rows) == 5 and all(len(r) == 4 for r in rows), \
        f"table not fully recovered: {len(rows)} rows, col counts={[len(r) for r in rows]}"
    assert rows[0] == ["Region", "Shipments", "On-time", "Returns"], rows[0]
    assert rows[-1][0] == "West", f"last data row lost: {rows[-1]}"
    print("self-check: table fully recovered (5x4)")


if __name__ == "__main__":
    main()
