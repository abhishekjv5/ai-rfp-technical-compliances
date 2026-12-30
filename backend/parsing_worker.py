"""Run with python -m backend.parsing_worker [--once] on a trusted Docker host."""

import argparse
import subprocess
import time
from uuid import uuid4

from backend.core.config import settings
from backend.database.connection import SessionLocal
from backend.schemas.parsing import ParsedDocument
from backend.services.file_storage_service import FileStorageService
from backend.services.parsing_queue import ParsingQueue, REVISION

IMAGE = f"rfp-parser:{REVISION}"
LIMITS = ("MAX_UPLOAD_SIZE_MB", "MAX_FILENAME_LENGTH", "MAX_ARCHIVE_SIZE_MB",
          "MAX_ARCHIVE_ENTRIES", "MAX_COMPRESSION_RATIO")


def isolated_reader(source, data, *, ocr=False, review_page=None):
    command = ["rfp-parser:ocr-v1" if ocr else IMAGE]
    if review_page is not None:
        if not ocr or source.file_type != "pdf" or type(review_page) is not int or review_page < 1:
            raise ValueError("Invalid OCR page.")
        command = ["rfp-parser:ocr-page-v1", str(review_page)]
    name = f"rfp-parse-{uuid4().hex}"
    args = [
        "docker", "run", "--pull=never", "--rm", "-i", "--name", name,
        "--network=none", "--read-only", "--user=65534:65534", "--cap-drop=ALL",
        "--security-opt=no-new-privileges", "--memory=1g", "--memory-swap=1g",
        "--cpus=1", "--pids-limit=32", "--log-driver=none",
        "--tmpfs=/tmp:rw,noexec,nosuid,nodev,size=64m",
    ]
    for key in LIMITS:
        args.extend(["-e", f"{key}={getattr(settings, key)}"])
    request = source.model_dump_json().encode() + b"\n" + data
    try:
        result = subprocess.run([*args, *command], input=request, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, check=True, timeout=105)
    except subprocess.TimeoutExpired:
        subprocess.run(["docker", "kill", name], timeout=10, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, check=False)
        raise
    if len(result.stdout) > 64 * 1024 * 1024:
        raise ValueError("Parser output limit exceeded.")
    return ParsedDocument.model_validate_json(result.stdout)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    from backend.services.pdf_review import stage_map
    queue = ParsingQueue(SessionLocal, FileStorageService(), map_writer=stage_map)
    while True:
        # Leave queued work untouched if the runtime or local image is unavailable.
        subprocess.run(["docker", "image", "inspect", IMAGE], check=True,
                       stdout=subprocess.DEVNULL, timeout=15)
        key = queue.run_once(isolated_reader)
        if args.once:
            return
        if key is None:
            time.sleep(3)


if __name__ == "__main__":
    main()
