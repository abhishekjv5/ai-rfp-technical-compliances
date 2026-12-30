
import os

from pathlib import Path
from uuid import UUID, uuid4

import pymupdf
import pytest

from backend.core.exceptions import (
    FileStorageError,
    FileValidationError,
    ResourceNotFoundError,
)

from backend.schemas.file import StoredFile

from backend.services.file_validation_service import (
    FileValidationService,
)

from backend.services.file_storage_service import (
    FileStorageService,
)


pytestmark = pytest.mark.unit


# ==================================================
# Fixtures
# ==================================================


@pytest.fixture
def storage_service(tmp_path):

    return FileStorageService(
        upload_dir=tmp_path / "uploads",
    )


@pytest.fixture(scope="module")
def pdf_content():

    with pymupdf.open() as document:

        page = document.new_page()

        page.insert_text(
            (72, 72),
            "Minimum 500 TB usable storage capacity.",
        )

        return document.tobytes()


@pytest.fixture
def validated_file(pdf_content):

    service = FileValidationService()

    return service.validate(
        file_name="enterprise_rfp.pdf",
        content=pdf_content,
    )


@pytest.fixture
def owner_id():

    return uuid4()


@pytest.fixture
def stored_file(
    storage_service,
    validated_file,
    pdf_content,
    owner_id,
):

    return storage_service.save_file(
        validated_file=validated_file,
        content=pdf_content,
        document_category="rfp",
        owner_id=owner_id,
    )


def create_missing_path():

    return f"rfp/{uuid4()}/{uuid4()}.pdf"


# ==================================================
# Storage initialization tests
# ==================================================


def test_storage_root_created(storage_service):

    assert storage_service.storage_root.exists()

    assert storage_service.storage_root.is_dir()


def test_category_directories_created(storage_service):

    assert (
        storage_service.storage_root / "rfp"
    ).is_dir()

    assert (
        storage_service.storage_root / "oem"
    ).is_dir()


def test_storage_initialization_failure(tmp_path):

    invalid_root = tmp_path / "invalid_root"

    invalid_root.write_text("Not a directory")

    with pytest.raises(FileStorageError):

        FileStorageService(
            upload_dir=invalid_root,
        )


# ==================================================
# File storage tests
# ==================================================


@pytest.mark.parametrize(
    "category",
    ["rfp", "oem"],
)
def test_save_document(
    storage_service,
    validated_file,
    pdf_content,
    owner_id,
    category,
):

    result = storage_service.save_file(
        validated_file=validated_file,
        content=pdf_content,
        document_category=category,
        owner_id=owner_id,
    )

    assert isinstance(result, StoredFile)

    assert isinstance(result.document_id, UUID)

    assert result.owner_id == owner_id

    assert result.document_category == category

    expected_path = (
        f"{category}/{owner_id}/"
        f"{result.document_id}.pdf"
    )

    assert result.file_path == expected_path

    physical_path = (
        storage_service.storage_root
        / result.file_path
    )

    assert physical_path.is_file()

    assert physical_path.read_bytes() == pdf_content


def test_original_metadata_preserved(
    stored_file,
    validated_file,
):

    assert (
        stored_file.file_name
        == validated_file.file_name
    )

    assert (
        stored_file.file_type
        == validated_file.file_type
    )

    assert (
        stored_file.file_size
        == validated_file.file_size
    )

    assert (
        stored_file.file_hash
        == validated_file.file_hash
    )

    assert (
        stored_file.mime_type
        == validated_file.mime_type
    )


def test_unique_document_identifiers(
    storage_service,
    validated_file,
    pdf_content,
    owner_id,
):

    first = storage_service.save_file(
        validated_file,
        pdf_content,
        "rfp",
        owner_id,
    )

    second = storage_service.save_file(
        validated_file,
        pdf_content,
        "rfp",
        owner_id,
    )

    assert first.document_id != second.document_id

    assert first.file_path != second.file_path

    assert storage_service.file_exists(
        first.file_path
    )

    assert storage_service.file_exists(
        second.file_path
    )


def test_different_owner_directories(
    storage_service,
    validated_file,
    pdf_content,
):

    first_owner = uuid4()

    second_owner = uuid4()

    first = storage_service.save_file(
        validated_file,
        pdf_content,
        "rfp",
        first_owner,
    )

    second = storage_service.save_file(
        validated_file,
        pdf_content,
        "rfp",
        second_owner,
    )

    first_path = (
        storage_service.storage_root
        / first.file_path
    )

    second_path = (
        storage_service.storage_root
        / second.file_path
    )

    assert first_path.parent != second_path.parent

    assert first_path.parent.name == str(first_owner)

    assert second_path.parent.name == str(second_owner)


def test_storage_path_is_relative(stored_file):

    assert not Path(
        stored_file.file_path
    ).is_absolute()

    assert "\\" not in stored_file.file_path

    assert len(
        stored_file.file_path.split("/")
    ) == 3


def test_no_temporary_files_after_save(
    storage_service,
    stored_file,
):

    directory = (
        storage_service.storage_root
        / stored_file.file_path
    ).parent

    temporary_files = list(
        directory.glob(".upload-*.tmp")
    )

    assert temporary_files == []


# ==================================================
# File retrieval tests
# ==================================================


def test_file_exists(
    storage_service,
    stored_file,
):

    assert storage_service.file_exists(
        stored_file.file_path
    )


def test_missing_file_exists_returns_false(
    storage_service,
):

    assert not storage_service.file_exists(
        create_missing_path()
    )


def test_read_file(
    storage_service,
    stored_file,
    pdf_content,
):

    retrieved = storage_service.read_file(
        stored_file.file_path
    )

    assert retrieved == pdf_content


def test_read_missing_file(storage_service):

    with pytest.raises(ResourceNotFoundError):

        storage_service.read_file(
            create_missing_path()
        )


def test_get_file_size(
    storage_service,
    stored_file,
    pdf_content,
):

    size = storage_service.get_file_size(
        stored_file.file_path
    )

    assert size == len(pdf_content)

    assert size == stored_file.file_size


def test_get_missing_file_size(storage_service):

    with pytest.raises(ResourceNotFoundError):

        storage_service.get_file_size(
            create_missing_path()
        )


# ==================================================
# Integrity verification tests
# ==================================================


def test_valid_file_integrity(
    storage_service,
    stored_file,
):

    assert storage_service.verify_integrity(
        stored_file.file_path,
        stored_file.file_hash,
    )


def test_incorrect_expected_hash(
    storage_service,
    stored_file,
):

    assert not storage_service.verify_integrity(
        stored_file.file_path,
        "0" * 64,
    )


def test_modified_stored_file(
    storage_service,
    stored_file,
):

    physical_path = (
        storage_service.storage_root
        / stored_file.file_path
    )

    original = physical_path.read_bytes()

    modified = (
        bytes([original[0] ^ 1])
        + original[1:]
    )

    physical_path.write_bytes(modified)

    assert len(modified) == len(original)

    assert not storage_service.verify_integrity(
        stored_file.file_path,
        stored_file.file_hash,
    )


def test_missing_file_integrity(storage_service):

    with pytest.raises(ResourceNotFoundError):

        storage_service.verify_integrity(
            create_missing_path(),
            "0" * 64,
        )


# ==================================================
# Content mismatch tests
# ==================================================


def test_save_with_incorrect_size(
    storage_service,
    validated_file,
    pdf_content,
    owner_id,
):

    modified_content = pdf_content + b"extra"

    with pytest.raises(
        FileValidationError,
        match="size",
    ):

        storage_service.save_file(
            validated_file,
            modified_content,
            "rfp",
            owner_id,
        )

    assert not list(
        storage_service.storage_root.rglob("*.pdf")
    )


def test_save_with_incorrect_hash(
    storage_service,
    validated_file,
    pdf_content,
    owner_id,
):

    modified_content = (
        bytes([pdf_content[0] ^ 1])
        + pdf_content[1:]
    )

    assert len(modified_content) == len(pdf_content)

    with pytest.raises(
        FileValidationError,
        match="hash",
    ):

        storage_service.save_file(
            validated_file,
            modified_content,
            "rfp",
            owner_id,
        )

    assert not list(
        storage_service.storage_root.rglob("*.pdf")
    )


def test_save_with_invalid_content_type(
    storage_service,
    validated_file,
    owner_id,
):

    with pytest.raises(
        FileValidationError,
        match="bytes",
    ):

        storage_service.save_file(
            validated_file,
            "Not bytes",
            "rfp",
            owner_id,
        )


# ==================================================
# Storage path security tests
# ==================================================


@pytest.mark.parametrize(
    "invalid_path",
    [
        "",
        "../config.py",
        "../../config.py",
        "/etc/passwd",
        "C:/Windows/System32/file.txt",
        "rfp\\project\\document.pdf",
        "private/project/document.pdf",
        "rfp/invalid-owner/document.pdf",
        "rfp/project/invalid-document.pdf",
        f"rfp/{uuid4()}/{uuid4()}.exe",
        f"rfp/{uuid4()}/{uuid4()}.PDF",
        f"rfp/{uuid4()}/../{uuid4()}.pdf",
    ],
)
def test_invalid_storage_path(
    storage_service,
    invalid_path,
):

    with pytest.raises(FileStorageError):

        storage_service.read_file(
            invalid_path
        )


def test_invalid_document_category(
    storage_service,
    validated_file,
    pdf_content,
    owner_id,
):

    with pytest.raises(
        FileStorageError,
        match="category",
    ):

        storage_service.save_file(
            validated_file,
            pdf_content,
            "private",
            owner_id,
        )


def test_invalid_owner_id(
    storage_service,
    validated_file,
    pdf_content,
):

    with pytest.raises(
        FileStorageError,
        match="UUID",
    ):

        storage_service.save_file(
            validated_file,
            pdf_content,
            "rfp",
            "invalid-owner",
        )


# ==================================================
# File deletion tests
# ==================================================


def test_delete_file(
    storage_service,
    stored_file,
):

    storage_service.delete_file(
        stored_file.file_path
    )

    assert not storage_service.file_exists(
        stored_file.file_path
    )


def test_delete_missing_file(storage_service):

    with pytest.raises(ResourceNotFoundError):

        storage_service.delete_file(
            create_missing_path()
        )


def test_delete_missing_file_with_missing_ok(
    storage_service,
):

    storage_service.delete_file(
        create_missing_path(),
        missing_ok=True,
    )


def test_repeated_delete_with_missing_ok(
    storage_service,
    stored_file,
):

    storage_service.delete_file(
        stored_file.file_path
    )

    storage_service.delete_file(
        stored_file.file_path,
        missing_ok=True,
    )

    assert not storage_service.file_exists(
        stored_file.file_path
    )


def test_delete_does_not_affect_other_files(
    storage_service,
    validated_file,
    pdf_content,
    owner_id,
):

    first = storage_service.save_file(
        validated_file,
        pdf_content,
        "rfp",
        owner_id,
    )

    second = storage_service.save_file(
        validated_file,
        pdf_content,
        "rfp",
        owner_id,
    )

    storage_service.delete_file(
        first.file_path
    )

    assert not storage_service.file_exists(
        first.file_path
    )

    assert storage_service.file_exists(
        second.file_path
    )


# ==================================================
# Atomic write and failure handling tests
# ==================================================


def test_atomic_publish_failure_cleanup(
    storage_service,
    validated_file,
    pdf_content,
    owner_id,
    monkeypatch,
):

    def fail_replace(source, destination):

        raise OSError(
            "Simulated file publication failure"
        )

    monkeypatch.setattr(
        os,
        "replace",
        fail_replace,
    )

    with pytest.raises(FileStorageError):

        storage_service.save_file(
            validated_file,
            pdf_content,
            "rfp",
            owner_id,
        )

    assert not list(
        storage_service.storage_root.rglob("*.pdf")
    )

    assert not list(
        storage_service.storage_root.rglob("*.tmp")
    )


def test_fsync_failure_cleanup(
    storage_service,
    validated_file,
    pdf_content,
    owner_id,
    monkeypatch,
):

    def fail_fsync(file_descriptor):

        raise OSError(
            "Simulated disk synchronization failure"
        )

    monkeypatch.setattr(
        os,
        "fsync",
        fail_fsync,
    )

    with pytest.raises(FileStorageError):

        storage_service.save_file(
            validated_file,
            pdf_content,
            "rfp",
            owner_id,
        )

    assert not list(
        storage_service.storage_root.rglob("*.pdf")
    )

    assert not list(
        storage_service.storage_root.rglob("*.tmp")
    )


def test_existing_destination_not_overwritten(
    storage_service,
    validated_file,
    pdf_content,
    owner_id,
    monkeypatch,
):

    first = storage_service.save_file(
        validated_file,
        pdf_content,
        "rfp",
        owner_id,
    )

    monkeypatch.setattr(
        "backend.services.file_storage_service.uuid4",
        lambda: first.document_id,
    )

    with pytest.raises(
        FileStorageError,
        match="already exists",
    ):

        storage_service.save_file(
            validated_file,
            pdf_content,
            "rfp",
            owner_id,
        )

    assert storage_service.read_file(
        first.file_path
    ) == pdf_content
