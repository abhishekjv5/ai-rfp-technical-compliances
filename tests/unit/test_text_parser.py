from hashlib import sha256
from uuid import uuid4

import pytest

from backend.core.exceptions import FileValidationError
from backend.core.file_formats import MIME_TYPES
from backend.schemas.file import StoredFile
from backend.schemas.parsing import ParsedDocument
from backend.services import text_parser
from backend.services.text_parser import parse_csv, parse_txt

pytestmark = pytest.mark.unit


def sample(ext, data):
    return StoredFile(file_name="Source." + ext.upper(), file_type=ext,
                      mime_type=MIME_TYPES[ext], document_category="rfp", document_id=uuid4(),
                      owner_id=uuid4(), file_path="private", file_size=len(data),
                      file_hash=sha256(data).hexdigest()), data


def test_original_paragraphs():
    text = "\r\n  caf\u00e9\t\rline 2\n \t\n\nlast  \r\n"
    args = sample("txt", text.encode("utf-8-sig"))
    doc = parse_txt(*args)
    assert doc.status == "complete"
    assert doc == parse_txt(*args) == ParsedDocument.model_validate_json(doc.model_dump_json())
    assert "".join(b.text for b in doc.blocks) == text
    assert [(b.location.first, b.location.last) for b in doc.blocks] == [(1, 5), (6, 6)]
    assert doc.source_reference("txt-6", span=(0, 4))["span"] == [0, 4]


def test_csv_source_and_values():
    data = 'id,item,unit\r\n001,"A,\r\n""B""",\r002,-10.0,kg'.encode("utf-8-sig")
    args = sample("csv", data)
    doc = parse_csv(*args)
    assert doc.status == "complete"
    assert doc == parse_csv(*args) == ParsedDocument.model_validate_json(doc.model_dump_json())
    assert [c.text for c in doc.blocks[1].cells] == ["001", 'A,\r\n"B"', ""]
    assert doc.blocks[2].location.first == 4
    assert doc.blocks[2].cells[1].text == "-10.0"
    assert doc.source_reference("csv-2", cell=(1, 2))["location"] == {
        "kind": "csv", "first": 2, "last": 3, "record": 2, "column": 2,
    }


@pytest.mark.parametrize("ext,parse,data", [
    ("txt", parse_txt, b"one\n\ntwo"), ("csv", parse_csv, b"a,b\nc,d"),
])
def test_identity_and_limits(monkeypatch, ext, parse, data):
    args = sample(ext, data)
    with pytest.raises(FileValidationError):
        parse(args[0], b"x" + data[1:])
    for key in ["MAX_BLOCKS", "MAX_CHARACTERS"] + (["MAX_CELLS"] if ext == "csv" else []):
        with monkeypatch.context() as patch:
            patch.setattr(text_parser, key, 1)
            doc = parse(*args)
            assert doc.status == "failed" and not doc.blocks
            assert doc.issues[0].code == f"{ext}_limit_exceeded"


@pytest.mark.parametrize("data", [b"a,=SUM(A1)", b'a,"broken', b"x,y\nz"])
def test_csv_reuses_upload_policy(data):
    with pytest.raises(FileValidationError):
        parse_csv(*sample("csv", data))


def test_invalid_utf8():
    with pytest.raises(FileValidationError):
        parse_txt(*sample("txt", b"abc\xff"))
