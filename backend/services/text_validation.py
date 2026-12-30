"""Bounded validation of UTF-8 documents without rewriting source bytes."""

import csv
import re
from io import BytesIO, TextIOWrapper
from typing import Iterator

from backend.core.exceptions import FileValidationError

MAX_LINE = 65536
MAX_LINES = 200000
MAX_ROWS = 100000
MAX_COLUMNS = 256
MAX_FIELD = 32768
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")
_NUMBER = re.compile(r"[+-](?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[Ee][+-]?[0-9]+)?")


def _lines(content: bytes) -> Iterator[str]:
    try:
        with TextIOWrapper(BytesIO(content), encoding="utf-8-sig", newline="") as stream:
            for index in range(MAX_LINES + 1):
                line = stream.readline(MAX_LINE + 1)
                if not line:
                    return
                if index == MAX_LINES or len(line) > MAX_LINE:
                    raise FileValidationError("Text exceeds the line limits.")
                if _CONTROL.search(line) or (index == 0 and line.startswith("%PDF-")):
                    raise FileValidationError("Expected plain text.")
                yield line
    except UnicodeDecodeError:
        raise FileValidationError("UTF-8 encoding is required.") from None


def validate_txt(content: bytes) -> None:
    nonempty = False
    for line in _lines(content):
        if line.strip():
            nonempty = True
    if not nonempty:
        raise FileValidationError("Text document has no visible content.")


def validate_csv(content: bytes) -> None:
    width = None
    nonempty = False
    try:
        for index, row in enumerate(csv.reader(_lines(content), strict=True), 1):
            if index > MAX_ROWS or not 2 <= len(row) <= MAX_COLUMNS:
                raise FileValidationError("CSV row or column count is outside limits.")
            if width is None:
                width = len(row)
            if len(row) != width:
                raise FileValidationError("CSV rows must have consistent widths.")
            for field in row:
                if len(field) > MAX_FIELD:
                    raise FileValidationError("CSV field exceeds the size limit.")
                value = field.strip().lstrip("\ufeff").strip()
                if value:
                    nonempty = True
                    # Downloads retain original bytes. Reject common formula prefixes.
                    if value[0] in "=+-@" and not _NUMBER.fullmatch(value):
                        raise FileValidationError("CSV formula-like cells are unsupported.")
    except csv.Error:
        raise FileValidationError("Invalid CSV syntax or oversized field.") from None
    if not nonempty:
        raise FileValidationError("CSV has no values.")
