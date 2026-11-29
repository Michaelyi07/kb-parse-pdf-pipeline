"""ParsedDocument intermediate format for the knowledge-base ingestion pipeline.

Every parser (PDF now; DOCX / PPTX / XLSX / HTML / OCR later) returns a
``ParsedDocument`` so downstream consumers (chunker, OCR adapter, embedding
pipeline) always see the same shape.
"""
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, StrictInt, StrictStr

BlockType = Literal["heading", "paragraph", "table", "list", "ocr_text"]


class Block(BaseModel):
    """One content block, positioned on a page.

    type: heading | paragraph | table | list | ocr_text
    level: heading level 1-6, only meaningful for type == "heading"
    text: plain text content ("" for table-only blocks)
    page: 1-based page number the block was extracted from
    rows: 2-D array of cell strings, only meaningful for type == "table"
    meta: free-form dict; the PDF parser uses {"needs_ocr": bool}
    """

    type: BlockType
    level: Optional[StrictInt] = Field(default=None, ge=1, le=6)
    text: StrictStr = ""
    page: StrictInt = Field(ge=1)
    rows: Optional[list[list[StrictStr]]] = None
    meta: dict[str, Any] = Field(default_factory=dict)


class ParsedDocument(BaseModel):
    """Intermediate format every ingestion parser must return."""

    title: StrictStr = ""
    page_count: StrictInt = Field(ge=0)
    blocks: list[Block] = Field(default_factory=list)
