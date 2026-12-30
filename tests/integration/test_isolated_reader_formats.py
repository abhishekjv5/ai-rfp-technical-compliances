"""Synthetic parser boundary checks. No stored uploads or database writes."""

import os
from hashlib import sha256
from io import BytesIO
from uuid import uuid4

import pytest
from PIL import Image, ImageDraw

from backend.core.file_formats import MIME_TYPES
from backend.parsing_worker import isolated_reader
from backend.schemas.file import StoredFile

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(os.getenv("RUN_PARSER_DOCKER_TEST") != "1", reason="Requires local reader image"),
]


def read(category, ext, data):
    owner, document = uuid4(), uuid4()
    stored = StoredFile(
        document_id=document, owner_id=owner, document_category=category,
        file_name=f"sample.{ext}", file_path=f"{category}/{owner}/{document}.{ext}",
        file_type=ext, mime_type=MIME_TYPES[ext], file_size=len(data),
        file_hash=sha256(data).hexdigest(),
    )
    result = isolated_reader(stored, data)
    assert result.document_id == document and result.document_category == category
    assert result.file_type == ext and result.file_hash == stored.file_hash
    return result


@pytest.mark.parametrize("category", ["rfp", "oem"])
def test_text_evidence(category):
    text = "  Capacity\r\n\r\n100 TB usable \u2265 80 TB\n"
    result = read(category, "txt", text.encode("utf-8-sig"))
    assert result.status == "complete"
    assert "".join(block.text for block in result.blocks) == text
    ref = result.source_reference(result.blocks[1].block_id, span=(0, 6))
    assert ref["location"] == {"kind": "lines", "first": 3, "last": 3}
    assert ref["span"] == [0, 6]


@pytest.mark.parametrize("category", ["rfp", "oem"])
def test_csv_evidence(category):
    result = read(category, "csv", b'id,detail,unit\r\n001,"Capacity,\r\nusable",\r\n002,-10.0,C')
    assert result.status == "complete"
    record = result.blocks[1]
    assert [c.text for c in record.cells] == ["001", "Capacity,\r\nusable", ""]
    ref = result.source_reference(record.block_id, cell=(1, 2))
    assert ref["location"] == {"kind": "csv", "record": 2, "column": 2, "first": 2, "last": 3}
    assert result.blocks[2].cells[1].text == "-10.0"


def test_native_image_reader_withholds_unresolved_evidence():
    image = Image.new("RGB", (160, 48), "white")
    ImageDraw.Draw(image).text((4, 5), "100 TB usable", fill="black")
    data = BytesIO()
    image.save(data, "PNG")
    result = read("rfp", "png", data.getvalue())
    assert result.status == "partial"
    assert [issue.code for issue in result.issues] == ["ocr_pending"]
    with pytest.raises(ValueError):
        result.source_reference(result.blocks[0].block_id)
