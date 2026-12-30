
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import pymupdf
import pytest

from sqlalchemy import (
    delete,
    select,
    func,
    text,
)

from sqlalchemy.orm import sessionmaker

from backend.core.exceptions import (
    DuplicateResourceError,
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


pytestmark = [
    pytest.mark.integration,
    pytest.mark.concurrency,
]


# ==================================================
# Generate genuine PDF
# ==================================================


def generate_pdf(message):

    with pymupdf.open() as document:

        page = document.new_page()

        page.insert_text(
            (72, 72),
            message,
        )

        return document.tobytes()


# ==================================================
# Independent database session factory
# ==================================================


@pytest.fixture
def concurrent_session_factory(test_engine):

    with test_engine.connect() as connection:

        database_name = connection.execute(
            text("SELECT current_database()")
        ).scalar_one()

        assert database_name == "rfpdb_test"

    return sessionmaker(
        bind=test_engine,
        autoflush=False,
        expire_on_commit=False,
    )


# ==================================================
# Committed test project with targeted cleanup
# ==================================================


@pytest.fixture
def committed_project(
    test_engine,
    concurrent_session_factory,
):

    reference = f"CONCURRENT-RFP-{uuid4().hex}"

    service = ProjectService(
        session_factory=concurrent_session_factory,
    )

    try:

        project = service.create_project(
            ProjectCreate(
                name="Concurrent Upload Test",
                customer_name="Synthetic Test Customer",
                rfp_reference=reference,
            )
        )

        yield project

    finally:

        with test_engine.begin() as connection:

            project_ids = select(
                Project.id
            ).where(
                Project.rfp_reference == reference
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
                    Project.rfp_reference == reference
                )
            )


# ==================================================
# Helper: count committed documents
# ==================================================


def count_documents(
    engine,
    project_id,
):

    with engine.connect() as connection:

        return connection.execute(
            select(func.count())
            .select_from(RFPDocument)
            .where(
                RFPDocument.project_id == project_id
            )
        ).scalar_one()


# ==================================================
# Helper: execute concurrent uploads
# ==================================================


def execute_uploads(
    session_factory,
    upload_directory,
    project_id,
    contents,
):

    barrier = Barrier(2)

    def worker(index, content):

        storage_service = FileStorageService(
            upload_dir=upload_directory,
        )

        service = RFPDocumentService(
            session_factory=session_factory,
            file_storage_service=storage_service,
        )

        request = RFPDocumentUpload(
            project_id=project_id,
            file_name=f"Employee_{index}_RFP.pdf",
            content=content,
        )

        barrier.wait(timeout=15)

        try:

            response = service.upload_document(
                request
            )

            return "success", response.id

        except DuplicateResourceError:

            return "duplicate", None

    with ThreadPoolExecutor(
        max_workers=2
    ) as executor:

        futures = [
            executor.submit(
                worker,
                index,
                content,
            )
            for index, content in enumerate(
                contents,
                start=1,
            )
        ]

        return [
            future.result(timeout=60)
            for future in futures
        ]


# ==================================================
# Test 1: Concurrent identical uploads
# ==================================================


def test_concurrent_identical_uploads(
    test_engine,
    concurrent_session_factory,
    committed_project,
    tmp_path,
):

    content = generate_pdf(
        "Enterprise storage capacity: 100 TB"
    )

    upload_directory = tmp_path / "uploads"

    results = execute_uploads(
        concurrent_session_factory,
        upload_directory,
        committed_project.id,
        [content, content],
    )

    statuses = [
        status
        for status, document_id in results
    ]

    assert statuses.count("success") == 1

    assert statuses.count("duplicate") == 1

    assert count_documents(
        test_engine,
        committed_project.id,
    ) == 1

    files = list(
        (upload_directory / "rfp").rglob("*.pdf")
    )

    assert len(files) == 1

    assert files[0].read_bytes() == content

    successful_id = next(
        document_id
        for status, document_id in results
        if status == "success"
    )

    assert files[0].stem == str(successful_id)


# ==================================================
# Test 2: Concurrent different uploads
# ==================================================


def test_concurrent_different_uploads(
    test_engine,
    concurrent_session_factory,
    committed_project,
    tmp_path,
):

    first_content = generate_pdf(
        "Enterprise storage capacity: 100 TB"
    )

    second_content = generate_pdf(
        "Enterprise storage capacity: 200 TB"
    )

    upload_directory = tmp_path / "uploads"

    results = execute_uploads(
        concurrent_session_factory,
        upload_directory,
        committed_project.id,
        [
            first_content,
            second_content,
        ],
    )

    assert all(
        status == "success"
        for status, document_id in results
    )

    document_ids = {
        document_id
        for status, document_id in results
    }

    assert len(document_ids) == 2

    assert count_documents(
        test_engine,
        committed_project.id,
    ) == 2

    files = list(
        (upload_directory / "rfp").rglob("*.pdf")
    )

    assert len(files) == 2

    stored_contents = {
        path.read_bytes()
        for path in files
    }

    assert stored_contents == {
        first_content,
        second_content,
    }
