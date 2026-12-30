
import json

from io import BytesIO

import pymupdf

from docx import Document
from openpyxl import Workbook

from backend.core.logging_config import (
    configure_logging,
    shutdown_logging,
)

from backend.services.file_validation_service import (
    FileValidationService,
)


def create_pdf():

    with pymupdf.open() as document:

        page = document.new_page()

        page.insert_text(
            (72, 72),
            "Minimum 500 TB usable storage capacity",
        )

        return document.tobytes()


def create_docx():

    document = Document()

    document.add_heading(
        "Technical Requirements",
        level=1,
    )

    document.add_paragraph(
        "Minimum 25 GbE connectivity."
    )

    buffer = BytesIO()

    document.save(buffer)

    return buffer.getvalue()


def create_xlsx():

    workbook = Workbook()

    try:

        sheet = workbook.active

        sheet.append([
            "Requirement",
            "Required Specification",
        ])

        sheet.append([
            "Storage Capacity",
            "500 TB",
        ])

        buffer = BytesIO()

        workbook.save(buffer)

        return buffer.getvalue()

    finally:

        workbook.close()


def main():

    configure_logging()

    service = FileValidationService()

    documents = {
        "sample_rfp.pdf": create_pdf(),
        "sample_datasheet.docx": create_docx(),
        "sample_compliance.xlsx": create_xlsx(),
    }

    try:

        for file_name, content in documents.items():

            print("\nValidating:", file_name)

            result = service.validate(
                file_name=file_name,
                content=content,
            )

            print(
                json.dumps(
                    result.model_dump(),
                    indent=4,
                )
            )

        print("\nAll three documents validated successfully.")

    finally:

        shutdown_logging()


if __name__ == "__main__":

    main()
