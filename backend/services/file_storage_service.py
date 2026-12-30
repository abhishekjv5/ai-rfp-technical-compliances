
import hashlib
import os
import tempfile

from pathlib import Path
from typing import Literal
from uuid import UUID, uuid4

from backend.core import file_formats
from backend.core.config import BASE_DIR, settings

from backend.core.exceptions import (
    FileStorageError,
    FileValidationError,
    ResourceNotFoundError,
)

from backend.core.logging_config import get_logger

from backend.schemas.file import (
    StoredFile,
    ValidatedFile,
)


logger = get_logger(__name__)


class FileStorageService:
    """Manage local storage of validated documents."""

    SUPPORTED_TYPES = file_formats.UPLOAD_TYPES

    SUPPORTED_CATEGORIES = {
        "rfp",
        "oem",
    }

    def __init__(
        self,
        upload_dir: str | Path | None = None,
    ) -> None:

        root = Path(
            settings.UPLOAD_DIR
            if upload_dir is None
            else upload_dir
        )

        if not root.is_absolute():

            root = BASE_DIR / root

        self.storage_root = root.resolve()

        try:

            self.storage_root.mkdir(
                parents=True,
                exist_ok=True,
            )

            for category in self.SUPPORTED_CATEGORIES:

                (self.storage_root / category).mkdir(
                    exist_ok=True,
                )

        except OSError as exc:

            raise FileStorageError(
                "Unable to initialize document storage."
            ) from exc

    # --------------------------------------------------
    # Storage path validation
    # --------------------------------------------------

    def _resolve_path(
        self,
        file_path: str,
    ) -> Path:

        if not isinstance(file_path, str):

            raise FileStorageError(
                "Invalid storage path."
            )

        if not file_path or "\\" in file_path:

            raise FileStorageError(
                "Invalid storage path."
            )

        parts = file_path.split("/")

        if len(parts) != 3:

            raise FileStorageError(
                "Invalid storage path structure."
            )

        category, owner, filename = parts

        if category not in self.SUPPORTED_CATEGORIES:

            raise FileStorageError(
                "Invalid document category."
            )

        try:

            owner_id = UUID(owner)

            document_name, extension = filename.rsplit(
                ".",
                1,
            )

            document_id = UUID(document_name)

        except (ValueError, AttributeError) as exc:

            raise FileStorageError(
                "Invalid document storage identifiers."
            ) from exc

        if (
            str(owner_id) != owner
            or str(document_id) != document_name
            or extension not in self.SUPPORTED_TYPES
        ):

            raise FileStorageError(
                "Invalid document storage path."
            )

        candidate = self.storage_root.joinpath(*parts)

        try:

            current = self.storage_root

            for part in parts:

                current = current / part

                if current.is_symlink() or current.is_junction():

                    raise FileStorageError(
                        "Storage links are not permitted."
                    )

            resolved = candidate.resolve()

            if not resolved.is_relative_to(
                self.storage_root
            ):

                raise FileStorageError(
                    "Storage path is outside the upload directory."
                )

            return resolved

        except (OSError, RuntimeError) as exc:

            raise FileStorageError(
                "Unable to resolve the storage path."
            ) from exc

    # --------------------------------------------------
    # Content integrity validation
    # --------------------------------------------------

    def _verify_content(
        self,
        validated_file: ValidatedFile,
        content: bytes,
    ) -> None:

        if not isinstance(content, bytes):

            raise FileValidationError(
                "File content must be provided as bytes."
            )

        if len(content) != validated_file.file_size:

            raise FileValidationError(
                "File size does not match validated metadata."
            )

        actual_hash = hashlib.sha256(
            content
        ).hexdigest()

        if actual_hash != validated_file.file_hash:

            raise FileValidationError(
                "File hash does not match validated metadata."
            )

    # --------------------------------------------------
    # Save document
    # --------------------------------------------------

    def save_file(
        self,
        validated_file: ValidatedFile,
        content: bytes,
        document_category: Literal["rfp", "oem"],
        owner_id: UUID,
    ) -> StoredFile:

        if document_category not in self.SUPPORTED_CATEGORIES:

            raise FileStorageError(
                "Invalid document category."
            )

        if not isinstance(owner_id, UUID):

            raise FileStorageError(
                "Storage owner must be a valid UUID."
            )

        self._verify_content(
            validated_file,
            content,
        )

        document_id = uuid4()

        file_path = (
            f"{document_category}/"
            f"{owner_id}/"
            f"{document_id}.{validated_file.file_type}"
        )

        destination = self._resolve_path(
            file_path
        )

        stored_file = StoredFile(
            **validated_file.model_dump(),
            document_id=document_id,
            owner_id=owner_id,
            document_category=document_category,
            file_path=file_path,
        )

        temporary_path = None

        try:

            destination.parent.mkdir(
                parents=True,
                exist_ok=True,
            )

            if destination.exists():

                raise FileStorageError(
                    "The destination file already exists."
                )

            with tempfile.NamedTemporaryFile(
                mode="wb",
                dir=destination.parent,
                prefix=".upload-",
                suffix=".tmp",
                delete=False,
            ) as temporary_file:

                temporary_path = Path(
                    temporary_file.name
                )

                temporary_file.write(content)

                temporary_file.flush()

                os.fsync(
                    temporary_file.fileno()
                )

            os.replace(
                temporary_path,
                destination,
            )

        except OSError as exc:

            logger.error(
                "File storage failed: "
                "document_id=%s error_type=%s",
                document_id,
                type(exc).__name__,
            )

            raise FileStorageError(
                "Unable to save the uploaded document."
            ) from exc

        finally:

            if temporary_path is not None:

                try:

                    temporary_path.unlink(
                        missing_ok=True
                    )

                except OSError:

                    logger.warning(
                        "Temporary file cleanup failed: "
                        "document_id=%s",
                        document_id,
                    )

        logger.info(
            "Document stored successfully: "
            "document_id=%s category=%s size_bytes=%s",
            document_id,
            document_category,
            stored_file.file_size,
        )

        return stored_file

    # --------------------------------------------------
    # Check file existence
    # --------------------------------------------------

    def file_exists(
        self,
        file_path: str,
    ) -> bool:

        path = self._resolve_path(
            file_path
        )

        try:

            return path.is_file()

        except OSError as exc:

            raise FileStorageError(
                "Unable to check document availability."
            ) from exc

    # --------------------------------------------------
    # Read stored document
    # --------------------------------------------------

    def read_file(
        self,
        file_path: str,
        *,
        expected_size: int | None = None,
    ) -> bytes:

        path = self._resolve_path(
            file_path
        )

        try:
            if expected_size is None:
                return path.read_bytes()
            if expected_size < 0:
                raise FileValidationError("Invalid expected file size.")
            # Read one extra byte to detect growth without loading an oversized replacement.
            with path.open("rb") as stream:
                content = stream.read(expected_size + 1)
            if len(content) != expected_size:
                raise FileValidationError("Stored document size mismatch.")
            return content

        except FileNotFoundError as exc:

            raise ResourceNotFoundError(
                "The stored document was not found."
            ) from exc

        except OSError as exc:

            raise FileStorageError(
                "Unable to read the stored document."
            ) from exc

    # --------------------------------------------------
    # Retrieve stored file size
    # --------------------------------------------------

    def get_file_size(
        self,
        file_path: str,
    ) -> int:

        path = self._resolve_path(
            file_path
        )

        try:

            if not path.is_file():

                raise ResourceNotFoundError(
                    "The stored document was not found."
                )

            return path.stat().st_size

        except FileNotFoundError as exc:

            raise ResourceNotFoundError(
                "The stored document was not found."
            ) from exc

        except OSError as exc:

            raise FileStorageError(
                "Unable to retrieve document size."
            ) from exc

    # --------------------------------------------------
    # Verify stored file integrity
    # --------------------------------------------------

    def verify_integrity(
        self,
        file_path: str,
        expected_hash: str,
    ) -> bool:

        path = self._resolve_path(
            file_path
        )

        sha256 = hashlib.sha256()

        try:

            with path.open("rb") as file:

                while chunk := file.read(1024 * 1024):

                    sha256.update(chunk)

        except FileNotFoundError as exc:

            raise ResourceNotFoundError(
                "The stored document was not found."
            ) from exc

        except OSError as exc:

            raise FileStorageError(
                "Unable to verify document integrity."
            ) from exc

        is_valid = (
            sha256.hexdigest() == expected_hash
        )

        if not is_valid:

            logger.warning(
                "Stored document integrity check failed."
            )

        return is_valid

    # --------------------------------------------------
    # Delete stored document
    # --------------------------------------------------

    def delete_file(
        self,
        file_path: str,
        missing_ok: bool = False,
    ) -> None:

        path = self._resolve_path(
            file_path
        )

        try:

            path.unlink(
                missing_ok=missing_ok
            )

        except FileNotFoundError as exc:

            raise ResourceNotFoundError(
                "The stored document was not found."
            ) from exc

        except OSError as exc:

            raise FileStorageError(
                "Unable to delete the stored document."
            ) from exc

        logger.info(
            "Document deletion operation completed."
        )
