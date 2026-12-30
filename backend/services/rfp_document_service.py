
from collections.abc import Callable
from uuid import UUID
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from hashlib import sha256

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

from backend.database.transaction import (
    TransactionManager,
)

from backend.models.rfp_document import RFPDocument

from backend.repositories.project_repository import (
    ProjectRepository,
)

from backend.repositories.rfp_document_repository import (
    RFPDocumentRepository,
)

from backend.schemas.file import StoredFile

from backend.schemas.rfp_document import (
    RFPDocumentUpload,
    RFPDocumentResponse,
    RFPDocumentListResponse,
    RFPDocumentStatus,
    RFPDocumentSummary,
    RFPDocumentDownload,
    RFPDocumentIntegrityResponse,
)

from backend.services.file_validation_service import (
    FileValidationService,
)

from backend.services.file_storage_service import (
    FileStorageService,
)


logger = get_logger(__name__)


class RFPDocumentService:


    DUPLICATE_FILE_CONSTRAINT = (
    "uq_rfp_documents_project_file_hash"
    )

    ALLOWED_UPLOAD_PROJECT_STATUSES = {
        "draft",
        "in_progress",
    }

    VALID_DOCUMENT_STATUSES = {
        "uploaded",
        "processing",
        "processed",
        "failed",
    }

    MIME_TYPES = file_formats.MIME_TYPES

    # ==================================================
    # Constructor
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
    # Internal validation helpers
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

    @classmethod
    def _validate_document_status(
        cls,
        status: str,
    ) -> None:

        if (
            not isinstance(status, str)
            or status not in cls.VALID_DOCUMENT_STATUSES
        ):

            raise ValidationError(
                "Invalid RFP document status."
            )

    # ==================================================
    # Retrieve required project
    # ==================================================

    def _get_required_project(
        self,
        repository: ProjectRepository,
        project_id: UUID,
        *,
        for_update: bool = False,
    ):

        self._validate_uuid(
            project_id,
            "Project ID",
        )

        project = (
            repository.get_for_update(project_id)
            if for_update
            else repository.get_by_id(project_id)
        )

        if project is None:

            raise ResourceNotFoundError(
                "The requested project was not found."
            )

        return project

    # ==================================================
    # Retrieve required document
    # ==================================================

    def _get_required_document(
        self,
        repository: RFPDocumentRepository,
        document_id: UUID,
    ) -> RFPDocument:

        self._validate_uuid(
            document_id,
            "Document ID",
        )

        document = repository.get_by_id(
            document_id
        )

        if document is None:

            raise ResourceNotFoundError(
                "The requested RFP document was not found."
            )

        return document

    # ==================================================
    # Build paginated response
    # ==================================================

    @staticmethod
    def _build_list_response(
        documents: list[RFPDocument],
        total: int,
        offset: int,
        limit: int,
    ) -> RFPDocumentListResponse:

        return RFPDocumentListResponse(
            items=[
                RFPDocumentResponse.model_validate(document)
                for document in documents
            ],
            total=total,
            offset=offset,
            limit=limit,
        )

    # ==================================================
    # Compensating file cleanup
    # ==================================================

    # ==================================================
    # Identify duplicate document constraint violation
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
            and table_name == "rfp_documents"
            and constraint_name
            == cls.DUPLICATE_FILE_CONSTRAINT
        )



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
                "Compensating file cleanup completed: "
                "document_id=%s",
                stored_file.document_id,
            )

        except Exception as cleanup_error:

            logger.error(
                "Compensating file cleanup failed: "
                "document_id=%s error_type=%s",
                stored_file.document_id,
                type(cleanup_error).__name__,
            )

    # ==================================================
    # Upload RFP document
    # ==================================================

    def upload_document(
        self,
        data: RFPDocumentUpload,
    ) -> RFPDocumentResponse:

        if not isinstance(data, RFPDocumentUpload):

            raise ValidationError(
                "Invalid RFP document upload request."
            )

        self._validate_uuid(
            data.project_id,
            "Project ID",
        )

        validated_file = self.file_validation_service.validate(
            file_name=data.file_name,
            content=data.content,
        )

        stored_file: StoredFile | None = None

        commit_pending = False

        try:

            with self.transaction_manager.transaction() as session:

                project_repository = ProjectRepository(
                    session
                )

                document_repository = RFPDocumentRepository(
                    session
                )

                project = self._get_required_project(
                    project_repository,
                    data.project_id,
                    for_update=True,
                )

                if (
                    project.status
                    not in self.ALLOWED_UPLOAD_PROJECT_STATUSES
                ):

                    raise InvalidStateError(
                        "RFP documents can only be uploaded "
                        "to draft or in-progress projects."
                    )

                existing_document = (
                    document_repository.get_by_file_hash(
                        project_id=project.id,
                        file_hash=validated_file.file_hash,
                    )
                )

                if existing_document is not None:

                    raise DuplicateResourceError(
                        "An identical RFP document already "
                        "exists in this project."
                    )

                stored_file = self.file_storage_service.save_file(
                    validated_file=validated_file,
                    content=data.content,
                    document_category="rfp",
                    owner_id=project.id,
                )

                document = RFPDocument(
                    id=stored_file.document_id,
                    project_id=project.id,
                    file_name=stored_file.file_name,
                    file_path=stored_file.file_path,
                    file_type=stored_file.file_type,
                    file_size=stored_file.file_size,
                    file_hash=stored_file.file_hash,
                    status="uploaded",
                )

                document_repository.add(document)

                document_repository.refresh(document)
                stage_upload(session, stored_file)

                response = (
                    RFPDocumentResponse.model_validate(
                        document
                    )
                )

                # The next operation is transaction exit,
                # which attempts to commit the transaction.
                commit_pending = True

        except Exception as error:

            if stored_file is not None:

                if not commit_pending:

                    self._cleanup_stored_file(
                        stored_file
                    )

                else:

                    logger.error(
                        "Upload transaction outcome requires "
                        "reconciliation: document_id=%s "
                        "project_id=%s",
                        stored_file.document_id,
                        stored_file.owner_id,
                    )

            if self._is_duplicate_document_error(error):

                logger.warning(
                    "Duplicate RFP document rejected "
                    "by database constraint: project_id=%s",
                    data.project_id,
                )

                raise DuplicateResourceError(
                    "An identical RFP document already "
                    "exists in this project."
                ) from error

            raise


        logger.info(
            "RFP document uploaded successfully: "
            "document_id=%s project_id=%s "
            "file_type=%s file_size=%s",
            response.id,
            response.project_id,
            response.file_type,
            response.file_size,
        )

        return response

    # ==================================================
    # Retrieve document metadata
    # ==================================================

    def get_document(
        self,
        document_id: UUID,
    ) -> RFPDocumentResponse:

        with self.transaction_manager.transaction() as session:

            repository = RFPDocumentRepository(
                session
            )

            document = self._get_required_document(
                repository,
                document_id,
            )

            response = RFPDocumentResponse.model_validate(
                document
            )

        return response

    # ==================================================
    # List documents associated with a project
    # ==================================================

    def list_project_documents(
        self,
        project_id: UUID,
        offset: int = 0,
        limit: int = 100,
    ) -> RFPDocumentListResponse:

        self._validate_pagination(
            offset,
            limit,
        )

        with self.transaction_manager.transaction() as session:

            project_repository = ProjectRepository(
                session
            )

            document_repository = RFPDocumentRepository(
                session
            )

            self._get_required_project(
                project_repository,
                project_id,
            )

            documents = document_repository.get_by_project(
                project_id=project_id,
                offset=offset,
                limit=limit,
            )

            total = document_repository.count_by_project(
                project_id
            )

            response = self._build_list_response(
                documents,
                total,
                offset,
                limit,
            )

        return response

    # ==================================================
    # Filter documents by processing status
    # ==================================================

    def get_documents_by_status(
        self,
        project_id: UUID,
        status: RFPDocumentStatus,
        offset: int = 0,
        limit: int = 100,
    ) -> RFPDocumentListResponse:

        self._validate_document_status(status)

        self._validate_pagination(
            offset,
            limit,
        )

        with self.transaction_manager.transaction() as session:

            project_repository = ProjectRepository(
                session
            )

            document_repository = RFPDocumentRepository(
                session
            )

            self._get_required_project(
                project_repository,
                project_id,
            )

            documents = document_repository.get_by_status(
                project_id=project_id,
                status=status,
                offset=offset,
                limit=limit,
            )

            total = document_repository.count_by_status(
                project_id=project_id,
                status=status,
            )

            response = self._build_list_response(
                documents,
                total,
                offset,
                limit,
            )

        return response

    # ==================================================
    # Project document processing summary
    # ==================================================

    def get_document_summary(
        self,
        project_id: UUID,
    ) -> RFPDocumentSummary:

        with self.transaction_manager.transaction() as session:

            project_repository = ProjectRepository(
                session
            )

            document_repository = RFPDocumentRepository(
                session
            )

            self._get_required_project(
                project_repository,
                project_id,
            )

            summary = document_repository.get_status_summary(
                project_id
            )

            response = RFPDocumentSummary(
                **summary
            )

        return response

    
    # ==================================================
    # Retrieve internal document storage metadata
    # ==================================================

    def _get_storage_metadata(
        self,
        document_id: UUID,
    ) -> tuple[RFPDocumentResponse, str]:

        with self.transaction_manager.transaction() as session:

            repository = RFPDocumentRepository(
                session
            )

            document = self._get_required_document(
                repository,
                document_id,
            )

            metadata = (
                RFPDocumentResponse.model_validate(
                    document
                )
            )

            file_path = document.file_path

        return metadata, file_path

    # ==================================================
    # Download original RFP document
    # ==================================================

    def download_document(
        self,
        document_id: UUID,
    ) -> RFPDocumentDownload:

        metadata, file_path = (
            self._get_storage_metadata(
                document_id
            )
        )

        content = self.file_storage_service.read_file(
            file_path
        )

        actual_size = len(content)

        if actual_size != metadata.file_size:

            logger.error(
                "RFP document size mismatch: "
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
                "RFP document hash mismatch: "
                "document_id=%s",
                document_id,
            )

            raise FileStorageError(
                "Document integrity verification failed. "
                "The stored document content has changed."
            )

        response = RFPDocumentDownload(
            document_id=metadata.id,
            file_name=metadata.file_name,
            file_type=metadata.file_type,
            mime_type=self.MIME_TYPES[
                metadata.file_type
            ],
            file_size=actual_size,
            content=content,
        )

        logger.info(
            "RFP document prepared for download: "
            "document_id=%s file_size=%s",
            document_id,
            actual_size,
        )

        return response

    # ==================================================
    # Verify physical document integrity
    # ==================================================

    def verify_document_integrity(
        self,
        document_id: UUID,
    ) -> RFPDocumentIntegrityResponse:

        metadata, file_path = (
            self._get_storage_metadata(
                document_id
            )
        )

        try:

            actual_size = (
                self.file_storage_service.get_file_size(
                    file_path
                )
            )

            if actual_size != metadata.file_size:

                logger.warning(
                    "RFP integrity verification failed: "
                    "document_id=%s reason=size_mismatch",
                    document_id,
                )

                return RFPDocumentIntegrityResponse(
                    document_id=metadata.id,
                    file_exists=True,
                    is_valid=False,
                    expected_hash=metadata.file_hash,
                    message=(
                        "The stored document size does "
                        "not match the original document."
                    ),
                )

            is_valid = (
                self.file_storage_service.verify_integrity(
                    file_path=file_path,
                    expected_hash=metadata.file_hash,
                )
            )

        except ResourceNotFoundError:

            logger.warning(
                "RFP integrity verification failed: "
                "document_id=%s reason=file_missing",
                document_id,
            )

            return RFPDocumentIntegrityResponse(
                document_id=metadata.id,
                file_exists=False,
                is_valid=False,
                expected_hash=metadata.file_hash,
                message=(
                    "The physical document could not "
                    "be found."
                ),
            )

        if not is_valid:

            logger.warning(
                "RFP integrity verification failed: "
                "document_id=%s reason=hash_mismatch",
                document_id,
            )

            return RFPDocumentIntegrityResponse(
                document_id=metadata.id,
                file_exists=True,
                is_valid=False,
                expected_hash=metadata.file_hash,
                message=(
                    "The stored document content "
                    "does not match the original document."
                ),
            )

        logger.info(
            "RFP document integrity verified: "
            "document_id=%s",
            document_id,
        )

        return RFPDocumentIntegrityResponse(
            document_id=metadata.id,
            file_exists=True,
            is_valid=True,
            expected_hash=metadata.file_hash,
            message=(
                "Document integrity verification "
                "completed successfully."
            ),
        )

