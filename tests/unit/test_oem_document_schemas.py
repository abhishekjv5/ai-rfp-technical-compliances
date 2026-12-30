
from datetime import date, datetime, timezone
from itertools import product
from types import SimpleNamespace
from uuid import uuid4

import pytest
from pydantic import ValidationError

from backend.schemas.oem_document import (
    OEMDocumentActiveStatus,
    OEMDocumentDownload,
    OEMDocumentIntegrity,
    OEMDocumentListResponse,
    OEMDocumentResponse,
    OEMDocumentStatus,
    OEMDocumentSummary,
    OEMDocumentType,
    OEMDocumentUpdate,
    OEMDocumentUpload,
)


pytestmark = pytest.mark.unit


# =========================================================
# TEST FIXTURES
# =========================================================


@pytest.fixture
def upload_data():

    return {
        "product_id": uuid4(),
        "file_name": "PowerStore_Datasheet.pdf",
        "content": b"sample document content",
    }


@pytest.fixture
def response_data():

    now = datetime.now(timezone.utc)

    return {
        "id": uuid4(),
        "product_id": uuid4(),
        "file_name": "PowerStore_Datasheet.pdf",
        "file_type": "pdf",
        "file_size": 1048576,
        "file_hash": "a" * 64,
        "document_type": "datasheet",
        "document_version": "1.0",
        "publication_date": date(2026, 1, 1),
        "source_url": "https://example.com/datasheet.pdf",
        "is_active": True,
        "status": "uploaded",
        "error_message": None,
        "uploaded_at": now,
        "processed_at": None,
        "updated_at": now,
    }


@pytest.fixture
def document_response(response_data):

    return OEMDocumentResponse(**response_data)


# =========================================================
# OEM DOCUMENT UPLOAD
# =========================================================


class TestOEMDocumentUpload:

    def test_valid_upload(self, upload_data):

        request = OEMDocumentUpload(**upload_data)

        assert request.product_id == upload_data["product_id"]
        assert request.file_name == upload_data["file_name"]
        assert request.content == upload_data["content"]

    def test_default_metadata(self, upload_data):

        request = OEMDocumentUpload(**upload_data)

        assert request.document_type == OEMDocumentType.DATASHEET
        assert request.document_version is None
        assert request.publication_date is None
        assert request.source_url is None

    @pytest.mark.parametrize(
        "document_type",
        list(OEMDocumentType),
    )
    def test_supported_document_types(
        self,
        upload_data,
        document_type,
    ):

        request = OEMDocumentUpload(
            **upload_data,
            document_type=document_type.value,
        )

        assert request.document_type == document_type

    def test_document_type_normalization(self, upload_data):

        request = OEMDocumentUpload(
            **upload_data,
            document_type=" TECHNICAL_GUIDE ",
        )

        assert (
            request.document_type
            == OEMDocumentType.TECHNICAL_GUIDE
        )

    def test_text_normalization(self, upload_data):

        upload_data["file_name"] = " datasheet.pdf "

        request = OEMDocumentUpload(
            **upload_data,
            document_version=" 2.0 ",
            source_url=" https://example.com/file.pdf ",
        )

        assert request.file_name == "datasheet.pdf"
        assert request.document_version == "2.0"
        assert request.source_url == (
            "https://example.com/file.pdf"
        )

    def test_blank_optional_fields(self, upload_data):

        request = OEMDocumentUpload(
            **upload_data,
            document_version="   ",
            source_url="   ",
        )

        assert request.document_version is None
        assert request.source_url is None

    @pytest.mark.parametrize(
        "field_name",
        ["product_id", "file_name", "content"],
    )
    def test_missing_required_fields(
        self,
        upload_data,
        field_name,
    ):

        upload_data.pop(field_name)

        with pytest.raises(ValidationError):
            OEMDocumentUpload(**upload_data)

    @pytest.mark.parametrize(
        "field_name,value",
        [
            ("product_id", "invalid-uuid"),
            ("product_id", None),
            ("file_name", ""),
            ("file_name", "   "),
            ("file_name", "a" * 256),
            ("file_name", None),
            ("content", b""),
            ("content", "not bytes"),
            ("content", None),
            ("document_type", "unsupported"),
            ("document_type", None),
            ("document_version", "a" * 101),
            ("publication_date", "invalid-date"),
            ("publication_date", "2026-02-30"),
            ("source_url", "not-a-url"),
            ("source_url", "ftp://example.com/file.pdf"),
            ("source_url", "file:///document.pdf"),
            ("source_url", "https://user:pass@example.com"),
            ("source_url", "https://example.com/" + "a" * 2048),
        ],
    )
    def test_invalid_upload_fields(
        self,
        upload_data,
        field_name,
        value,
    ):

        upload_data[field_name] = value

        with pytest.raises(ValidationError):
            OEMDocumentUpload(**upload_data)

    def test_uuid_string_rejected(self, upload_data):

        upload_data["product_id"] = str(uuid4())

        with pytest.raises(ValidationError):
            OEMDocumentUpload(**upload_data)

    def test_maximum_text_lengths(self, upload_data):

        upload_data["file_name"] = "a" * 251 + ".pdf"

        request = OEMDocumentUpload(
            **upload_data,
            document_version="v" * 100,
        )

        assert len(request.file_name) == 255
        assert len(request.document_version) == 100

    def test_valid_publication_date(self, upload_data):

        request = OEMDocumentUpload(
            **upload_data,
            publication_date="2026-01-15",
        )

        assert request.publication_date == date(2026, 1, 15)

    @pytest.mark.parametrize(
        "field_name,value",
        [
            ("id", uuid4()),
            ("file_path", "uploads/private.pdf"),
            ("file_hash", "a" * 64),
            ("file_size", 100),
            ("file_type", "pdf"),
            ("status", "processed"),
            ("is_active", False),
            ("error_message", "error"),
            ("uploaded_at", datetime.now(timezone.utc)),
            ("processed_at", datetime.now(timezone.utc)),
            ("updated_at", datetime.now(timezone.utc)),
        ],
    )
    def test_system_controlled_fields_rejected(
        self,
        upload_data,
        field_name,
        value,
    ):

        upload_data[field_name] = value

        with pytest.raises(ValidationError):
            OEMDocumentUpload(**upload_data)

    def test_content_hidden_from_repr(self, upload_data):

        request = OEMDocumentUpload(**upload_data)

        assert "sample document content" not in repr(request)

    def test_request_is_frozen(self, upload_data):

        request = OEMDocumentUpload(**upload_data)

        with pytest.raises(ValidationError):
            request.file_name = "changed.pdf"


# =========================================================
# OEM DOCUMENT METADATA UPDATE
# =========================================================


class TestOEMDocumentUpdate:

    @pytest.mark.parametrize(
        "field_name,value",
        [
            ("document_type", "manual"),
            ("document_version", "2.0"),
            ("publication_date", date(2026, 2, 1)),
            ("source_url", "https://example.com/manual.pdf"),
        ],
    )
    def test_individual_metadata_updates(
        self,
        field_name,
        value,
    ):

        request = OEMDocumentUpdate(
            **{field_name: value}
        )

        result = request.model_dump(exclude_unset=True)

        assert set(result) == {field_name}
        assert result[field_name] == value

    def test_multiple_metadata_updates(self):

        request = OEMDocumentUpdate(
            document_type="manual",
            document_version="2.0",
            publication_date=date(2026, 2, 1),
            source_url="https://example.com/manual.pdf",
        )

        assert len(request.model_fields_set) == 4

    def test_empty_update_rejected(self):

        with pytest.raises(ValidationError):
            OEMDocumentUpdate()

    def test_null_document_type_rejected(self):

        with pytest.raises(ValidationError):
            OEMDocumentUpdate(document_type=None)

    @pytest.mark.parametrize(
        "field_name",
        [
            "document_version",
            "publication_date",
            "source_url",
        ],
    )
    def test_clear_optional_metadata(self, field_name):

        request = OEMDocumentUpdate(
            **{field_name: None}
        )

        assert request.model_dump(
            exclude_unset=True
        ) == {field_name: None}

    def test_blank_metadata_normalization(self):

        request = OEMDocumentUpdate(
            document_version=" ",
            source_url=" ",
        )

        assert request.model_dump(exclude_unset=True) == {
            "document_version": None,
            "source_url": None,
        }

    def test_document_type_normalization(self):

        request = OEMDocumentUpdate(
            document_type=" MANUAL "
        )

        assert request.document_type == OEMDocumentType.MANUAL

    @pytest.mark.parametrize(
        "field_name,value",
        [
            ("document_type", "unsupported"),
            ("document_version", "v" * 101),
            ("publication_date", "invalid-date"),
            ("source_url", "invalid-url"),
            ("source_url", "https://user:pass@example.com"),
            ("source_url", "ftp://example.com/manual.pdf"),
            ("source_url", "https://example.com/" + "a" * 2048),
        ],
    )
    def test_invalid_metadata(self, field_name, value):

        with pytest.raises(ValidationError):
            OEMDocumentUpdate(
                **{field_name: value}
            )

    @pytest.mark.parametrize(
        "field_name,value",
        [
            ("id", uuid4()),
            ("product_id", uuid4()),
            ("file_name", "changed.pdf"),
            ("file_path", "uploads/changed.pdf"),
            ("file_type", "pdf"),
            ("file_size", 100),
            ("file_hash", "a" * 64),
            ("content", b"changed"),
            ("status", "processed"),
            ("is_active", False),
            ("error_message", "error"),
            ("uploaded_at", datetime.now(timezone.utc)),
            ("processed_at", datetime.now(timezone.utc)),
            ("updated_at", datetime.now(timezone.utc)),
        ],
    )
    def test_immutable_and_system_fields_rejected(
        self,
        field_name,
        value,
    ):

        with pytest.raises(ValidationError):
            OEMDocumentUpdate(
                document_version="2.0",
                **{field_name: value},
            )

    def test_update_is_frozen(self):

        request = OEMDocumentUpdate(
            document_version="2.0"
        )

        with pytest.raises(ValidationError):
            request.document_version = "3.0"


# =========================================================
# OEM DOCUMENT ACTIVE STATUS
# =========================================================


class TestOEMDocumentActiveStatus:

    @pytest.mark.parametrize("value", [True, False])
    def test_valid_active_status(self, value):

        request = OEMDocumentActiveStatus(
            is_active=value
        )

        assert request.is_active is value

    @pytest.mark.parametrize(
        "value",
        [None, 0, 1, "true", "false", "yes", [], {}],
    )
    def test_invalid_active_status(self, value):

        with pytest.raises(ValidationError):
            OEMDocumentActiveStatus(
                is_active=value
            )

    def test_missing_active_status(self):

        with pytest.raises(ValidationError):
            OEMDocumentActiveStatus()

    def test_extra_fields_rejected(self):

        with pytest.raises(ValidationError):
            OEMDocumentActiveStatus(
                is_active=True,
                status="processed",
            )

    def test_active_status_is_frozen(self):

        request = OEMDocumentActiveStatus(
            is_active=True
        )

        with pytest.raises(ValidationError):
            request.is_active = False


# =========================================================
# OEM DOCUMENT RESPONSE
# =========================================================


class TestOEMDocumentResponse:

    def test_valid_response(self, document_response):

        assert document_response.file_name == (
            "PowerStore_Datasheet.pdf"
        )

        assert document_response.file_size == 1048576
        assert document_response.is_active is True

    def test_from_orm_attributes(self, response_data):

        orm_object = SimpleNamespace(
            **response_data,
            file_path="uploads/oem/private.pdf",
        )

        response = OEMDocumentResponse.model_validate(
            orm_object
        )

        assert response.id == orm_object.id
        assert response.product_id == orm_object.product_id
        assert response.updated_at == orm_object.updated_at

    def test_internal_path_not_exposed(self, response_data):

        orm_object = SimpleNamespace(
            **response_data,
            file_path="uploads/oem/private.pdf",
        )

        response = OEMDocumentResponse.model_validate(
            orm_object
        )

        assert "file_path" not in response.model_dump()
        assert not hasattr(response, "file_path")

    @pytest.mark.parametrize(
        "file_size,expected",
        [
            (1048576, 1.0),
            (2097152, 2.0),
            (1572864, 1.5),
            (1, 0.0),
        ],
    )
    def test_size_mb(
        self,
        response_data,
        file_size,
        expected,
    ):

        response_data["file_size"] = file_size

        response = OEMDocumentResponse(**response_data)

        assert response.size_mb == expected

    @pytest.mark.parametrize(
        "status",
        list(OEMDocumentStatus),
    )
    def test_processing_status(self, response_data, status):

        response_data["status"] = status.value

        response = OEMDocumentResponse(**response_data)

        assert response.status == status

        assert response.is_processed == (
            status == OEMDocumentStatus.PROCESSED
        )

    @pytest.mark.parametrize(
        "field_name,value",
        [
            ("file_size", 0),
            ("file_size", -1),
            ("file_hash", "a" * 63),
            ("file_hash", "a" * 65),
            ("file_hash", "g" * 64),
            ("file_hash", "A" * 64),
            ("status", "invalid"),
            ("updated_at", None),
        ],
    )
    def test_invalid_response_fields(
        self,
        response_data,
        field_name,
        value,
    ):

        response_data[field_name] = value

        with pytest.raises(ValidationError):
            OEMDocumentResponse(**response_data)

    def test_legacy_document_type_supported(self, response_data):

        response_data["document_type"] = "legacy_type"

        response = OEMDocumentResponse(**response_data)

        assert response.document_type == "legacy_type"

    def test_response_is_frozen(self, document_response):

        with pytest.raises(ValidationError):
            document_response.file_name = "changed.pdf"

    def test_calculated_properties_not_serialized(
        self,
        document_response,
    ):

        result = document_response.model_dump()

        assert "size_mb" not in result
        assert "is_processed" not in result


# =========================================================
# OEM DOCUMENT LIST RESPONSE
# =========================================================


class TestOEMDocumentListResponse:

    def test_valid_list(self, document_response):

        response = OEMDocumentListResponse(
            items=[document_response],
            total=1,
            offset=0,
            limit=10,
        )

        assert len(response.items) == 1
        assert response.total == 1
        assert response.has_more is False

    def test_more_records_available(self, document_response):

        response = OEMDocumentListResponse(
            items=[document_response],
            total=10,
            offset=0,
            limit=1,
        )

        assert response.has_more is True

    def test_last_page(self, document_response):

        response = OEMDocumentListResponse(
            items=[document_response],
            total=10,
            offset=9,
            limit=1,
        )

        assert response.has_more is False

    def test_empty_list(self):

        response = OEMDocumentListResponse(
            items=[],
            total=0,
            offset=0,
            limit=10,
        )

        assert response.items == []
        assert response.has_more is False

    def test_maximum_page_size(self):

        response = OEMDocumentListResponse(
            items=[],
            total=0,
            offset=0,
            limit=1000,
        )

        assert response.limit == 1000

    @pytest.mark.parametrize(
        "field_name,value",
        [
            ("total", -1),
            ("offset", -1),
            ("limit", 0),
            ("limit", 1001),
        ],
    )
    def test_invalid_pagination(self, field_name, value):

        data = {
            "items": [],
            "total": 0,
            "offset": 0,
            "limit": 10,
        }

        data[field_name] = value

        with pytest.raises(ValidationError):
            OEMDocumentListResponse(**data)


# =========================================================
# OEM DOCUMENT SUMMARY
# =========================================================


class TestOEMDocumentSummary:

    def test_default_summary(self):

        summary = OEMDocumentSummary()

        assert all(
            value == 0
            for value in summary.model_dump().values()
        )

        assert summary.total_size_mb == 0.0
        assert summary.processing_completion_percentage == 0.0

    def test_populated_summary(self):

        summary = OEMDocumentSummary(
            total_documents=10,
            active_documents=8,
            inactive_documents=2,
            uploaded_documents=2,
            processing_documents=1,
            processed_documents=6,
            failed_documents=1,
            total_file_size=10485760,
        )

        assert summary.total_documents == 10
        assert summary.active_documents == 8
        assert summary.inactive_documents == 2
        assert summary.total_size_mb == 10.0
        assert summary.processing_completion_percentage == 60.0

    @pytest.mark.parametrize(
        "total,processed,expected",
        [
            (0, 0, 0.0),
            (10, 0, 0.0),
            (10, 10, 100.0),
            (3, 1, 33.33),
            (3, 2, 66.67),
        ],
    )
    def test_completion_percentage(
        self,
        total,
        processed,
        expected,
    ):

        summary = OEMDocumentSummary(
            total_documents=total,
            processed_documents=processed,
            uploaded_documents=total - processed,
            active_documents=total,
        )

        assert (
            summary.processing_completion_percentage
            == expected
        )

    @pytest.mark.parametrize(
        "field_name",
        [
            "total_documents",
            "active_documents",
            "inactive_documents",
            "uploaded_documents",
            "processing_documents",
            "processed_documents",
            "failed_documents",
            "total_file_size",
        ],
    )
    def test_negative_statistics_rejected(self, field_name):

        with pytest.raises(ValidationError):
            OEMDocumentSummary(
                **{field_name: -1}
            )


# =========================================================
# OEM DOCUMENT DOWNLOAD
# =========================================================


class TestOEMDocumentDownload:

    @pytest.fixture
    def download_data(self):

        return {
            "document_id": uuid4(),
            "file_name": "datasheet.pdf",
            "file_type": "pdf",
            "mime_type": "application/pdf",
            "file_size": 12,
            "content": b"sample bytes",
        }

    def test_valid_download(self, download_data):

        response = OEMDocumentDownload(**download_data)

        assert response.content == download_data["content"]
        assert response.file_size == len(response.content)
        assert response.mime_type == "application/pdf"

    def test_content_hidden_from_repr(self, download_data):

        response = OEMDocumentDownload(**download_data)

        assert "sample bytes" not in repr(response)

    @pytest.mark.parametrize(
        "field_name,value",
        [
            ("file_size", 0),
            ("file_size", -1),
            ("content", b""),
            ("content", None),
        ],
    )
    def test_invalid_download(
        self,
        download_data,
        field_name,
        value,
    ):

        download_data[field_name] = value

        with pytest.raises(ValidationError):
            OEMDocumentDownload(**download_data)

    def test_download_is_frozen(self, download_data):

        response = OEMDocumentDownload(**download_data)

        with pytest.raises(ValidationError):
            response.file_name = "changed.pdf"


# =========================================================
# OEM DOCUMENT INTEGRITY
# =========================================================


class TestOEMDocumentIntegrity:

    @pytest.mark.parametrize(
        "file_exists,size_matches,hash_matches",
        list(product([False, True], repeat=3)),
    )
    def test_all_integrity_combinations(
        self,
        file_exists,
        size_matches,
        hash_matches,
    ):

        response = OEMDocumentIntegrity(
            document_id=uuid4(),
            file_exists=file_exists,
            size_matches=size_matches,
            hash_matches=hash_matches,
        )

        expected = (
            file_exists
            and size_matches
            and hash_matches
        )

        assert response.is_valid is expected

    def test_missing_required_field(self):

        with pytest.raises(ValidationError):
            OEMDocumentIntegrity(
                document_id=uuid4(),
                file_exists=True,
                size_matches=True,
            )

    def test_integrity_is_frozen(self):

        response = OEMDocumentIntegrity(
            document_id=uuid4(),
            file_exists=True,
            size_matches=True,
            hash_matches=True,
        )

        with pytest.raises(ValidationError):
            response.hash_matches = False
