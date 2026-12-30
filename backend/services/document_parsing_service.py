"""Synchronous routing for authorized, committed uploads. No publication or DB writes."""

from types import MappingProxyType

from backend.core.exceptions import FileValidationError
from backend.schemas.file import StoredFile
from backend.schemas.parsing import ParsedDocument
from backend.services.docx_parser import parse_docx
from backend.services.file_storage_service import FileStorageService
from backend.services.file_validation_service import FileValidationService
from backend.services.image_parser import FORMATS, parse_image
from backend.services.local_ocr import LocalOCR
from backend.services.pdf_parser import parse_pdf
from backend.services.pptx_parser import parse_pptx
from backend.services.text_parser import parse_csv, parse_txt
from backend.services.xlsx_parser import parse_xlsx

READERS = MappingProxyType({
    "pdf": parse_pdf, "docx": parse_docx, "xlsx": parse_xlsx, "pptx": parse_pptx,
    "txt": parse_txt, "csv": parse_csv, **dict.fromkeys(FORMATS, parse_image),
})


def parse_document(stored: StoredFile, content: bytes, *, ocr: LocalOCR | None = None) -> ParsedDocument:
    """Each reader verifies size, SHA-256, MIME and upload policy before extraction."""
    reader = READERS.get(stored.file_type)
    if reader is None:
        raise FileValidationError("No parser for this file type.")
    if reader is parse_image or (reader is parse_pdf and ocr is not None):
        return reader(stored, content, ocr=ocr)
    return reader(stored, content)


class DocumentParsingService:
    def __init__(self, storage: FileStorageService, *, ocr: LocalOCR | None = None):
        self.storage = storage
        self.ocr = ocr

    def parse(self, stored: StoredFile) -> ParsedDocument:
        """Use trusted metadata from storage after the caller checks access."""
        expected = (f"{stored.document_category}/{stored.owner_id}/"
                    f"{stored.document_id}.{stored.file_type}")
        if stored.file_path != expected or stored.file_type not in READERS:
            raise FileValidationError("Stored document identity mismatch.")
        if not 0 < stored.file_size <= FileValidationService().max_upload_bytes:
            raise FileValidationError("Stored document exceeds parsing size limits.")
        content = self.storage.read_file(expected, expected_size=stored.file_size)
        return parse_document(stored, content, ocr=self.ocr)
