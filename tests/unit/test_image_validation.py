from io import BytesIO

import pytest
from PIL import Image

from backend.core.exceptions import FileValidationError
from backend.services import image_validation
from backend.services.file_validation_service import FileValidationService


def encode(codec, *sizes):
    frames = [Image.new("RGB", size, color) for size, color in zip(sizes, ["red", "blue"])]
    output = BytesIO()
    frames[0].save(output, codec, save_all=True, append_images=frames[1:])
    return output.getvalue()


def reject(extension, data):
    with pytest.raises(FileValidationError):
        FileValidationService().validate("scan." + extension, data)


def test_wrong_image_extension(image_upload):
    extension, data, _ = image_upload
    reject("jpg" if extension == "png" else "png", data)


def test_truncated_image(image_upload):
    extension, data, _ = image_upload
    reject(extension, data[:-16])


@pytest.mark.parametrize("limit, value", [
    ("MAX_EDGE", 10), ("MAX_PAGE_PIXELS", 101),
    ("MAX_TOTAL_PIXELS", 209), ("MAX_PAGES", 1),
])
def test_second_page_limits(monkeypatch, limit, value):
    monkeypatch.setattr(image_validation, limit, value)
    reject("tiff", encode("TIFF", (10, 10), (11, 10)))


def test_exact_limits(monkeypatch):
    monkeypatch.setattr(image_validation, "MAX_PAGES", 2)
    monkeypatch.setattr(image_validation, "MAX_TOTAL_PIXELS", 210)
    FileValidationService().validate("scan.tif", encode("TIFF", (10, 10), (11, 10)))


def test_animated_png():
    reject("png", encode("PNG", (10, 10), (10, 10)))


def test_png_crc():
    data = bytearray(encode("PNG", (10, 10)))
    data[data.index(b"IDAT") + 4] ^= 1
    reject("png", bytes(data))
