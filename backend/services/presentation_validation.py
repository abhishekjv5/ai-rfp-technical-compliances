"""PowerPoint checks after the shared Office archive limits and CRC checks."""

import re
from io import BytesIO
from zipfile import ZipFile

from lxml import etree
from pptx import Presentation

from backend.core.exceptions import FileValidationError

MAX_XML_BYTES = 16 * 1024 * 1024
_BLOCKED = ("macroenabled", "vbaproject", "activex", "oleobject")
_PRINTER = re.compile(r"ppt/printersettings/printersettings[0-9]+\.bin")


def _check_xml(data: bytes, name: str) -> None:
    parser = etree.XMLParser(resolve_entities=False, load_dtd=False, no_network=True)
    root = etree.fromstring(data, parser)
    if root.getroottree().docinfo.doctype:
        raise FileValidationError("Presentation XML cannot contain a DTD.")
    for node in root.iter(etree.Element):
        tag = etree.QName(node).localname.lower()
        if tag in {"oleobj", "control"}:
            raise FileValidationError("Embedded objects are unsupported.")
        if name == "[content_types].xml":
            kind = node.get("ContentType", "").lower()
            if any(token in kind for token in _BLOCKED):
                raise FileValidationError("Active content is unsupported.")
        if name.endswith(".rels"):
            kind = node.get("Type", "").lower()
            if node.get("TargetMode", "Internal").lower() != "internal":
                raise FileValidationError("External PowerPoint links are unsupported.")
            if kind.endswith(("/package", "/control")) or any(t in kind for t in _BLOCKED):
                raise FileValidationError("Embedded packages are unsupported.")


def validate_presentation(content: bytes) -> None:
    try:
        with ZipFile(BytesIO(content)) as archive:
            for entry in archive.infolist():
                name = entry.filename.casefold()
                if entry.is_dir():
                    continue
                if name.startswith(("ppt/embeddings/", "ppt/activex/", "customui/")):
                    raise FileValidationError("Embedded PowerPoint content is unsupported.")
                if name.endswith((".xml", ".rels")):
                    if entry.file_size > MAX_XML_BYTES:
                        raise FileValidationError("PowerPoint XML part exceeds the size limit.")
                    _check_xml(archive.read(entry), name)
                elif not (_PRINTER.fullmatch(name) or name.endswith(
                    (".jpg", ".jpeg", ".png", ".gif", ".bmp", ".emf", ".wmf", ".tif", ".tiff")
                )):
                    raise FileValidationError("Unsupported PowerPoint package part.")

        deck = Presentation(BytesIO(content))
        if not len(deck.slides):
            raise FileValidationError("Presentation must contain at least one slide.")
        for slide in deck.slides:
            if slide.element.tag != "{http://schemas.openxmlformats.org/presentationml/2006/main}sld":
                raise FileValidationError("Invalid PowerPoint slide.")
            len(slide.shapes)
    except FileValidationError:
        raise
    except Exception as exc:
        raise FileValidationError("Invalid or corrupted PowerPoint presentation.") from exc
