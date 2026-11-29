# kb-parse — ParsedDocument intermediate format + PDF text parser

Parsing layer for the knowledge-base ingestion pipeline: a versioned
`ParsedDocument` contract, a MIME-keyed parser registry, and a PDF text-layer
parser (PyMuPDF). DOCX / PPTX / XLSX / HTML / OCR parsers plug into the same
registry in later work orders.

## Install & run

```bash
python -m venv .venv
.venv/Scripts/pip install -r requirements.txt   # Linux/macOS: .venv/bin/pip
.venv/Scripts/python -m pytest tests -v
```

Regenerate samples + expected snapshots (both documents are fictional, made
by the checked-in generator script):

```bash
.venv/Scripts/python scripts/generate_samples.py   # run from repo root with PYTHONPATH=src
```

## ParsedDocument contract

`title`, `page_count`, `blocks[]`. Each `Block` carries `type`
(heading / paragraph / table / list / ocr_text), `level` (1-6, headings
only), `text`, `page` (1-based), `rows` (2-D string array, tables only),
`meta` (free-form; the PDF parser uses `{"needs_ocr": bool}`).

## Registry

```python
from kb_parse import parse, ParseError

doc = parse(file_bytes, "application/pdf")   # or "pdf"
```

Downstream parsers register with a decorator and are immediately reachable
through `parse`:

```python
from kb_parse.registry import register_parser

@register_parser("application/vnd.openxmlformats-officedocument.wordprocessingml.document")
def parse_docx(file_bytes: bytes) -> ParsedDocument: ...
```

**Integration point for other work orders**: import `kb_parse.registry` and
register with the decorator above — no other wiring needed.

## Error semantics

Every failure mode — corrupt file, encrypted file, unsupported MIME, parser
internal crash, or exceeding the timeout (default 60 s, configurable via
`parse(..., timeout_seconds=...)`) — raises the single exception type
`ParseError`. Parsing runs in a guarded worker thread, so a hung or crashing
parse can never take down the calling worker process; the worker loop demo in
`tests/test_all.py::test_worker_loop_isolates_bad_tasks_and_continues`
processes `[good, corrupt, encrypted, good]` and continues past the failures.

Note: PDFs that trigger MuPDF's structural repair path
(`Document.is_repaired == True`) are treated as corrupt and rejected — the
parser prefers refusing a damaged file over emitting silently wrong output.

## PDF parser rules

- Heading levels come from font sizes: the most frequent size is body text;
  distinct size clusters above it map to levels 1, 2, 3 … (capped at 6).
  Bold-at-body-size lines never become headings.
- Tables detected via `page.find_tables()` become `table` blocks with `rows`.
- Every block carries its 1-based `page`.
- Pages with fewer than 20 characters of extracted text get a stand-in
  `ocr_text` block with `meta.needs_ocr = true` for the OCR adapter; all
  other blocks carry `meta.needs_ocr = false`. (OCR execution itself is out
  of scope for this order.)
