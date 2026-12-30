from io import BytesIO
from zipfile import ZipFile

import pytest
from pptx import Presentation

from backend.core.exceptions import FileValidationError
from backend.services.file_validation_service import FileValidationService


def validate(content, **limits):
    return FileValidationService(**limits).validate("deck.pptx", content)


def modify(content, path, data):
    output = BytesIO()
    with ZipFile(BytesIO(content)) as source, ZipFile(output, "w") as target:
        for name in source.namelist():
            if name != path:
                target.writestr(name, source.read(name))
        if data is not None:
            target.writestr(path, data)
    return output.getvalue()


@pytest.mark.parametrize("path, data", [
    ("ppt/presentation.xml", None),
    ("ppt/slides/slide2.xml", None),
    ("ppt/slides/slide1.xml", b"<broken>"),
    ("ppt/slides/slide1.xml", b"<wrong/>"),
    ("ppt/vbaProject.bin", b"placeholder"),
    ("ppt/embeddings/workbook.xlsx", b"placeholder"),
    ("ppt/activeX/control.xml", b"<control/>"),
    ("ppt/media/app.exe", b"placeholder"),
    ("ppt/../escape.xml", b"<x/>"),
    ("ppt//slides/test.xml", b"<x/>"),
    ("PPT/Presentation.xml", b"<x/>"),
    ("ppt/extra.xml", b"<!DOCTYPE x><x/>"),
    ("ppt/extra.xml", b"<oleObj/>"),
    ("ppt/extra.rels", b'<Relationship TargetMode="External"/>'),
    ("ppt/extra.rels", b'<Relationship Type="example/package"/>'),
    ("[Content_Types].xml", b'<Override ContentType="macroEnabled"/>'),
])
def test_reject_invalid_package(pptx_content, path, data):
    with pytest.raises(FileValidationError):
        validate(modify(pptx_content, path, data))


def test_no_slides():
    buffer = BytesIO()
    Presentation().save(buffer)
    with pytest.raises(FileValidationError):
        validate(buffer.getvalue())


def test_entry_limit(pptx_content):
    with pytest.raises(FileValidationError):
        validate(pptx_content, max_archive_entries=2)


def test_xml_limit(pptx_content, monkeypatch):
    monkeypatch.setattr("backend.services.presentation_validation.MAX_XML_BYTES", 10)
    with pytest.raises(FileValidationError):
        validate(pptx_content)
