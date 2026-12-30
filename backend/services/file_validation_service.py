
import hashlib
import re
import zipfile

from io import BytesIO
from pathlib import PureWindowsPath

import pymupdf

from docx import Document
from openpyxl import load_workbook

from backend.core import file_formats
from backend.services.image_validation import validate_jpeg, validate_png, validate_tiff
from backend.services.presentation_validation import validate_presentation
from backend.services.text_validation import validate_csv, validate_txt
from backend.core.config import settings

from backend.core.exceptions import (
    EmptyFileError,
    FileSizeLimitError,
    FileValidationError,
    UnsupportedFileTypeError,
)

from backend.core.logging_config import get_logger

from backend.schemas.file import ValidatedFile


logger = get_logger(__name__)


class FileValidationService:
    """Validate uploaded RFP and OEM documents."""

    SUPPORTED_TYPES = file_formats.MIME_TYPES

    WINDOWS_RESERVED_NAMES = {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        *(f"COM{i}" for i in range(1, 10)),
        *(f"LPT{i}" for i in range(1, 10)),
    }

    def __init__(
        self,
        max_upload_size_mb: int | None = None,
        max_filename_length: int | None = None,
        max_archive_size_mb: int | None = None,
        max_archive_entries: int | None = None,
        max_compression_ratio: int | None = None,
    ) -> None:

        upload_size = (
            settings.MAX_UPLOAD_SIZE_MB
            if max_upload_size_mb is None
            else max_upload_size_mb
        )

        archive_size = (
            settings.MAX_ARCHIVE_SIZE_MB
            if max_archive_size_mb is None
            else max_archive_size_mb
        )

        self.max_filename_length = (
            settings.MAX_FILENAME_LENGTH
            if max_filename_length is None
            else max_filename_length
        )

        self.max_archive_entries = (
            settings.MAX_ARCHIVE_ENTRIES
            if max_archive_entries is None
            else max_archive_entries
        )

        self.max_compression_ratio = (
            settings.MAX_COMPRESSION_RATIO
            if max_compression_ratio is None
            else max_compression_ratio
        )

        if min(
            upload_size,
            archive_size,
            self.max_filename_length,
            self.max_archive_entries,
            self.max_compression_ratio,
        ) <= 0:

            raise ValueError(
                "File validation limits must be positive."
            )

        if self.max_filename_length > 255:

            raise ValueError(
                "Filename limit cannot exceed 255 characters."
            )

        self.max_upload_bytes = (
            upload_size * 1024 * 1024
        )

        self.max_archive_bytes = (
            archive_size * 1024 * 1024
        )

    # --------------------------------------------------
    # Filename validation
    # --------------------------------------------------

    def _validate_filename(
        self,
        file_name: str,
    ) -> str:

        if not isinstance(file_name, str):

            raise FileValidationError(
                "Invalid filename."
            )

        if not file_name.strip():

            raise FileValidationError(
                "Filename cannot be empty."
            )

        if len(file_name) > self.max_filename_length:

            raise FileValidationError(
                "Filename exceeds the permitted length."
            )

        if file_name != file_name.strip():

            raise FileValidationError(
                "Filename contains invalid surrounding spaces."
            )

        if re.search(
            r'[\x00-\x1f\x7f<>:"/\\|?*]',
            file_name,
        ):

            raise FileValidationError(
                "Filename contains unsafe characters."
            )

        if file_name.startswith("."):

            raise FileValidationError(
                "Hidden filenames are not permitted."
            )

        if file_name.endswith("."):

            raise FileValidationError(
                "Filename cannot end with a period."
            )

        reserved_name = (
            file_name.split(".")[0].rstrip().upper()
        )

        if reserved_name in self.WINDOWS_RESERVED_NAMES:

            raise FileValidationError(
                "Filename uses a reserved system name."
            )

        extension = (
            PureWindowsPath(file_name)
            .suffix
            .lower()
            .lstrip(".")
        )

        if extension not in self.SUPPORTED_TYPES:

            raise UnsupportedFileTypeError(
                "Unsupported document format."
            )

        return extension

    # --------------------------------------------------
    # File size validation
    # --------------------------------------------------

    def _validate_size(
        self,
        content: bytes,
    ) -> None:

        if not isinstance(content, bytes):

            raise FileValidationError(
                "File content must be provided as bytes."
            )

        if not content:

            raise EmptyFileError()

        if len(content) > self.max_upload_bytes:

            raise FileSizeLimitError(
                "The uploaded file exceeds the permitted size.",
                details={
                    "file_size": len(content),
                    "max_size": self.max_upload_bytes,
                },
            )

    # --------------------------------------------------
    # PDF validation
    # --------------------------------------------------

    def _validate_pdf(
        self,
        content: bytes,
    ) -> None:

        if not content.startswith(b"%PDF-"):

            raise FileValidationError(
                "File content does not match the PDF format."
            )

        try:

            with pymupdf.open(
                stream=content,
                filetype="pdf",
            ) as document:

                if document.needs_pass or document.is_encrypted:

                    raise FileValidationError(
                        "Password-protected PDFs are not supported."
                    )

                if document.page_count < 1:

                    raise FileValidationError(
                        "The PDF contains no pages."
                    )

                if document.is_repaired:

                    raise FileValidationError(
                        "The PDF is damaged or requires repair."
                    )

        except FileValidationError:

            raise

        except Exception as exc:

            raise FileValidationError(
                "The PDF document is invalid or corrupted."
            ) from exc

    # --------------------------------------------------
    # Office archive validation
    # --------------------------------------------------

    def _validate_office_archive(
        self,
        content: bytes,
        file_type: str,
    ) -> None:

        if not content.startswith(b"PK\x03\x04"):

            raise FileValidationError(
                "File content does not match the Office format."
            )

        try:

            with zipfile.ZipFile(
                BytesIO(content)
            ) as archive:

                entries = archive.infolist()

                if len(entries) > self.max_archive_entries:

                    raise FileValidationError(
                        "Office archive contains too many entries."
                    )

                total_size = 0
                names = set()
                part_keys = set()

                for entry in entries:
                    name = entry.filename
                    # Keep exact names for required parts, but reject ambiguous
                    # separators and collisions across case-insensitive readers.
                    part = name.removesuffix("/")
                    if (
                        entry.orig_filename != name
                        or "\\" in name
                        or ":" in name
                        or any(segment in {"", ".", ".."} for segment in part.split("/"))
                    ):
                        raise FileValidationError(
                            "Office archive contains unsafe paths."
                        )

                    key = part.casefold()
                    if key in part_keys:
                        raise FileValidationError(
                            "Office archive contains duplicate entries."
                        )
                    part_keys.add(key)
                    names.add(name)

                    if entry.flag_bits & 0x1:

                        raise FileValidationError(
                            "Encrypted Office archives are unsupported."
                        )

                    total_size += entry.file_size

                    if total_size > self.max_archive_bytes:

                        raise FileValidationError(
                            "Office archive exceeds the expansion limit."
                        )

                    if entry.file_size > 0:

                        ratio = (
                            entry.file_size
                            / max(entry.compress_size, 1)
                        )

                        if ratio > self.max_compression_ratio:

                            raise FileValidationError(
                                "Office archive exceeds the "
                                "compression ratio limit."
                            )

                required_entries = {
                    "[Content_Types].xml",
                    "_rels/.rels",
                }

                if file_type == "docx":

                    required_entries.add(
                        "word/document.xml"
                    )

                elif file_type == "xlsx":

                    required_entries.add(
                        "xl/workbook.xml"
                    )

                elif file_type == "pptx":
                    required_entries.update({
                        "ppt/presentation.xml",
                        "ppt/_rels/presentation.xml.rels",
                    })

                if not required_entries.issubset(names):

                    raise FileValidationError(
                        "Office document structure is invalid."
                    )

                if any(
                    name.lower().endswith("vbaproject.bin")
                    for name in names
                ):

                    raise FileValidationError(
                        "Macro-enabled documents are not supported."
                    )

                if archive.testzip() is not None:

                    raise FileValidationError(
                        "Office archive contains corrupted entries."
                    )

        except FileValidationError:

            raise

        except Exception as exc:

            raise FileValidationError(
                "The Office document archive is invalid."
            ) from exc

    # --------------------------------------------------
    # Word document validation
    # --------------------------------------------------

    def _validate_docx(
        self,
        content: bytes,
    ) -> None:

        self._validate_office_archive(
            content,
            "docx",
        )

        try:

            Document(BytesIO(content))

        except Exception as exc:

            raise FileValidationError(
                "The Word document is invalid or corrupted."
            ) from exc

    # --------------------------------------------------
    # Excel document validation
    # --------------------------------------------------

    def _validate_xlsx(
        self,
        content: bytes,
    ) -> None:

        self._validate_office_archive(
            content,
            "xlsx",
        )

        try:

            workbook = load_workbook(
                BytesIO(content),
                read_only=True,
                data_only=True,
                keep_links=False,
            )

            try:

                if not workbook.sheetnames:

                    raise FileValidationError(
                        "The workbook contains no worksheets."
                    )

            finally:

                workbook.close()

        except FileValidationError:

            raise

        except Exception as exc:

            raise FileValidationError(
                "The Excel document is invalid or corrupted."
            ) from exc

    # --------------------------------------------------
    # Public validation method
    # --------------------------------------------------

    def _validate_pptx(self, content: bytes) -> None:
        self._validate_office_archive(content, "pptx")
        validate_presentation(content)

    _validate_png = staticmethod(validate_png)
    _validate_jpg = _validate_jpeg = staticmethod(validate_jpeg)
    _validate_tif = _validate_tiff = staticmethod(validate_tiff)
    _validate_txt = staticmethod(validate_txt)
    _validate_csv = staticmethod(validate_csv)

    def validate(
        self,
        file_name: str,
        content: bytes,
    ) -> ValidatedFile:

        try:

            file_type = self._validate_filename(
                file_name
            )

            self._validate_size(content)

            validators = {
                "png": self._validate_png,
                "jpg": self._validate_jpg,
                "jpeg": self._validate_jpeg,
                "tif": self._validate_tif,
                "tiff": self._validate_tiff,
                "txt": self._validate_txt,
                "csv": self._validate_csv,
                "pptx": self._validate_pptx,
                "pdf": self._validate_pdf,
                "docx": self._validate_docx,
                "xlsx": self._validate_xlsx,
            }
            validator = validators.get(file_type)
            if validator is None:
                raise UnsupportedFileTypeError("No validator for this file type.")
            validator(content)

            file_hash = hashlib.sha256(
                content
            ).hexdigest()

            validated_file = ValidatedFile(
                file_name=file_name,
                file_type=file_type,
                file_size=len(content),
                file_hash=file_hash,
                mime_type=self.SUPPORTED_TYPES[file_type],
            )

            logger.info(
                "File validation successful: "
                "file_type=%s size_bytes=%s",
                validated_file.file_type,
                validated_file.file_size,
            )

            return validated_file

        except FileValidationError as exc:

            logger.warning(
                "File validation rejected: error_code=%s",
                exc.error_code,
            )

            raise
