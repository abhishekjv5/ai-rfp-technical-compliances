"""One-shot container protocol. Only the result is written to stdout."""

import contextlib
from pathlib import Path
import signal

from backend.services.local_ocr import LocalOCR
import sys

from backend.schemas.file import StoredFile
from backend.services.document_parsing_service import parse_document


def main():
    signal.alarm(90)
    source = StoredFile.model_validate_json(sys.stdin.buffer.readline(16384))
    data = sys.stdin.buffer.read(source.file_size + 1)
    with contextlib.redirect_stdout(sys.stderr):
        ocr = LocalOCR(Path("/usr/bin/tesseract")) if sys.argv[1:] == ["--ocr"] else None
        if len(sys.argv) == 3 and sys.argv[1] == "--ocr":
            from backend.services.pdf_parser import parse_pdf
            result = parse_pdf(source, data, ocr=LocalOCR(Path("/usr/bin/tesseract")),
                               review_page=int(sys.argv[2]))
        else:
            result = parse_document(source, data, ocr=ocr)
    payload = result.model_dump_json().encode()
    if len(payload) > 64 * 1024 * 1024:
        raise ValueError("Parser output limit exceeded.")
    sys.stdout.buffer.write(payload)


if __name__ == "__main__":
    main()
