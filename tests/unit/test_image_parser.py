from hashlib import sha256
from io import BytesIO
from pathlib import Path
import subprocess

import pytest
from PIL import Image

from backend.core.exceptions import FileValidationError
from backend.core.file_formats import MIME_TYPES
from backend.schemas.file import StoredFile
from backend.schemas.parsing import ParsedDocument
from backend.services import image_parser
from backend.services.image_parser import parse_image
from backend.services.local_ocr import LocalOCR

pytestmark = pytest.mark.unit
HEADER = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"
WORD = "5\t1\t1\t1\t1\t1\t0\t0\t5\t10\t91.3\t012GB\n"


def sample(ext="png", orientation=1, multi=False):
    from uuid import uuid4

    buffer = BytesIO()
    exif = Image.Exif()
    exif[274] = orientation
    options = {"save_all": True, "append_images": [Image.new("RGB", (32, 16))]} if multi else {}
    Image.new("RGB", (20, 10)).save(buffer, image_parser.FORMATS[ext], exif=exif, **options)
    data = buffer.getvalue()
    return StoredFile(file_name="scan." + ext, file_type=ext, mime_type=MIME_TYPES[ext],
                      document_category="oem", document_id=uuid4(), owner_id=uuid4(),
                      file_hash=sha256(data).hexdigest(), file_size=len(data), file_path="private"), data


@pytest.mark.parametrize("ext", ["png", "jpg", "jpeg", "tif", "tiff"])
def test_native(ext):
    args = sample(ext)
    result = parse_image(*args)
    assert result.status == "partial" and result.issues[0].code == "ocr_pending"
    assert result.blocks[0].location.geometry.width == 20
    assert result == parse_image(*args) == ParsedDocument.model_validate_json(result.model_dump_json())
    with pytest.raises(FileValidationError):
        parse_image(args[0], args[1][:-1])


def test_tiff_frames():
    result = parse_image(*sample("tiff", multi=True))
    assert [(b.location.frame, b.location.geometry.width) for b in result.blocks] == [(1, 20), (2, 32)]
    assert len(result.issues) == 2


def adapter(monkeypatch, output=HEADER+WORD, langs="eng\n"):
    engine = LocalOCR(Path.cwd() / "test-engine.exe")

    def run(args, data=b""):
        if args == ["--version"]:
            return "tesseract 5.4\n"
        if args == ["--list-langs"]:
            return langs
        assert data.startswith(b"\x89PNG")
        return output

    monkeypatch.setattr(engine, "_run", run)
    return engine


@pytest.mark.parametrize("ext", ["jpeg", "tiff", "png"])
def test_rotation_and_source(monkeypatch, ext):
    result = parse_image(*sample(ext, 6), ocr=adapter(monkeypatch))
    assert result.status == "partial" and result.issues[0].code == "ocr_review_required"
    original, word = result.blocks
    assert word.text == "012GB" and word.extraction.raw_confidence == 91.3
    assert word.extraction.confidence is None
    assert original.location.geometry.width == 20
    assert word.location.geometry.rotation == 90
    with pytest.raises(ValueError, match="Unresolved output"):
        result.source_reference(word.block_id)
    assert word.location.geometry.region.model_dump() == {
        "left": 0, "top": 0.5, "right": 0.5, "bottom": 1,
    }


@pytest.mark.parametrize("output,langs,code", [
    (HEADER, "eng", "ocr_no_text"),
    (HEADER, "fra", "ocr_language_missing"),
    (HEADER+WORD+"bad", "eng", "ocr_invalid_output"),
    (HEADER+WORD.replace("91.3", "nan"), "eng", "ocr_invalid_output"),
    (HEADER+WORD.replace("\t5\t10", "\t50\t10"), "eng", "ocr_invalid_output"),
])
def test_review(monkeypatch, output, langs, code):
    result = parse_image(*sample(), ocr=adapter(monkeypatch, output, langs))
    assert result.status == "partial" and result.issues[0].code == code
    assert len(result.blocks) == 1


def test_limits(monkeypatch):
    monkeypatch.setattr(image_parser, "MAX_WORDS", 1)
    result = parse_image(*sample("tif", multi=True), ocr=adapter(monkeypatch))
    assert result.status == "failed" and not result.blocks


@pytest.mark.parametrize("error,code", [
    (FileNotFoundError(), "ocr_unavailable"),
    (subprocess.TimeoutExpired("test", 15), "ocr_timeout"),
])
def test_engine_failure(monkeypatch, error, code):
    def fail(*args, **kwargs):
        raise error

    monkeypatch.setattr(subprocess, "run", fail)
    result = parse_image(*sample(), ocr=LocalOCR(Path.cwd() / "test-engine.exe"))
    assert result.issues[0].code == code

