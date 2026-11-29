# Verification — kb-parse (ParsedDocument intermediate format + PDF text parser)

Environment: Windows Server (win32), Python 3.13.14 (fresh venv),
pymupdf 2.2, pydantic 2.14.4, pytest 9.2.0. No external services required.

## Acceptance criteria mapping

| # | Acceptance criterion | Evidence |
|---|---|---|
| 1 | Parsing results of the 2 sample PDFs match the expected JSON snapshot | `test_sample_report_matches_snapshot`, `test_sample_policy_mixed_matches_snapshot` |
| 2 | Scanned pages are marked needs_ocr=true | `test_scanned_page_flagged_needs_ocr` (page 3 of sample_policy_mixed.pdf is a full-page image; all its blocks carry `needs_ocr: true`, text pages stay `false`) |
| 3 | Corrupt and encrypted files throw ParseError, worker continues next task | `test_corrupt_pdf_raises_parse_error`, `test_encrypted_pdf_raises_parse_error`, `test_worker_loop_isolates_bad_tasks_and_continues` (worker processes `[good, corrupt, encrypted, good]`, good outputs intact) |
| 4 | At least 2 heading levels restored in the sample | `test_report_restores_three_heading_levels` (levels {1,2,3} in snapshot) |

## Real run (command + raw output)

```
$ python -m pytest tests -v
============================= test session starts =============================
platform win32 -- Python 3.13.14, pytest-9.2.0, pluggy-1.7.0 -- python
rootdir: D:\WorkBuddyProjects\clawhunt\deliverables\1906_pdf_parser
configfile: pytest.ini
collecting ... collected 15 items

D:\WorkBuddyProjects\clawhunt\deliverables\1906_pdf_parser\tests\test_all.py::test_sample_report_matches_snapshot PASSED [  6%]
D:\WorkBuddyProjects\clawhunt\deliverables\1906_pdf_parser\tests\test_all.py::test_sample_policy_mixed_matches_snapshot PASSED [ 13%]
D:\WorkBuddyProjects\clawhunt\deliverables\1906_pdf_parser\tests\test_all.py::test_scanned_page_flagged_needs_ocr PASSED [ 20%]
D:\WorkBuddyProjects\clawhunt\deliverables\1906_pdf_parser\tests\test_all.py::test_report_restores_three_heading_levels PASSED [ 26%]
D:\WorkBuddyProjects\clawhunt\deliverables\1906_pdf_parser\tests\test_all.py::test_single_size_document_has_no_spurious_headings PASSED [ 33%]
D:\WorkBuddyProjects\clawhunt\deliverables\1906_pdf_parser\tests\test_all.py::test_registry_dispatch_and_mime_normalization PASSED [ 40%]
D:\WorkBuddyProjects\clawhunt\deliverables\1906_pdf_parser\tests\test_all.py::test_registry_unknown_mime_raises_parse_error PASSED [ 46%]
D:\WorkBuddyProjects\clawhunt\deliverables\1906_pdf_parser\tests\test_all.py::test_decorated_registration_uses_normalized_key PASSED [ 53%]
D:\WorkBuddyProjects\clawhunt\deliverables\1906_pdf_parser\tests\test_all.py::test_corrupt_pdf_raises_parse_error PASSED [ 60%]
D:\WorkBuddyProjects\clawhunt\deliverables\1906_pdf_parser\tests\test_all.py::test_encrypted_pdf_raises_parse_error PASSED [ 66%]
D:\WorkBuddyProjects\clawhunt\deliverables\1906_pdf_parser\tests\test_all.py::test_worker_loop_isolates_bad_tasks_and_continues PASSED [ 73%]
D:\WorkBuddyProjects\clawhunt\deliverables\1906_pdf_parser\tests\test_all.py::test_timeout_guard_raises_parse_error PASSED [ 80%]
D:\WorkBuddyProjects\clawhunt\deliverables\1906_pdf_parser\tests\test_all.py::test_default_timeout_reads_environment_override PASSED [ 86%]
D:\WorkBuddyProjects\clawhunt\deliverables\1906_pdf_parser\tests\test_all.py::test_parser_crash_wrapped_as_parse_error PASSED [ 93%]
D:\WorkBuddyProjects\clawhunt\deliverables\1906_pdf_parser\tests\test_all.py::test_block_level_bounds_and_defaults PASSED [100%]

============================= 15 passed in 19.58s =============================
```

(pythonpath = . src via pytest.ini; run from the repo root.)

## Sample regeneration

```
$ python scripts/generate_samples.py
sample_report.pdf: pages=2 blocks=31 heading_levels=[1, 2, 3]
sample_policy_mixed.pdf: pages=3 blocks=14 heading_levels=[1, 2]
```

Re-running the generator rebuilds both sample PDFs and the expected JSON
snapshots in `expected/`; the snapshot tests then compare parser output
against those files from scratch.
