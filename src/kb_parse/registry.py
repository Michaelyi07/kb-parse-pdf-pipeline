"""Parser registry: parse(file_bytes, mime) -> ParsedDocument.

Parsers register themselves for one or more MIME types with the
``register_parser`` decorator. Corrupt, encrypted or timed-out inputs raise
``ParseError`` (single exception type) so a worker process never crashes on
bad input: the 60-second guard runs each parser in a worker thread and
converts a timeout into ``ParseError`` as well.
"""
from __future__ import annotations

import os
import threading
from typing import Callable

from .model import ParsedDocument

# Default per the work-order spec ("timeout (default 60 seconds)"); a
# PARSE_TIMEOUT_SECONDS environment variable overrides it - configuration is
# read from environment variables only.
DEFAULT_TIMEOUT_SECONDS = float(os.environ.get("PARSE_TIMEOUT_SECONDS", "60"))

ParseFn = Callable[[bytes], ParsedDocument]
_REGISTRY: dict[str, ParseFn] = {}


class ParseError(Exception):
    """Raised for corrupt, encrypted, unsupported or timed-out documents."""


def normalize_mime(mime: str) -> str:
    """Normalize 'application/pdf' / 'pdf' / 'PDF' to 'application/pdf'."""
    m = mime.strip().lower()
    if "/" not in m:
        m = f"application/{m}"
    return m


def register_parser(*mimes: str) -> Callable[[ParseFn], ParseFn]:
    """Decorator: register a parse(bytes) -> ParsedDocument fn for MIME types."""

    def deco(fn: ParseFn) -> ParseFn:
        for mime in mimes:
            _REGISTRY[normalize_mime(mime)] = fn
        return fn

    return deco


def registered_mimes() -> list[str]:
    return sorted(_REGISTRY)


def parse(
    file_bytes: bytes,
    mime: str,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
) -> ParsedDocument:
    """Dispatch file_bytes to the parser registered for *mime*.

    Runs the parser in a worker thread guarded by *timeout_seconds* (default
    60). Corrupt / encrypted / unsupported inputs and timeouts all raise
    ParseError - never any other exception type, never a crash.
    """
    key = normalize_mime(mime)
    fn = _REGISTRY.get(key)
    if fn is None:
        raise ParseError(f"no parser registered for mime '{mime}'")

    result: dict[str, object] = {}
    done = threading.Event()

    def _run() -> None:
        try:
            result["doc"] = fn(file_bytes)
        except ParseError as exc:
            result["error"] = exc
        except Exception as exc:  # parser internals must not leak
            result["error"] = ParseError(f"parser crashed: {type(exc).__name__}: {exc}")

    worker = threading.Thread(target=_run, daemon=True)
    worker.start()
    worker.join(timeout_seconds)
    if worker.is_alive():
        raise ParseError(
            f"parsing timed out after {timeout_seconds}s"
        )
    if "error" in result:
        raise result["error"]
    return result["doc"]  # type: ignore[return-value]
