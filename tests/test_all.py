import json
from pathlib import Path

import pytest

from kb_parse import ParseError, parse, registered_mimes
from kb_parse.model import Block, ParsedDocument
from kb_parse.registry import _REGISTRY, normalize_mime, register_parser
from kb_parse.pdf_parser import parse_pdf

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = ROOT / "samples"
EXPECTED = ROOT / "expected"

SAMPLE_REPORT = SAMPLES / "sample_report.pdf"
SAMPLE_MIXED = SAMPLES / "sample_policy_mixed.pdf"

import kb_parse.pdf_parser  # noqa: E402,F401  (registers application/pdf)


# ---------------------------------------------------------------- helpers

def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _parse_file(path: Path) -> ParsedDocument:
    return parse_pdf(path.read_bytes())


# AC 1: parsing results of the 2 sample PDFs match the expected JSON snapshot
def test_sample_report_matches_snapshot():
    doc = _parse_file(SAMPLE_REPORT)
    assert doc.model_dump() == _load(EXPECTED / "sample_report.expected.json")


def test_sample_policy_mixed_matches_snapshot():
    doc = _parse_file(SAMPLE_MIXED)
    assert doc.model_dump() == _load(EXPECTED / "sample_policy_mixed.expected.json")


# AC 2: scanned pages are flagged needs_ocr=true (per page, not document-wide)
def test_scanned_page_flagged_needs_ocr():
    doc = _parse_file(SAMPLE_MIXED)
    page3 = [b for b in doc.blocks if b.page == 3]
    assert page3, "scanned page must produce blocks"
    assert all(b.meta["needs_ocr"] is True for b in page3)
    assert any(b.type == "ocr_text" for b in page3)
    # every text page stays False
    for b in doc.blocks:
        if b.page < 3:
            assert b.meta["needs_ocr"] is False


# AC 4: at least 2 heading levels restored in the sample (snapshot-visible)
def test_report_restores_three_heading_levels():
    doc = _parse_file(SAMPLE_REPORT)
    levels = {b.level for b in doc.blocks if b.type == "heading"}
    assert {1, 2, 3} <= levels


def test_single_size_document_has_no_spurious_headings():
    # a minimal single-font-size document must stay body-level
    import pymupdf
    buf = pymupdf.open()
    page = buf.new_page()
    page.insert_text((72, 80), "Plain note with uniform body text only.", fontsize=10.5)
    page.insert_text((72, 110), "Second line same size and weight.", fontsize=10.5)
    data = pymupdf.open(stream=buf.tobytes(), filetype="pdf").tobytes()
    doc = parse_pdf(data)
    assert all(b.type != "heading" for b in doc.blocks)


# ---------------------------------------------------------------- registry

def test_registry_dispatch_and_mime_normalization():
    assert "application/pdf" in registered_mimes()
    assert parse(SAMPLE_REPORT.read_bytes(), "application/pdf").page_count == 2
    assert parse(SAMPLE_REPORT.read_bytes(), "pdf").page_count == 2
    assert normalize_mime("PDF") == "application/pdf"


def test_registry_unknown_mime_raises_parse_error():
    with pytest.raises(ParseError):
        parse(b"x", "application/zip")


def test_decorated_registration_uses_normalized_key():
    @register_parser("application/x-invented")
    def _stub(b: bytes) -> ParsedDocument:
        return ParsedDocument(page_count=1, blocks=[Block(type="paragraph", page=1)])

    try:
        assert parse(b"", "application/x-invented").page_count == 1
    finally:
        _REGISTRY.pop("application/x-invented", None)


# AC 3: corrupt and encrypted files raise ParseError, worker continues
def _make_encrypted_pdf() -> bytes:
    import pymupdf
    buf = pymupdf.open()
    page = buf.new_page()
    page.insert_text((72, 80), "Secret but fictional content.", fontsize=10.5)
    buf.save(
        str(ROOT / "verification" / "_tmp_encrypted.pdf"),
        encryption=pymupdf.PDF_ENCRYPT_AES_256,
        owner_pw="ownerpw",
        user_pw="userpw",
    )
    buf.close()
    return (ROOT / "verification" / "_tmp_encrypted.pdf").read_bytes()


def test_corrupt_pdf_raises_parse_error():
    good = SAMPLE_REPORT.read_bytes()
    corrupt = good[: len(good) // 2]  # byte-truncated
    with pytest.raises(ParseError):
        parse_pdf(corrupt)


def test_encrypted_pdf_raises_parse_error():
    with pytest.raises(ParseError):
        parse_pdf(_make_encrypted_pdf())


def test_worker_loop_isolates_bad_tasks_and_continues():
    """Queue-loop worker: [good, corrupt, encrypted, good] -> all processed,
    errors logged per-task, good outputs intact, no crash propagation."""
    good = SAMPLE_REPORT.read_bytes()
    corrupt = good[: len(good) // 2]
    encrypted = _make_encrypted_pdf()
    tasks = [
        ("t1", good), ("t2", corrupt), ("t3", encrypted), ("t4", good),
    ]
    processed, errors = [], {}

    for task_id, payload in tasks:  # worker loop body, exceptions contained
        try:
            doc = parse(payload, "application/pdf")
            processed.append((task_id, doc.page_count))
        except ParseError as exc:
            errors[task_id] = str(exc)

    assert [t for t, _ in processed] == ["t1", "t4"]
    assert processed == [("t1", 2), ("t4", 2)]  # good outputs intact
    assert set(errors) == {"t2", "t3"}          # errors logged per-task
    assert "encrypted" in errors["t3"].lower()
    assert "corrupt" in errors["t2"].lower()


# ---------------------------------------------------------------- timeout guard

def test_timeout_guard_raises_parse_error():
    import time
    from kb_parse.registry import parse as parse_fn

    @register_parser("application/x-slow")
    def _slow(b: bytes) -> ParsedDocument:
        time.sleep(1.5)
        return ParsedDocument(page_count=1, blocks=[Block(type="paragraph", page=1)])

    try:
        t0 = time.monotonic()
        with pytest.raises(ParseError, match="timed out"):
            parse_fn(b"", "application/x-slow", timeout_seconds=0.3)
        assert time.monotonic() - t0 < 1.0  # guard fires before parser finishes
    finally:
        _REGISTRY.pop("application/x-slow", None)


def test_default_timeout_reads_environment_override():
    """PARSE_TIMEOUT_SECONDS overrides the 60 s default (env-only configuration).
    Verified in a fresh interpreter so the package registry stays untouched."""
    import os as _os
    import subprocess
    import sys
    src = str((ROOT / "src").resolve())
    code = f"import sys; sys.path.insert(0, r'{src}'); from kb_parse import registry; print(registry.DEFAULT_TIMEOUT_SECONDS)"
    env_with = dict(_os.environ, PARSE_TIMEOUT_SECONDS="12.5")
    env_without = {k: v for k, v in _os.environ.items() if k != "PARSE_TIMEOUT_SECONDS"}
    r1 = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env_with, cwd=str(ROOT))
    r2 = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env_without, cwd=str(ROOT))
    assert float(r1.stdout.strip()) == 12.5
    assert float(r2.stdout.strip()) == 60.0


def test_parser_crash_wrapped_as_parse_error():
    @register_parser("application/x-boom")
    def _boom(b: bytes) -> ParsedDocument:
        raise ZeroDivisionError("internal bug simulation")

    try:
        with pytest.raises(ParseError, match="parser crashed"):
            parse(b"", "application/x-boom")
    finally:
        _REGISTRY.pop("application/x-boom", None)


# ---------------------------------------------------------------- model contract

def test_block_level_bounds_and_defaults():
    b = Block(type="paragraph", page=1)
    assert b.text == "" and b.rows is None and b.meta == {}
    with pytest.raises(Exception):
        Block(type="heading", level=7, page=1)  # level must be 1..6
    with pytest.raises(Exception):
        Block(type="banner", page=1)  # type restricted to the 5 contract values
