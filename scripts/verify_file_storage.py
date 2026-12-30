
import json

from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

import pymupdf

from backend.core.logging_config import (
    configure_logging,
    shutdown_logging,
)

from backend.services.file_validation_service import (
    FileValidationService,
)

from backend.services.file_storage_service import (
    FileStorageService,
)


def create_sample_pdf():

    with pymupdf.open() as document:

        page = document.new_page()

        page.insert_text(
            (72, 72),
            "Enterprise Storage Technical Requirements",
        )

        page.insert_text(
            (72, 100),
            "Minimum 500 TB usable storage capacity.",
        )

        return document.tobytes()


def main():

    configure_logging()

    try:

        with TemporaryDirectory(
            prefix="rfp-storage-verification-"
        ) as temporary_directory:

            validation_service = (
                FileValidationService()
            )

            storage_service = FileStorageService(
                upload_dir=Path(temporary_directory),
            )

            project_id = uuid4()

            content = create_sample_pdf()

            print("\n1. Validating document")

            validated_file = validation_service.validate(
                file_name="enterprise_rfp.pdf",
                content=content,
            )

            print("\n2. Storing document")

            stored_file = storage_service.save_file(
                validated_file=validated_file,
                content=content,
                document_category="rfp",
                owner_id=project_id,
            )

            print(
                json.dumps(
                    stored_file.model_dump(mode="json"),
                    indent=4,
                )
            )

            print("\n3. Physical file location")

            physical_path = (
                storage_service.storage_root
                / stored_file.file_path
            )

            print(physical_path)

            print("\n4. Checking file existence")

            exists = storage_service.file_exists(
                stored_file.file_path
            )

            print("File exists:", exists)

            assert exists

            print("\n5. Reading stored file")

            retrieved_content = storage_service.read_file(
                stored_file.file_path
            )

            print(
                "Content matches:",
                retrieved_content == content,
            )

            assert retrieved_content == content

            print("\n6. Checking file size")

            physical_size = storage_service.get_file_size(
                stored_file.file_path
            )

            print("Stored size:", physical_size)
            print("Original size:", len(content))

            assert physical_size == len(content)

            print("\n7. Verifying file integrity")

            integrity = storage_service.verify_integrity(
                file_path=stored_file.file_path,
                expected_hash=stored_file.file_hash,
            )

            print("Integrity verified:", integrity)

            assert integrity

            print("\n8. Deleting test document")

            storage_service.delete_file(
                stored_file.file_path
            )

            exists = storage_service.file_exists(
                stored_file.file_path
            )

            print("File exists after deletion:", exists)

            assert not exists

            print(
                "\nFile storage verification completed successfully."
            )

    finally:

        shutdown_logging()


if __name__ == "__main__":

    main()
