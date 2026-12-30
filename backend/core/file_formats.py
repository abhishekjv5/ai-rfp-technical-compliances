"""Shared format policy for RFP and OEM documents."""

from types import MappingProxyType
from typing import Literal, Mapping

FileType = Literal["pdf", "docx", "xlsx", "txt", "csv", "pptx", "png", "jpg", "jpeg", "tif", "tiff"]

MIME_TYPES: Mapping[FileType, str] = MappingProxyType({
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "tif": "image/tiff",
    "tiff": "image/tiff",
    "txt": "text/plain",
    "csv": "text/csv",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
})

UPLOAD_TYPES = frozenset(MIME_TYPES)
