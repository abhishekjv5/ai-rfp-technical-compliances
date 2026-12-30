
from datetime import datetime, timezone
from hashlib import sha256
from types import SimpleNamespace
from uuid import uuid4

from pydantic import ValidationError

from backend.schemas.rfp_document import (
    RFPDocumentUpload,
    RFPDocumentResponse,
    RFPDocumentListResponse,
    RFPDocumentSummary,
    RFPDocumentDownload,
    RFPDocumentIntegrityResponse,
)


def main():

    project_id = uuid4()

    document_id = uuid4()

    content = b"Sample schema verification content"

    file_hash = sha256(content).hexdigest()

    # ==================================================
    # 1. Upload request
    # ==================================================

    print("\n1. Verifying upload request")

    request = RFPDocumentUpload(
        project_id=project_id,
        file_name="Customer_RFP.pdf",
        content=content,
    )

    assert request.project_id == project_id

    assert request.content == content

    assert "content=" not in repr(request)

    print(request)

    print("Upload request verified.")

    # ==================================================
    # 2. Reject invalid content type
    # ==================================================

    print("\n2. Verifying strict content validation")

    try:

        RFPDocumentUpload(
            project_id=project_id,
            file_name="Customer_RFP.pdf",
            content="Invalid string content",
        )

    except ValidationError:

        print("Invalid content type rejected.")

    else:

        raise AssertionError(
            "Invalid content type accepted."
        )

    # ==================================================
    # 3. Reject unexpected fields
    # ==================================================

    print("\n3. Verifying unexpected field rejection")

    try:

        RFPDocumentUpload(
            project_id=project_id,
            file_name="Customer_RFP.pdf",
            content=content,
            status="processed",
        )

    except ValidationError:

        print("Unexpected field rejected.")

    else:

        raise AssertionError(
            "Unexpected field accepted."
        )

    # ==================================================
    # 4. Verify immutable request
    # ==================================================

    print("\n4. Verifying immutable request")

    try:

        request.file_name = "Modified.pdf"

    except ValidationError:

        print("Request modification rejected.")

    else:

        raise AssertionError(
            "Frozen request was modified."
        )

    # ==================================================
    # 5. Document response
    # ==================================================

    print("\n5. Verifying document response")

    document = SimpleNamespace(
        id=document_id,
        project_id=project_id,
        file_name="Customer_RFP.pdf",
        file_type="pdf",
        file_size=len(content),
        file_hash=file_hash,
        file_path=(
            f"rfp/{project_id}/{document_id}.pdf"
        ),
        status="uploaded",
        error_message=None,
        uploaded_at=datetime.now(timezone.utc),
        processed_at=None,
    )

    response = RFPDocumentResponse.model_validate(
        document
    )

    assert response.id == document_id

    assert response.status == "uploaded"

    assert "file_path" not in response.model_dump()

    assert response.size_mb == (
        len(content) / (1024 * 1024)
    )

    print(response.model_dump_json(indent=4))

    print("Document response verified.")

    # ==================================================
    # 6. Pagination
    # ==================================================

    print("\n6. Verifying pagination")

    page = RFPDocumentListResponse(
        items=[response],
        total=3,
        offset=0,
        limit=1,
    )

    assert page.has_more is True

    last_page = RFPDocumentListResponse(
        items=[response],
        total=3,
        offset=2,
        limit=1,
    )

    assert last_page.has_more is False

    print("Pagination verified.")

    # ==================================================
    # 7. Processing summary
    # ==================================================

    print("\n7. Verifying processing summary")

    summary = RFPDocumentSummary(
        uploaded=3,
        processing=2,
        processed=14,
        failed=1,
    )

    assert summary.total == 20

    assert summary.processing_progress == 70.0

    print(summary.model_dump())

    print("Total documents:", summary.total)

    print(
        "Processing progress:",
        summary.processing_progress,
        "%",
    )

    # ==================================================
    # 8. Empty processing summary
    # ==================================================

    print("\n8. Verifying empty summary")

    empty_summary = RFPDocumentSummary()

    assert empty_summary.total == 0

    assert empty_summary.processing_progress == 0.0

    print("Empty summary verified.")

    # ==================================================
    # 9. Document download response
    # ==================================================

    print("\n9. Verifying download response")

    download = RFPDocumentDownload(
        document_id=document_id,
        file_name=response.file_name,
        file_type=response.file_type,
        mime_type="application/pdf",
        file_size=len(content),
        content=content,
    )

    assert download.content == content

    assert download.file_size == len(content)

    assert "content=" not in repr(download)

    print("Download response verified.")

    # ==================================================
    # 10. Integrity verification response
    # ==================================================

    print("\n10. Verifying integrity response")

    integrity = RFPDocumentIntegrityResponse(
        document_id=document_id,
        file_exists=True,
        is_valid=True,
        expected_hash=file_hash,
        message="Document integrity verified.",
    )

    assert integrity.file_exists is True

    assert integrity.is_valid is True

    print(integrity.model_dump_json(indent=4))

    print(
        "\nRFP document schema verification "
        "completed successfully."
    )


if __name__ == "__main__":

    main()
