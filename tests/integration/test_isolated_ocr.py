"""Real English OCR on generated raster inputs inside the isolated reader."""

import os
from hashlib import sha256
from io import BytesIO
from uuid import uuid4

import pymupdf as pdf
import pytest
from PIL import Image

from backend.core.file_formats import MIME_TYPES
from backend.parsing_worker import isolated_reader
from backend.schemas.file import StoredFile

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(os.getenv("RUN_OCR_DOCKER_TEST") != "1", reason="Requires OCR image"),
]


def raster(value):
    with pdf.open() as doc:
        page = doc.new_page(width=400, height=130)
        page.insert_text((25, 75), f"Capacity {value} TB", fontsize=36)
        pix = page.get_pixmap(matrix=pdf.Matrix(3, 3))
        return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)


@pytest.mark.parametrize("ext", ["png", "tiff", "pdf"])
def test_scanned_capacity(ext):
    buf = BytesIO()
    if ext == "tiff":
        raster(100).save(buf, "TIFF", save_all=True, append_images=[raster(200)])
    else:
        raster(100).save(buf, "PNG")
    data = buf.getvalue()
    if ext == "pdf":
        with pdf.open() as doc:
            doc.new_page().insert_text((20, 40), "Native cover")
            page = doc.new_page(width=400, height=130)
            page.insert_image(page.rect, stream=data)
            data = doc.tobytes()
    source = StoredFile(document_category="rfp", document_id=uuid4(), owner_id=uuid4(),
                        file_name="scan." + ext, file_type=ext, file_size=len(data),
                        file_hash=sha256(data).hexdigest(), file_path="synthetic",
                        mime_type=MIME_TYPES[ext])
    result = isolated_reader(source, data, ocr=True)
    assert result.status == "partial"
    assert {issue.code for issue in result.issues} == {"ocr_review_required"}
    words = [b for b in result.blocks if b.extraction.method == "ocr"]
    expected = ["Capacity", "100", "TB"]
    if ext == "tiff":
        expected += ["Capacity", "200", "TB"]
        assert [b.location.frame for b in words] == [1, 1, 1, 2, 2, 2]
    if ext == "pdf":
        assert result.blocks[0].text.strip() == "Native cover"
        assert all(b.location.page == 2 for b in words)
    assert [b.text for b in words] == expected
    assert all(b.extraction.raw_confidence is not None for b in words)
    assert all(b.location.geometry.region.left < b.location.geometry.region.right for b in words)
    with pytest.raises(ValueError):
        result.source_reference(words[0].block_id)
