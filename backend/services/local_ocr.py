"""Opt-in Tesseract evaluation on a trusted local installation."""

import math
import subprocess
from io import BytesIO
from pathlib import Path

from PIL import Image

from backend.schemas.parsing import Extraction


class OCRFailure(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


class LocalOCR:
    def __init__(self, executable: Path):
        if not executable.is_absolute():
            raise ValueError("Provide a trusted absolute Tesseract path.")
        self.executable = executable

    def _run(self, args, data=b""):
        try:
            result = subprocess.run([str(self.executable), *args], input=data, timeout=15,
                                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True)
        except subprocess.TimeoutExpired:
            raise OCRFailure("ocr_timeout") from None
        except subprocess.CalledProcessError:
            raise OCRFailure("ocr_failed") from None
        except OSError:
            raise OCRFailure("ocr_unavailable") from None
        if len(result.stdout) > 8000000:
            raise OCRFailure("ocr_limit_exceeded")
        try:
            return result.stdout.decode("utf-8")
        except UnicodeError:
            raise OCRFailure("ocr_invalid_output") from None

    def words(self, image: Image.Image):
        version = self._run(["--version"]).partition("\n")[0].strip()
        if not version.startswith("tesseract ") or len(version) > 255:
            raise OCRFailure("ocr_invalid_output")
        if "eng" not in self._run(["--list-langs"]).splitlines():
            raise OCRFailure("ocr_language_missing")
        stream = BytesIO()
        with image.convert("RGBA") as rgba, Image.new("RGB", image.size, "white") as rgb:
            rgb.paste(rgba, mask=rgba.getchannel("A"))
            rgb.save(stream, format="PNG")
        output = self._run(["stdin", "stdout", "-l", "eng", "tsv"], stream.getvalue())
        lines = iter(output.splitlines())
        if next(lines, "").split() != (
            "level page_num block_num par_num line_num word_num left top width height conf text".split()
        ):
            raise OCRFailure("ocr_invalid_output")
        for line in lines:
            fields = line.split("\t", 11)
            if len(fields) != 12 or fields[0] not in {"1", "2", "3", "4", "5"}:
                raise OCRFailure("ocr_invalid_output")
            if fields[0] != "5" or not fields[11].strip():
                continue
            try:
                x, y, w, h = map(int, fields[6:10])
                score = float(fields[10])
            except ValueError:
                raise OCRFailure("ocr_invalid_output") from None
            if not math.isfinite(score) or not 0 <= score <= 100:
                raise OCRFailure("ocr_invalid_output")
            extraction = Extraction(method="ocr", engine="Tesseract", version=version,
                                    raw_confidence=score, languages=("eng",), render_scale=1,
                                    preprocessing=("exif_transpose", "white_background"))
            yield fields[11], (x, y, x+w, y+h), extraction
