
from collections.abc import Callable
from hashlib import sha256
from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.core import file_formats
from backend.services.parsing_queue import stage_upload
from backend.core.exceptions import (
    DatabaseOperationError,
    DuplicateResourceError,
    FileStorageError,
    InvalidStateError,
    ResourceNotFoundError,
    ValidationError,
)

from backend.core.logging_config import get_logger

from backend.database.transaction import TransactionManager

from backend.models.oem_document import OEMDocument
from backend.models.oem_product import OEMProduct

from backend.repositories.oem_document_repository import (
    OEMDocumentRepository,
)

from backend.repositories.oem_product_repository import (
    OEMProductRepository,
)

from backend.schemas.file import StoredFile

from backend.schemas.oem_document import (
    OEMDocumentUpload,
    OEMDocumentUpdate,
    OEMDocumentResponse,
    OEMDocumentListResponse,
    OEMDocumentSummary,
    OEMDocumentDownload,
    OEMDocumentIntegrity,
    OEMDocumentType,
    OEMDocumentStatus,
)

from backend.services.file_validation_service import (
    FileValidationService,
)

from backend.services.file_storage_service import (
    FileStorageService,
)


logger = get_logger(__name__)


class OEMDocumentService:
    """
    Application service for managing OEM technical documents.

    Responsibilities:
        - File validation and secure storage
        - Product eligibility validation
        - Duplicate document prevention
        - Document metadata management
        - Filtering, search and pagination
        - Activation and deactivation
        - Document statistics
        - Original document downloads
        - Physical file integrity verification

    AI processing and processing-state transitions are
    managed by a dedicated processing service.
    """

    DUPLICATE_FILE_CONSTRAINT = (
        "uq_oem_documents_product_file_hash"
    )

    VALID_DOCUMENT_TYPES = {
        item.value for item in OEMDocumentType
    }

    VALID_DOCUMENT_STATUSES = {
        item.value for item in OEMDocumentStatus
    }

    MIME_TYPES = file_formats.MIME_TYPES

    # ==================================================
    # CONSTRUCTOR
    # ==================================================

    def __init__(
        self,
        session_factory: Callable[[], Session] | None = None,
        file_validation_service: FileValidationService | None = None,
        file_storage_service: FileStorageService | None = None,
    ) -> None:

        self.transaction_manager = TransactionManager(
            session_factory=session_factory,
        )

        self.file_validation_service = (
            file_validation_service
            if file_validation_service is not None
            else FileValidationService()
        )

        self.file_storage_service = (
            file_storage_service
            if file_storage_service is not None
            else FileStorageService()
        )

    # ==================================================
    # INTERNAL VALIDATION HELPERS
    # ==================================================

    @staticmethod
    def _validate_uuid(
        value: UUID,
        field_name: str,
    ) -> None:

        if not isinstance(value, UUID):

            raise ValidationError(
                f"{field_name} must be a valid UUID."
            )

    @staticmethod
    def _validate_pagination(
        offset: int,
        limit: int,
    ) -> None:

        if type(offset) is not int or offset < 0:

            raise ValidationError(
                "Offset must be a non-negative integer."
            )

        if type(limit) is not int or not 1 <= limit <= 1000:

            raise ValidationError(
                "Limit must be between 1 and 1000."
            )

    @staticmethod
    def _validate_boolean(
        value: bool,
        field_name: str,
    ) -> None:

        if type(value) is not bool:

            raise ValidationError(
                f"{field_name} must be a boolean."
            )

    @staticmethod
    def _validate_text(
        value: str,
        field_name: str,
        max_length: int,
    ) -> str:

        if not isinstance(value, str):

            raise ValidationError(
                f"{field_name} must be a string."
            )

        value = value.strip()

        if not value:

            raise ValidationError(
                f"{field_name} cannot be empty."
            )

        if len(value) > max_length:

            raise ValidationError(
                f"{field_name} cannot exceed "
                f"{max_length} characters."
            )

        return value

    @classmethod
    def _validate_document_type(
        cls,
        document_type: str,
    ) -> str:

        document_type = cls._validate_text(
            document_type,
            "Document type",
            50,
        ).lower()

        if document_type not in cls.VALID_DOCUMENT_TYPES:

            raise ValidationError(
                "Invalid OEM document type."
            )

        return document_type

    @classmethod
    def _validate_document_status(
        cls,
        status: str,
    ) -> str:

        if (
            not isinstance(status, str)
            or status not in cls.VALID_DOCUMENT_STATUSES
        ):

            raise ValidationError(
                "Invalid OEM document status."
            )

        return status

    # ==================================================
    # RETRIEVE REQUIRED PRODUCT
    # ==================================================

    def _get_required_product(
        self,
        repository: OEMProductRepository,
        product_id: UUID,
        *,
        for_update: bool = False,
    ) -> OEMProduct:

        self._validate_uuid(
            product_id,
            "Product ID",
        )

        product = (
            repository.get_for_update(product_id)
            if for_update
            else repository.get_by_id(product_id)
        )

        if product is None:

            raise ResourceNotFoundError(
                "The requested OEM product was not found."
            )

        return product

    # ==================================================
    # RETRIEVE REQUIRED DOCUMENT
    # ==================================================

    def _get_required_document(
        self,
        repository: OEMDocumentRepository,
        document_id: UUID,
        *,
        for_update: bool = False,
    ) -> OEMDocument:

        self._validate_uuid(
            document_id,
            "Document ID",
        )

        document = (
            repository.get_for_update(document_id)
            if for_update
            else repository.get_by_id(document_id)
        )

        if document is None:

            raise ResourceNotFoundError(
                "The requested OEM document was not found."
            )

        return document

    # ==================================================
    # BUILD PAGINATED RESPONSE
    # ==================================================

    @staticmethod
    def _build_list_response(
        documents: list[OEMDocument],
        total: int,
        offset: int,
        limit: int,
    ) -> OEMDocumentListResponse:

        return OEMDocumentListResponse(
            items=[
                OEMDocumentResponse.model_validate(document)
                for document in documents
            ],
            total=total,
            offset=offset,
            limit=limit,
        )

    # ==================================================
    # DUPLICATE CONSTRAINT IDENTIFICATION
    # ==================================================

    @classmethod
    def _is_duplicate_document_error(
        cls,
        error: Exception,
    ) -> bool:

        if not isinstance(
            error,
            DatabaseOperationError,
        ):

            return False

        original_error = error.__cause__

        if not isinstance(
            original_error,
            IntegrityError,
        ):

            return False

        database_error = original_error.orig

        sqlstate = getattr(
            database_error,
            "sqlstate",
            None,
        )

        diagnostics = getattr(
            database_error,
            "diag",
            None,
        )

        constraint_name = getattr(
            diagnostics,
            "constraint_name",
            None,
        )

        table_name = getattr(
            diagnostics,
            "table_name",
            None,
        )

        return (
            sqlstate == "23505"
            and table_name == "oem_documents"
            and constraint_name
            == cls.DUPLICATE_FILE_CONSTRAINT
        )

    # ==================================================
    # COMPENSATING FILE CLEANUP
    # ==================================================

    def _cleanup_stored_file(
        self,
        stored_file: StoredFile,
    ) -> None:

        try:

            self.file_storage_service.delete_file(
                stored_file.file_path,
                missing_ok=True,
            )

            logger.info(
                "OEM compensating file cleanup completed: "
                "document_id=%s",
                stored_file.document_id,
            )

        except Exception as cleanup_error:

            logger.error(
                "OEM compensating file cleanup failed: "
                "document_id=%s error_type=%s",
                stored_file.document_id,
                type(cleanup_error).__name__,
            )

    # ==================================================
    # UPLOAD OEM DOCUMENT
    # ==================================================

    def upload_document(
        self,
        data: OEMDocumentUpload,
    ) -> OEMDocumentResponse:

        if not isinstance(data, OEMDocumentUpload):

            raise ValidationError(
                "Invalid OEM document upload request."
            )

        self._validate_uuid(
            data.product_id,
            "Product ID",
        )

        validated_file = self.file_validation_service.validate(
            file_name=data.file_name,
            content=data.content,
        )

        stored_file: StoredFile | None = None

        commit_pending = False

        try:

            with self.transaction_manager.transaction() as session:

                product_repository = OEMProductRepository(
                    session
                )

                document_repository = OEMDocumentRepository(
                    session
                )

                product = self._get_required_product(
                    product_repository,
                    data.product_id,
                    for_update=True,
                )

                if not product.is_active:

                    raise InvalidStateError(
                        "OEM documents cannot be uploaded "
                        "to an inactive product."
                    )

                existing_document = (
                    document_repository.get_by_file_hash(
                        product_id=product.id,
                        file_hash=validated_file.file_hash,
                    )
                )

                if existing_document is not None:

                    raise DuplicateResourceError(
                        "An identical OEM document already "
                        "exists for this product."
                    )

                stored_file = self.file_storage_service.save_file(
                    validated_file=validated_file,
                    content=data.content,
                    document_category="oem",
                    owner_id=product.id,
                )

                document = OEMDocument(
                    id=stored_file.document_id,
                    product_id=product.id,
                    file_name=stored_file.file_name,
                    file_path=stored_file.file_path,
                    file_type=stored_file.file_type,
                    file_size=stored_file.file_size,
                    file_hash=stored_file.file_hash,
                    document_type=data.document_type.value,
                    document_version=data.document_version,
                    publication_date=data.publication_date,
                    source_url=data.source_url,
                    is_active=True,
                    status="uploaded",
                )

                document_repository.add(document)

                document_repository.refresh(document)
                stage_upload(session, stored_file)

                response = OEMDocumentResponse.model_validate(
                    document
                )

                # Transaction exit will attempt the commit.
                commit_pending = True

        except Exception as error:

            if stored_file is not None:

                if not commit_pending:

                    self._cleanup_stored_file(
                        stored_file
                    )

                else:

                    logger.error(
                        "OEM upload transaction outcome "
                        "requires reconciliation: "
                        "document_id=%s product_id=%s",
                        stored_file.document_id,
                        stored_file.owner_id,
                    )

            if self._is_duplicate_document_error(error):

                logger.warning(
                    "Duplicate OEM document rejected "
                    "by database constraint: product_id=%s",
                    data.product_id,
                )

                raise DuplicateResourceError(
                    "An identical OEM document already "
                    "exists for this product."
                ) from error

            raise

        logger.info(
            "OEM document uploaded successfully: "
            "document_id=%s product_id=%s "
            "file_type=%s file_size=%s",
            response.id,
            response.product_id,
            response.file_type,
            response.file_size,
        )

        return response

    # ==================================================
    # RETRIEVE DOCUMENT METADATA
    # ==================================================

    def get_document(
        self,
        document_id: UUID,
    ) -> OEMDocumentResponse:

        with self.transaction_manager.transaction() as session:

            repository = OEMDocumentRepository(
                session
            )

            document = self._get_required_document(
                repository,
                document_id,
            )

            response = OEMDocumentResponse.model_validate(
                document
            )

        return response

    # ==================================================
    # LIST AND FILTER PRODUCT DOCUMENTS
    # ==================================================

    def list_product_documents(
        self,
        product_id: UUID,
        offset: int = 0,
        limit: int = 100,
        *,
        document_type: str | None = None,
        status: str | None = None,
        document_version: str | None = None,
        search: str | None = None,
        active_only: bool = True,
    ) -> OEMDocumentListResponse:

        self._validate_uuid(
            product_id,
            "Product ID",
        )

        self._validate_pagination(
            offset,
            limit,
        )

        self._validate_boolean(
            active_only,
            "Active only",
        )

        if document_type is not None:

            document_type = self._validate_document_type(
                document_type
            )

        if status is not None:

            status = self._validate_document_status(
                status
            )

        if document_version is not None:

            document_version = self._validate_text(
                document_version,
                "Document version",
                100,
            )

        if search is not None:

            search = self._validate_text(
                search,
                "Search",
                255,
            )

        filters = {
            "document_type": document_type,
            "status": status,
            "document_version": document_version,
            "search": search,
            "active_only": active_only,
        }

        with self.transaction_manager.transaction() as session:

            product_repository = OEMProductRepository(
                session
            )

            document_repository = OEMDocumentRepository(
                session
            )

            self._get_required_product(
                product_repository,
                product_id,
            )

            documents = document_repository.list_documents(
                product_id=product_id,
                offset=offset,
                limit=limit,
                **filters,
            )

            total = document_repository.count_documents(
                product_id=product_id,
                **filters,
            )

            response = self._build_list_response(
                documents,
                total,
                offset,
                limit,
            )

        return response

    # ==================================================
    # SEARCH DOCUMENT METADATA
    # ==================================================

    def search_documents(
        self,
        product_id: UUID,
        search: str,
        offset: int = 0,
        limit: int = 100,
        active_only: bool = True,
    ) -> OEMDocumentListResponse:

        search = self._validate_text(
            search,
            "Search",
            255,
        )

        return self.list_product_documents(
            product_id=product_id,
            offset=offset,
            limit=limit,
            search=search,
            active_only=active_only,
        )

    # ==================================================
    # FILTER DOCUMENTS BY TYPE
    # ==================================================

    def get_documents_by_type(
        self,
        product_id: UUID,
        document_type: str,
        offset: int = 0,
        limit: int = 100,
        active_only: bool = True,
    ) -> OEMDocumentListResponse:

        document_type = self._validate_document_type(
            document_type
        )

        return self.list_product_documents(
            product_id=product_id,
            offset=offset,
            limit=limit,
            document_type=document_type,
            active_only=active_only,
        )

    # ==================================================
    # FILTER DOCUMENTS BY STATUS
    # ==================================================

    def get_documents_by_status(
        self,
        product_id: UUID,
        status: str,
        offset: int = 0,
        limit: int = 100,
        active_only: bool = True,
    ) -> OEMDocumentListResponse:

        status = self._validate_document_status(
            status
        )

        return self.list_product_documents(
            product_id=product_id,
            offset=offset,
            limit=limit,
            status=status,
            active_only=active_only,
        )

    # ==================================================
    # FILTER DOCUMENTS BY VERSION
    # ==================================================

    def get_documents_by_version(
        self,
        product_id: UUID,
        document_version: str,
        offset: int = 0,
        limit: int = 100,
        active_only: bool = True,
    ) -> OEMDocumentListResponse:

        document_version = self._validate_text(
            document_version,
            "Document version",
            100,
        )

        return self.list_product_documents(
            product_id=product_id,
            offset=offset,
            limit=limit,
            document_version=document_version,
            active_only=active_only,
        )

    # ==================================================
    # UPDATE DOCUMENT METADATA
    # ==================================================

    def update_document(
        self,
        document_id: UUID,
        data: OEMDocumentUpdate,
    ) -> OEMDocumentResponse:

        self._validate_uuid(
            document_id,
            "Document ID",
        )

        if not isinstance(data, OEMDocumentUpdate):

            raise ValidationError(
                "Invalid OEM document update request."
            )

        updates = data.model_dump(
            exclude_unset=True,
            mode="json",
        )

        # Preserve Python date objects for database fields.
        if "publication_date" in updates:

            updates["publication_date"] = (
                data.publication_date
            )

        with self.transaction_manager.transaction() as session:

            repository = OEMDocumentRepository(
                session
            )

            document = self._get_required_document(
                repository,
                document_id,
                for_update=True,
            )

            changed = False

            for field_name, value in updates.items():

                if getattr(document, field_name) != value:

                    setattr(
                        document,
                        field_name,
                        value,
                    )

                    changed = True

            if changed:

                session.flush()

                repository.refresh(document)

            response = OEMDocumentResponse.model_validate(
                document
            )

        if changed:

            logger.info(
                "OEM document metadata updated: "
                "document_id=%s",
                document_id,
            )

        return response

    # ==================================================
    # INTERNAL DOCUMENT LIFECYCLE MANAGEMENT
    # ==================================================

    def _change_document_active_status(
        self,
        document_id: UUID,
        is_active: bool,
    ) -> OEMDocumentResponse:

        self._validate_uuid(
            document_id,
            "Document ID",
        )

        self._validate_boolean(
            is_active,
            "Active status",
        )

        with self.transaction_manager.transaction() as session:

            repository = OEMDocumentRepository(
                session
            )

            document = self._get_required_document(
                repository,
                document_id,
                for_update=True,
            )

            changed = document.is_active != is_active

            if changed:

                document.is_active = is_active

                session.flush()

                repository.refresh(document)

            response = OEMDocumentResponse.model_validate(
                document
            )

        if changed:

            logger.info(
                "OEM document active status updated: "
                "document_id=%s is_active=%s",
                document_id,
                is_active,
            )

        return response

    # ==================================================
    # ACTIVATE DOCUMENT
    # ==================================================

    def activate_document(
        self,
        document_id: UUID,
    ) -> OEMDocumentResponse:

        return self._change_document_active_status(
            document_id,
            True,
        )

    # ==================================================
    # DEACTIVATE DOCUMENT
    # ==================================================

    def deactivate_document(
        self,
        document_id: UUID,
    ) -> OEMDocumentResponse:

        return self._change_document_active_status(
            document_id,
            False,
        )

    # ==================================================
    # DOCUMENT SUMMARY
    # ==================================================

    def get_document_summary(
        self,
        product_id: UUID | None = None,
    ) -> OEMDocumentSummary:

        with self.transaction_manager.transaction() as session:

            document_repository = OEMDocumentRepository(
                session
            )

            if product_id is not None:

                product_repository = OEMProductRepository(
                    session
                )

                self._get_required_product(
                    product_repository,
                    product_id,
                )

            summary = document_repository.get_document_summary(
                product_id
            )

            response = OEMDocumentSummary(
                **summary
            )

        return response

    # ==================================================
    # RETRIEVE INTERNAL STORAGE METADATA
    # ==================================================

    def _get_storage_metadata(
        self,
        document_id: UUID,
    ) -> tuple[OEMDocumentResponse, str]:

        with self.transaction_manager.transaction() as session:

            repository = OEMDocumentRepository(
                session
            )

            document = self._get_required_document(
                repository,
                document_id,
            )

            metadata = OEMDocumentResponse.model_validate(
                document
            )

            file_path = document.file_path

        return metadata, file_path

    # ==================================================
    # DOWNLOAD ORIGINAL DOCUMENT
    # ==================================================

    def download_document(
        self,
        document_id: UUID,
    ) -> OEMDocumentDownload:

        metadata, file_path = self._get_storage_metadata(
            document_id
        )

        content = self.file_storage_service.read_file(
            file_path
        )

        actual_size = len(content)

        if actual_size != metadata.file_size:

            logger.error(
                "OEM document size mismatch: "
                "document_id=%s expected_size=%s "
                "actual_size=%s",
                document_id,
                metadata.file_size,
                actual_size,
            )

            raise FileStorageError(
                "Document integrity verification failed. "
                "The stored document size does not match "
                "the original document."
            )

        actual_hash = sha256(content).hexdigest()

        if actual_hash != metadata.file_hash:

            logger.error(
                "OEM document hash mismatch: "
                "document_id=%s",
                document_id,
            )

            raise FileStorageError(
                "Document integrity verification failed. "
                "The stored document content has changed."
            )

        mime_type = self.MIME_TYPES.get(
            metadata.file_type
        )

        if mime_type is None:

            raise FileStorageError(
                "The stored document has an "
                "unsupported file type."
            )

        response = OEMDocumentDownload(
            document_id=metadata.id,
            file_name=metadata.file_name,
            file_type=metadata.file_type,
            mime_type=mime_type,
            file_size=actual_size,
            content=content,
        )

        logger.info(
            "OEM document prepared for download: "
            "document_id=%s file_size=%s",
            document_id,
            actual_size,
        )

        return response

    # ==================================================
    # VERIFY PHYSICAL DOCUMENT INTEGRITY
    # ==================================================

    def verify_document_integrity(
        self,
        document_id: UUID,
    ) -> OEMDocumentIntegrity:

        metadata, file_path = self._get_storage_metadata(
            document_id
        )

        try:

            actual_size = (
                self.file_storage_service.get_file_size(
                    file_path
                )
            )

            size_matches = (
                actual_size == metadata.file_size
            )

            hash_matches = (
                self.file_storage_service.verify_integrity(
                    file_path=file_path,
                    expected_hash=metadata.file_hash,
                )
            )

        except ResourceNotFoundError:

            logger.warning(
                "OEM integrity verification failed: "
                "document_id=%s reason=file_missing",
                document_id,
            )

            return OEMDocumentIntegrity(
                document_id=metadata.id,
                file_exists=False,
                size_matches=False,
                hash_matches=False,
            )

        response = OEMDocumentIntegrity(
            document_id=metadata.id,
            file_exists=True,
            size_matches=size_matches,
            hash_matches=hash_matches,
        )

        if response.is_valid:

            logger.info(
                "OEM document integrity verified: "
                "document_id=%s",
                document_id,
            )

        else:

            logger.warning(
                "OEM document integrity verification failed: "
                "document_id=%s size_matches=%s "
                "hash_matches=%s",
                document_id,
                size_matches,
                hash_matches,
            )

        return response
