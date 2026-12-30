
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

import pymupdf

from docx import Document
from openpyxl import Workbook

from sqlalchemy import (
    create_engine,
    select,
    delete,
    func,
    text,
)

from sqlalchemy.orm import sessionmaker

from backend.core.config import settings

from backend.core.exceptions import (
    DuplicateResourceError,
    InvalidStateError,
)

from backend.core.logging_config import (
    configure_logging,
    shutdown_logging,
)

from backend.models.project import Project
from backend.models.rfp_document import RFPDocument

from backend.schemas.project import ProjectCreate

from backend.schemas.rfp_document import (
    RFPDocumentUpload,
)

from backend.services.project_service import (
    ProjectService,
)

from backend.services.rfp_document_service import (
    RFPDocumentService,
)

from backend.services.file_storage_service import (
    FileStorageService,
)


TEST_DATABASE_NAME = "rfpdb_test"


# ==================================================
# Display verification section
# ==================================================


def heading(title):

    print("\n" + "=" * 65)
    print(title)
    print("=" * 65)


# ==================================================
# Generate sample PDF
# ==================================================


def create_pdf(destination: Path):

    with pymupdf.open() as document:

        page = document.new_page()

        lines = [
            "ABC Enterprise Ltd.",
            "Enterprise Storage Infrastructure RFP",
            "",
            "Technical Requirements",
            "",
            "REQ-001: Minimum usable capacity: 100 TB",
            "REQ-002: All-flash storage architecture",
            "REQ-003: Dual redundant controllers",
            "REQ-004: 32 Gbps Fibre Channel connectivity",
            "REQ-005: Minimum availability: 99.999%",
            "REQ-006: Minimum warranty: 5 years",
        ]

        y = 72

        for line in lines:

            page.insert_text(
                (72, y),
                line,
                fontsize=11,
            )

            y += 25

        document.save(
            str(destination)
        )


# ==================================================
# Generate sample Word document
# ==================================================


def create_docx(destination: Path):

    document = Document()

    document.add_heading(
        "Enterprise Storage Modernization",
        level=0,
    )

    document.add_heading(
        "Scope of Work",
        level=1,
    )

    document.add_paragraph(
        "The selected vendor shall supply, install, "
        "configure and commission the proposed "
        "enterprise storage infrastructure."
    )

    document.add_heading(
        "Implementation Requirements",
        level=2,
    )

    requirements = [
        "Installation and configuration of storage arrays.",
        "Integration with existing SAN infrastructure.",
        "Data migration from existing storage systems.",
        "High availability and failover configuration.",
        "Administrator training and documentation.",
        "Five years of technical support.",
    ]

    for requirement in requirements:

        document.add_paragraph(
            requirement,
            style="List Bullet",
        )

    document.save(
        str(destination)
    )


# ==================================================
# Generate sample Excel document
# ==================================================


def create_xlsx(destination: Path):

    workbook = Workbook()

    try:

        worksheet = workbook.active

        worksheet.title = "Technical Specifications"

        worksheet.append([
            "Requirement ID",
            "Category",
            "Specification",
            "Required Value",
            "Priority",
        ])

        requirements = [
            [
                "REQ-001",
                "Capacity",
                "Usable storage",
                "100 TB",
                "Mandatory",
            ],
            [
                "REQ-002",
                "Architecture",
                "Storage type",
                "All-flash",
                "Mandatory",
            ],
            [
                "REQ-003",
                "Controller",
                "Redundancy",
                "Dual controllers",
                "Mandatory",
            ],
            [
                "REQ-004",
                "Connectivity",
                "Fibre Channel",
                "32 Gbps",
                "Mandatory",
            ],
            [
                "REQ-005",
                "Availability",
                "System availability",
                "99.999%",
                "Mandatory",
            ],
            [
                "REQ-006",
                "Support",
                "Warranty",
                "5 years",
                "Mandatory",
            ],
        ]

        for requirement in requirements:

            worksheet.append(
                requirement
            )

        worksheet.freeze_panes = "A2"

        workbook.save(
            str(destination)
        )

    finally:

        workbook.close()


# ==================================================
# Database record counts
# ==================================================


def get_database_counts(engine):

    with engine.connect() as connection:

        project_count = connection.execute(
            select(func.count()).select_from(Project)
        ).scalar_one()

        document_count = connection.execute(
            select(func.count()).select_from(RFPDocument)
        ).scalar_one()

    return project_count, document_count


# ==================================================
# Main practical verification
# ==================================================


def main():

    configure_logging()

    engine = create_engine(
        settings.database_url.set(
            database=TEST_DATABASE_NAME
        ),
        pool_pre_ping=True,
        echo=False,
    )

    session_factory = sessionmaker(
        bind=engine,
        autoflush=False,
        expire_on_commit=False,
    )

    verification_reference = (
        f"RFP-VERIFY-{uuid4().hex}"
    )

    try:

        # ----------------------------------------------
        # Step 1: Confirm safe database
        # ----------------------------------------------

        heading("STEP 1 - VERIFY DATABASE ENVIRONMENT")

        with engine.connect() as connection:

            database_name = connection.execute(
                text("SELECT current_database()")
            ).scalar_one()

        if database_name != TEST_DATABASE_NAME:

            raise RuntimeError(
                f"Unsafe verification database: "
                f"{database_name}"
            )

        initial_counts = get_database_counts(
            engine
        )

        print("Database:", database_name)

        print(
            "Initial project count:",
            initial_counts[0],
        )

        print(
            "Initial document count:",
            initial_counts[1],
        )

        with TemporaryDirectory(
            prefix="rfp-service-verification-"
        ) as temporary_directory:

            workspace = Path(
                temporary_directory
            )

            source_directory = workspace / "source"

            upload_directory = workspace / "uploads"

            download_directory = workspace / "downloads"

            source_directory.mkdir()

            download_directory.mkdir()

            storage_service = FileStorageService(
                upload_dir=upload_directory,
            )

            project_service = ProjectService(
                session_factory=session_factory,
            )

            document_service = RFPDocumentService(
                session_factory=session_factory,
                file_storage_service=storage_service,
            )

            try:

                # --------------------------------------
                # Step 2: Create project
                # --------------------------------------

                heading("STEP 2 - CREATE CUSTOMER PROJECT")

                project = project_service.create_project(
                    ProjectCreate(
                        name=(
                            "Enterprise Storage "
                            "Infrastructure Modernization"
                        ),
                        customer_name="ABC Enterprise Ltd.",
                        rfp_reference=verification_reference,
                        description=(
                            "Practical RFP document "
                            "service verification."
                        ),
                    )
                )

                print("Project ID:", project.id)

                print("Project name:", project.name)

                print("Customer:", project.customer_name)

                print("Status:", project.status)

                assert project.status == "draft"

                # --------------------------------------
                # Step 3: Generate documents
                # --------------------------------------

                heading("STEP 3 - GENERATE SAMPLE DOCUMENTS")

                pdf_path = (
                    source_directory
                    / "Enterprise_Storage_RFP.pdf"
                )

                docx_path = (
                    source_directory
                    / "Scope_of_Work.docx"
                )

                xlsx_path = (
                    source_directory
                    / "Technical_Specifications.xlsx"
                )

                create_pdf(pdf_path)

                create_docx(docx_path)

                create_xlsx(xlsx_path)

                source_files = [
                    pdf_path,
                    docx_path,
                    xlsx_path,
                ]

                for source_file in source_files:

                    print(
                        f"{source_file.name}: "
                        f"{source_file.stat().st_size} bytes"
                    )

                # --------------------------------------
                # Step 4: Upload all documents
                # --------------------------------------

                heading("STEP 4 - UPLOAD DOCUMENTS")

                uploaded_documents = []

                for source_file in source_files:

                    content = source_file.read_bytes()

                    request = RFPDocumentUpload(
                        project_id=project.id,
                        file_name=source_file.name,
                        content=content,
                    )

                    response = (
                        document_service.upload_document(
                            request
                        )
                    )

                    assert response.status == "uploaded"

                    assert response.file_size == len(
                        content
                    )

                    assert response.file_hash == sha256(
                        content
                    ).hexdigest()

                    uploaded_documents.append(
                        response
                    )

                    print("\nUploaded:", response.file_name)

                    print("Document ID:", response.id)

                    print("File type:", response.file_type)

                    print("File size:", response.file_size)

                    print("SHA-256:", response.file_hash)

                    print("Status:", response.status)

                # --------------------------------------
                # Step 5: Inspect physical storage
                # --------------------------------------

                heading("STEP 5 - INSPECT PHYSICAL STORAGE")

                for document in uploaded_documents:

                    physical_path = (
                        upload_directory
                        / "rfp"
                        / str(project.id)
                        / (
                            f"{document.id}."
                            f"{document.file_type}"
                        )
                    )

                    assert physical_path.is_file()

                    assert physical_path.stat().st_size == (
                        document.file_size
                    )

                    print(
                        physical_path.relative_to(
                            upload_directory
                        )
                    )

                physical_files = [
                    path
                    for path in (
                        upload_directory / "rfp"
                    ).rglob("*")
                    if path.is_file()
                ]

                assert len(physical_files) == 3

                print("Physical files:", len(physical_files))

                # --------------------------------------
                # Step 6: Verify committed DB records
                # --------------------------------------

                heading("STEP 6 - VERIFY COMMITTED RECORDS")

                with engine.connect() as connection:

                    records = connection.execute(
                        select(
                            RFPDocument.id,
                            RFPDocument.file_name,
                            RFPDocument.file_path,
                            RFPDocument.status,
                        ).where(
                            RFPDocument.project_id
                            == project.id
                        )
                    ).mappings().all()

                assert len(records) == 3

                for record in records:

                    print("\nDocument:", record["file_name"])

                    print("ID:", record["id"])

                    print("Path:", record["file_path"])

                    print("Status:", record["status"])

                print(
                    "\nIndependent database connection "
                    "confirmed all three committed records."
                )

                # --------------------------------------
                # Step 7: Reject duplicate content
                # --------------------------------------

                heading("STEP 7 - VERIFY DUPLICATE PROTECTION")

                try:

                    document_service.upload_document(
                        RFPDocumentUpload(
                            project_id=project.id,
                            file_name="Renamed_RFP.pdf",
                            content=pdf_path.read_bytes(),
                        )
                    )

                except DuplicateResourceError as error:

                    print(
                        "Duplicate correctly rejected:",
                        error,
                    )

                else:

                    raise AssertionError(
                        "Duplicate upload was accepted."
                    )

                # --------------------------------------
                # Step 8: List documents and statistics
                # --------------------------------------

                heading("STEP 8 - LIST DOCUMENTS AND SUMMARY")

                result = (
                    document_service.list_project_documents(
                        project.id
                    )
                )

                assert result.total == 3

                for document in result.items:

                    print(
                        document.file_name,
                        "|",
                        document.status,
                    )

                summary = (
                    document_service.get_document_summary(
                        project.id
                    )
                )

                assert summary.total == 3

                assert summary.uploaded == 3

                assert summary.processed == 0

                print("\nUploaded:", summary.uploaded)

                print("Processing:", summary.processing)

                print("Processed:", summary.processed)

                print("Failed:", summary.failed)

                print("Total:", summary.total)

                print(
                    "Processing progress:",
                    f"{summary.processing_progress:.2f}%",
                )

                # --------------------------------------
                # Step 9: Verify pagination and filtering
                # --------------------------------------

                heading("STEP 9 - VERIFY PAGINATION")

                first_page = (
                    document_service.get_documents_by_status(
                        project_id=project.id,
                        status="uploaded",
                        offset=0,
                        limit=2,
                    )
                )

                second_page = (
                    document_service.get_documents_by_status(
                        project_id=project.id,
                        status="uploaded",
                        offset=2,
                        limit=2,
                    )
                )

                assert first_page.total == 3

                assert second_page.total == 3

                assert len(first_page.items) == 2

                assert len(second_page.items) == 1

                assert first_page.has_more is True

                assert second_page.has_more is False

                first_ids = {
                    item.id
                    for item in first_page.items
                }

                second_ids = {
                    item.id
                    for item in second_page.items
                }

                assert first_ids.isdisjoint(
                    second_ids
                )

                print(
                    "Page 1:",
                    len(first_page.items),
                    "documents",
                )

                print(
                    "Page 2:",
                    len(second_page.items),
                    "documents",
                )

                print("Total matching:", first_page.total)

                # --------------------------------------
                # Step 10: Download original documents
                # --------------------------------------

                heading("STEP 10 - DOWNLOAD DOCUMENTS")

                for document in uploaded_documents:

                    download = (
                        document_service.download_document(
                            document.id
                        )
                    )

                    destination = (
                        download_directory
                        / download.file_name
                    )

                    destination.write_bytes(
                        download.content
                    )

                    original = (
                        source_directory
                        / download.file_name
                    )

                    assert destination.read_bytes() == (
                        original.read_bytes()
                    )

                    print(
                        download.file_name,
                        "|",
                        download.mime_type,
                        "|",
                        "Original bytes verified",
                    )

                # --------------------------------------
                # Step 11: Verify document integrity
                # --------------------------------------

                heading("STEP 11 - VERIFY DOCUMENT INTEGRITY")

                for document in uploaded_documents:

                    integrity = (
                        document_service.verify_document_integrity(
                            document.id
                        )
                    )

                    assert integrity.file_exists is True

                    assert integrity.is_valid is True

                    print(
                        document.file_name,
                        "|",
                        "VALID",
                    )

                # --------------------------------------
                # Step 12: Detect modified content
                # --------------------------------------

                heading("STEP 12 - DETECT MODIFIED CONTENT")

                pdf_document = uploaded_documents[0]

                physical_pdf = (
                    upload_directory
                    / "rfp"
                    / str(project.id)
                    / f"{pdf_document.id}.pdf"
                )

                original_content = (
                    physical_pdf.read_bytes()
                )

                modified_content = bytearray(
                    original_content
                )

                modified_content[-1] ^= 1

                try:

                    physical_pdf.write_bytes(
                        bytes(modified_content)
                    )

                    integrity = (
                        document_service.verify_document_integrity(
                            pdf_document.id
                        )
                    )

                    assert integrity.file_exists is True

                    assert integrity.is_valid is False

                    print("Modified content detected.")

                    print("Reason:", integrity.message)

                finally:

                    physical_pdf.write_bytes(
                        original_content
                    )

                restored_integrity = (
                    document_service.verify_document_integrity(
                        pdf_document.id
                    )
                )

                assert restored_integrity.is_valid is True

                print("Original content restored.")

                # --------------------------------------
                # Step 13: Verify project status rules
                # --------------------------------------

                heading("STEP 13 - VERIFY ARCHIVED PROJECT RULE")

                archived_project = (
                    project_service.archive_project(
                        project.id
                    )
                )

                assert archived_project.status == "archived"

                try:

                    document_service.upload_document(
                        RFPDocumentUpload(
                            project_id=project.id,
                            file_name="Additional_RFP.pdf",
                            content=pdf_path.read_bytes(),
                        )
                    )

                except InvalidStateError as error:

                    print(
                        "Archived project upload rejected:",
                        error,
                    )

                else:

                    raise AssertionError(
                        "Archived project accepted an upload."
                    )

                download = (
                    document_service.download_document(
                        pdf_document.id
                    )
                )

                assert download.content == original_content

                print(
                    "Historical document download "
                    "remains available."
                )

                final_summary = (
                    document_service.get_document_summary(
                        project.id
                    )
                )

                assert final_summary.total == 3

                assert len([
                    path
                    for path in (
                        upload_directory / "rfp"
                    ).rglob("*")
                    if path.is_file()
                ]) == 3

                heading("BUSINESS WORKFLOW VERIFIED")

                print("All 13 verification steps passed.")

                print("Temporary workspace:", workspace)

                print(
                    "Documents will be removed during cleanup."
                )

            finally:

                # --------------------------------------
                # Remove only this verification project
                # and its associated document records.
                # --------------------------------------

                heading("STEP 14 - CLEANUP VERIFICATION DATA")

                with engine.begin() as connection:

                    project_ids = select(
                        Project.id
                    ).where(
                        Project.rfp_reference
                        == verification_reference
                    )

                    connection.execute(
                        delete(RFPDocument).where(
                            RFPDocument.project_id.in_(
                                project_ids
                            )
                        )
                    )

                    connection.execute(
                        delete(Project).where(
                            Project.rfp_reference
                            == verification_reference
                        )
                    )

                print(
                    "Verification database records removed."
                )

        # TemporaryDirectory has removed the workspace.

        final_counts = get_database_counts(
            engine
        )

        print(
            "Temporary physical files removed."
        )

        print(
            "Final project count:",
            final_counts[0],
        )

        print(
            "Final document count:",
            final_counts[1],
        )

        assert final_counts == initial_counts

        heading("FINAL VERIFICATION RESULT")

        print("RFP Document Service: SUCCESS")

        print("PDF upload: VERIFIED")

        print("DOCX upload: VERIFIED")

        print("XLSX upload: VERIFIED")

        print("Database commit: VERIFIED")

        print("Duplicate protection: VERIFIED")

        print("Pagination: VERIFIED")

        print("Document download: VERIFIED")

        print("Integrity verification: VERIFIED")

        print("Project status rules: VERIFIED")

        print("Verification cleanup: VERIFIED")

    finally:

        engine.dispose()

        shutdown_logging()


if __name__ == "__main__":

    main()
