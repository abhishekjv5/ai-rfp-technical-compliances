"""Extract exact UTF-8 paragraphs and logical CSV records with physical line spans."""

import csv
import platform
from hashlib import sha256

from backend.core.exceptions import FileValidationError
from backend.core.file_formats import MIME_TYPES
from backend.schemas.file import StoredFile
from backend.schemas.parsing import Block, Cell, CsvRecord, Extraction, Issue, Lines, ParsedDocument
from backend.services.file_validation_service import FileValidationService
from backend.services.text_validation import _lines

MAX_BLOCKS = 20000
MAX_CELLS = 100000
MAX_CHARACTERS = 2000000
TXT = Extraction(method="native", engine="Python UTF-8", version=platform.python_version())
CSV = Extraction(method="native", engine="Python csv", version=platform.python_version())


class _Limit(Exception):
    pass


def _paragraphs(content):
    # Keep leading whitespace and attach separators to the preceding paragraph.
    first = 1
    parts = []
    visible = separated = False
    for number, line in enumerate(_lines(content), 1):
        if line.strip():
            if separated:
                yield first, number - 1, "".join(parts)
                first, parts = number, []
            visible, separated = True, False
        elif visible:
            separated = True
        parts.append(line)
    if visible:
        yield first, first + len(parts) - 1, "".join(parts)


def _txt_blocks(content):
    if len(content) > 4 * MAX_CHARACTERS + 3:
        raise _Limit
    characters = 0
    for order, (first, last, text) in enumerate(_paragraphs(content), 1):
        characters += len(text)
        if order > MAX_BLOCKS or characters > MAX_CHARACTERS:
            raise _Limit
        yield Block(block_id=f"txt-{first}", order=order, kind="paragraph", text=text,
                    location=Lines(kind="lines", first=first, last=last), extraction=TXT)


def _csv_blocks(content):
    reader = csv.reader(_lines(content), strict=True)
    last = characters = count = 0
    for record, row in enumerate(reader, 1):
        characters += sum(map(len, row))
        count += len(row)
        if record > MAX_BLOCKS or characters > MAX_CHARACTERS or count > MAX_CELLS:
            raise _Limit
        loc = CsvRecord(kind="csv", record=record, first=last + 1, last=reader.line_num)
        last = reader.line_num
        cells = tuple(Cell(row=1, column=index, text=value,
                           location=loc.model_copy(update={"column": index}))
                      for index, value in enumerate(row, 1))
        yield Block(block_id=f"csv-{record}", order=record, kind="table",
                    location=loc, cells=cells, extraction=CSV)


def _parse(stored, content, ext, native, extract):
    if (stored.file_type != ext or stored.mime_type != MIME_TYPES[ext]
            or not stored.file_name.lower().endswith("." + ext)
            or stored.file_size != len(content) or stored.file_hash != sha256(content).hexdigest()):
        raise FileValidationError(f"{ext.upper()} bytes do not match the stored document.")
    FileValidationService().validate(stored.file_name, content)
    try:
        blocks = tuple(extract(content))
        issues = ()
    except _Limit:
        blocks = ()
        issues = (Issue(code=f"{ext}_limit_exceeded", severity="error"),)
    return ParsedDocument(
        document_id=stored.document_id, document_category=stored.document_category,
        file_hash=stored.file_hash, file_type=ext, parser=native.engine,
        parser_version=native.version, config_version=f"{ext}-native-v1",
        blocks=blocks, issues=issues, status="failed" if issues else "complete",
    )


def parse_txt(stored: StoredFile, content: bytes) -> ParsedDocument:
    return _parse(stored, content, "txt", TXT, _txt_blocks)


def parse_csv(stored: StoredFile, content: bytes) -> ParsedDocument:
    return _parse(stored, content, "csv", CSV, _csv_blocks)
