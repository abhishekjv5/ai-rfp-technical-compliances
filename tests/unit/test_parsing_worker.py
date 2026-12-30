import subprocess
from types import SimpleNamespace

import pytest

from backend.parsing_worker import isolated_reader
from backend.schemas.file import StoredFile
from backend.services.document_parsing_service import parse_document

pytestmark = pytest.mark.unit


def test_container_boundary(monkeypatch, tmp_path):
    from backend.services.file_storage_service import FileStorageService
    from backend.services.file_validation_service import FileValidationService
    from uuid import uuid4

    data = b"Example"
    storage = FileStorageService(upload_dir=tmp_path)
    source = storage.save_file(FileValidationService().validate("test.txt", data), data, "rfp", uuid4())
    expected = parse_document(source, data)

    def run(args, **kwargs):
        assert {"--network=none", "--read-only", "--cap-drop=ALL", "--memory=1g",
                "--user=65534:65534", "--pull=never"} <= set(args)
        assert not any("POSTGRES" in arg or "KEY" in arg for arg in args)
        meta, content = kwargs["input"].split(b"\n", 1)
        assert StoredFile.model_validate_json(meta) == source and content == data
        return SimpleNamespace(stdout=expected.model_dump_json().encode())

    monkeypatch.setattr(subprocess, "run", run)
    assert isolated_reader(source, data) == expected
