"""Decode uploaded images one page at a time, preserving the original bytes."""

from io import BytesIO

from PIL import Image

from backend.core.exceptions import FileValidationError

MAX_EDGE = 16000
MAX_PAGE_PIXELS = 24000000
MAX_TOTAL_PIXELS = 120000000
MAX_PAGES = 50


def _validate(content: bytes, expected: str) -> None:
    try:
        # Restrict decoder selection even if the supplied extension is misleading.
        if expected == "PNG":
            with Image.open(BytesIO(content), formats=["PNG"]) as png:
                if getattr(png, "is_animated", False):
                    raise FileValidationError("Animated PNG files are unsupported.")
                png.verify()  # Check chunk CRCs before reopening for pixel decoding.

        with Image.open(BytesIO(content), formats=[expected]) as image:
            total = 0
            for index in range(MAX_PAGES):
                if index:
                    image.seek(index)
                pixels = image.width * image.height
                total += pixels
                if max(image.size) > MAX_EDGE or pixels > MAX_PAGE_PIXELS:
                    raise FileValidationError("Image dimensions exceed the page limit.")
                if total > MAX_TOTAL_PIXELS:
                    raise FileValidationError("Image exceeds the total pixel limit.")
                image.load()
                # Follow declared TIFF pages without scanning an unbounded frame count.
                # A missing declared page must fail instead of ending the loop silently.
                if expected != "TIFF" or not image.tag_v2.next:
                    return
            raise FileValidationError("TIFF contains too many pages.")
    except FileValidationError:
        raise
    except Exception as exc:
        raise FileValidationError("Invalid, damaged or mismatched image.") from exc


def validate_png(content: bytes) -> None:
    _validate(content, "PNG")


def validate_jpeg(content: bytes) -> None:
    _validate(content, "JPEG")


def validate_tiff(content: bytes) -> None:
    _validate(content, "TIFF")
