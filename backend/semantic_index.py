"""Manual, one-document semantic indexing. No external requests without --live."""

import argparse
import asyncio
import getpass
import os
import sys
from hashlib import sha256
from uuid import UUID
from contextlib import nullcontext

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from backend.ai.config import AISettings
from backend.ai.semantic import EMB, GEN, Entry, GeminiSemantic, analyze, entries, planning_input
from backend.core.exceptions import ApplicationError, AIProviderError, AIResponseError
from backend.database.connection import SessionLocal
from backend.models import OEMDocument, ParsingJob, RFPDocument, SemanticChunk
from backend.services.file_storage_service import FileStorageService
from backend.services.parsing_preview import load_preview
from backend.services.parsing_queue import _snapshot


def snapshot(session, job_id, lock=False):
    job = session.get(ParsingJob, job_id)
    if not job or job.status != "complete":
        raise ValueError("Choose a completed job.")
    stored = _snapshot(session, job, lock=lock)
    preview = load_preview(lambda: nullcontext(session), stored.document_category,
                           stored.owner_id, stored.document_id, job_id)
    if not preview:
        raise ValueError("Job is stale, inaccessible or needs review.")
    exists = session.scalar(select(SemanticChunk.position).where(
        SemanticChunk.job_id == job_id, SemanticChunk.profile == EMB.profile).limit(1))
    if exists is not None:
        raise ValueError("Already indexed for this profile.")
    return stored, preview[1]


def prepare(sessions, storage, job_id):
    with sessions() as session:
        stored, parsed = snapshot(session, job_id)
    data = storage.read_file(stored.file_path, expected_size=stored.file_size)
    if sha256(data).hexdigest() != stored.file_hash:
        raise ValueError("File changed.")
    return stored, parsed, entries(parsed), data if stored.file_type == "pdf" else None


def publish(sessions, storage, job_id, stored, parsed, output):
    request, refs, result = output
    result.validate_for(request).require_live()
    if request.profile != EMB.profile or request.purpose != "document":
        raise ValueError("Wrong embedding profile.")
    if not storage.verify_integrity(stored.file_path, stored.file_hash):
        raise ValueError("File changed.")
    with sessions.begin() as session:
        if snapshot(session, job_id, lock=True) != (stored, parsed):
            raise ValueError("Source changed.")
        for i, (item, links, vector) in enumerate(zip(request.items, refs, result.items, strict=True)):
            session.add(SemanticChunk(job_id=job_id, position=i, profile=result.profile,
                                      planner=GEN.model, content=item.text, sources=links,
                                      embedding=list(vector.vector)))


def list_jobs():
    with SessionLocal() as session:
        for doc, column in ((RFPDocument, ParsingJob.rfp_id), (OEMDocument, ParsingJob.oem_id)):
            latest = (select(ParsingJob.id).where(column == doc.id)
                      .order_by(ParsingJob.created_at.desc(), ParsingJob.id.desc())
                      .limit(1).correlate(doc).scalar_subquery())
            for key, name in session.execute(select(ParsingJob.id, doc.file_name)
                    .select_from(doc).join(ParsingJob, column == doc.id)
                    .where(ParsingJob.id == latest, ParsingJob.status == "complete")):
                print(key, ascii(name))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    choice = parser.add_mutually_exclusive_group(required=True)
    choice.add_argument("--list", action="store_true", help="List latest completed job IDs")
    choice.add_argument("--demo", action="store_true", help="Synthetic text only, no database writes")
    choice.add_argument("--job", type=UUID, help="Current completed parsing job ID")
    parser.add_argument("--live", action="store_true", help="Send this input to Google Gemini")
    args = parser.parse_args()
    if args.list:
        return list_jobs()
    if args.demo:
        source = [Entry(text, {"block_id": str(i)}) for i, text in enumerate((
            "Storage must provide 500 TB usable capacity.",
            "Capacity excludes compression and deduplication.",
            "Support must be available for five years.",
        ), 1)]
        pdf = None
    else:
        storage = FileStorageService()
        stored, parsed, source, pdf = prepare(SessionLocal, storage, args.job)
        print(stored.document_category, ascii(stored.file_name), stored.file_hash)
    planning_input(source, pdf)
    print(len(source), "source entries.", "Original PDF included." if pdf else "Text and locations only.")
    if not args.live:
        print("Preflight only. Add --live to run Gemini grouping and embedding.")
        return
    print(GEN.model, "+", EMB.model, "via Google. Up to two requests. Charges may apply.")
    if not args.demo:
        if input("Type SEND to authorize this document for both Google models: ") != "SEND":
            return
    key = os.getenv("GEMINI_API_KEY")
    if not key:
        if not sys.stdin.isatty():
            raise ValueError("An interactive key prompt is required.")
        key = getpass.getpass("Gemini API key (hidden): ")
    settings = AISettings(_env_file=None, enabled=True, generation=GEN, embeddings=EMB,
                          generation_key=key, embeddings_key=key)
    provider = GeminiSemantic(settings, authorized=True)
    output = asyncio.run(analyze(provider, source, pdf))
    output[2].require_live()
    if args.demo:
        for item in output[0].items:
            print("Group", item.source_id, ascii(item.text))
    else:
        publish(SessionLocal, storage, args.job, stored, parsed, output)
    print(len(output[2].items), "verified 1536-dimensional vectors.",
          "Demo only. Nothing saved." if args.demo else "Stored in pgvector.")


if __name__ == "__main__":
    try:
        main()
    except AIResponseError:
        sys.exit("Invalid model output. Check coverage, source limits and vector dimensions.")
    except AIProviderError as error:
        detail = str(error) if str(error).startswith("Gemini HTTP ") else "Check model access, quota and credentials."
        sys.exit("Provider request failed. " + detail)
    except (ApplicationError, SQLAlchemyError, ValueError, KeyError, EOFError, OSError):
        sys.exit("Indexing stopped. Check job eligibility, database migration, API access, quota and model output.")
