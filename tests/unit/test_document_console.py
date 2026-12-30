from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from streamlit.testing.v1 import AppTest

from backend.services import parsing_dashboard
from backend.services.parsing_queue import ParsingQueue

pytestmark = pytest.mark.unit
APP = Path(__file__).resolve().parents[2] / "frontend/streamlit_app/app.py"


def test_empty_collections(monkeypatch):
    monkeypatch.setattr(parsing_dashboard, "owners", lambda *_: {})
    app = AppTest.from_file(str(APP), default_timeout=20).run()
    assert not app.exception
    assert app.button[0].label == "Create project"
    app.radio[0].set_value("OEM products").run()
    assert not app.exception
    assert app.button[0].label == "Create product"


def test_actions(monkeypatch):
    owner = uuid4()
    row = SimpleNamespace(id=uuid4(), file_hash="a"*64, file_name="example.pdf", file_size=100,
                          job=uuid4(), status="running", error_code=None)
    monkeypatch.setattr(parsing_dashboard, "owners", lambda *_: {owner: "Sample"})
    monkeypatch.setattr(parsing_dashboard, "documents", lambda *_: [row])
    monkeypatch.setattr("backend.core.config.settings.PARSING_AUTO_QUEUE", True)

    def cancel(self, key):
        assert key == row.job
        row.status = "cancelled"
        return True

    def enqueue(self, category, key, digest):
        assert (category, key, digest) == ("rfp", row.id, row.file_hash)
        row.job, row.status = uuid4(), "queued"

    monkeypatch.setattr(ParsingQueue, "cancel", cancel)
    monkeypatch.setattr(ParsingQueue, "enqueue", enqueue)
    app = AppTest.from_file(str(APP), default_timeout=20).run()
    assert not app.exception
    assert app.button[-1].label == "Cancel"
    app.button[-1].click().run()
    assert row.status == "cancelled" and app.button[-1].label == "Retry"
    app.button[-1].click().run()
    assert row.status == "queued"
    row.status = "complete"
    app.run()
    assert not app.exception and not app.error
    assert not any(b.label in ("Retry", "Cancel", "Parse") for b in app.button)



def test_preview_search_and_back(monkeypatch):
    from hashlib import sha256
    from backend.core.file_formats import MIME_TYPES
    from backend.schemas.file import StoredFile
    from backend.services.text_parser import parse_csv
    from frontend.streamlit_app.components import preview

    raw = b"Product,Capacity\n001,500 TB"
    owner = uuid4()
    stored = StoredFile(file_name="capacity.csv", file_type="csv", document_category="rfp",
                        file_size=len(raw), file_hash=sha256(raw).hexdigest(), mime_type=MIME_TYPES["csv"],
                        file_path="test", owner_id=owner, document_id=uuid4())
    row = SimpleNamespace(id=stored.document_id, file_hash=stored.file_hash, file_name=stored.file_name,
                          file_size=len(raw), job=uuid4(), status="complete", error_code=None)
    monkeypatch.setattr(parsing_dashboard, "owners", lambda *_: {owner: "Sample"})
    monkeypatch.setattr(parsing_dashboard, "documents", lambda *_: [row])
    monkeypatch.setattr(preview, "load_preview", lambda *_: (stored.file_name, parse_csv(stored, raw)))
    app = AppTest.from_file(str(APP), default_timeout=20).run()
    assert app.button[-1].label == "Preview"
    app.button[-1].click().run()
    assert not app.exception
    app.text_input[-1].set_value("500 tb").run()
    assert not app.exception and app.code[0].value == "500 TB"
    assert any("Record 2" in t.value and "Column 2" in t.value for t in app.text)
    app.text_input[-1].set_value("missing").run()
    assert app.info
    app.button[0].click().run()
    assert app.button[-1].label == "Preview"



def test_open_collection_match(monkeypatch):
    from hashlib import sha256
    from backend.core.file_formats import MIME_TYPES
    from backend.schemas.file import StoredFile
    from backend.services import collection_search
    from backend.services.text_parser import parse_csv
    from frontend.streamlit_app.components import preview

    owner = uuid4()
    raw = b"label,amount,other\n" + b"001,500 TB,500 TB extra\n" * 6
    stored = StoredFile(file_name="test.csv", file_type="csv", document_category="oem",
                        file_size=len(raw), file_hash=sha256(raw).hexdigest(), mime_type=MIME_TYPES["csv"],
                        file_path="test", owner_id=owner, document_id=uuid4())
    row = SimpleNamespace(id=stored.document_id, file_hash=stored.file_hash, file_name=stored.file_name,
                          file_size=len(raw), job=uuid4(), status="complete", error_code=None)
    parsed = parse_csv(stored, raw)
    monkeypatch.setattr(parsing_dashboard, "owners", lambda *_: {owner: "Sample"})
    for module in (parsing_dashboard, collection_search):
        monkeypatch.setattr(module, "documents", lambda *_: [row])
    for module in (preview, collection_search):
        monkeypatch.setattr(module, "load_preview", lambda *_: (stored.file_name, parsed))
    app = AppTest.from_file(str(APP), default_timeout=20).run()
    app.radio[0].set_value("OEM products").run()
    app.text_input[-1].set_value("500 tb")
    next(b for b in app.button if b.label == "Search").click().run()
    assert not app.exception and len([b for b in app.button if b.label == "Open match"]) == 10
    next(b for b in app.button if b.label == "Next").click().run()
    matches = [b for b in app.button if b.label == "Open match"]
    assert len(matches) == 2
    matches[1].click().run()
    assert not app.exception and app.code[0].value == "500 TB extra"
    assert any("Record 7" in t.value and "Column 3" in t.value for t in app.text)
    app.button[0].click().run()
    assert app.radio[0].value == "OEM products"
    assert len([b for b in app.button if b.label == "Open match"]) == 2


def test_review_ocr_action(monkeypatch):
    from frontend.streamlit_app.components import ocr_review

    owner = uuid4()
    row = SimpleNamespace(id=uuid4(), file_hash="a"*64, file_name="scan.png", file_size=150,
                          job=uuid4(), status="partial", error_code="review_required")
    monkeypatch.setattr(parsing_dashboard, "owners", lambda *_: {owner: "Sample"})
    monkeypatch.setattr(parsing_dashboard, "documents", lambda *_: [row])

    def review(*args):
        assert args[-4:] == ("rfp", owner, row.id, row.job)
        region = SimpleNamespace(left=0.1, top=0.2, right=0.5, bottom=0.4)
        location = SimpleNamespace(kind="frame", frame=1, geometry=SimpleNamespace(region=region))
        word = SimpleNamespace(location=location, text="Capacity",
                               extraction=SimpleNamespace(method="ocr", raw_confidence=92))
        return SimpleNamespace(status="partial", issues=(), blocks=(word,))

    monkeypatch.setattr(ocr_review, "review_ocr", review)
    app = AppTest.from_file(str(APP), default_timeout=20).run()
    next(b for b in app.button if b.label == "Review OCR").click().run()
    assert not app.exception
    assert app.dataframe[-1].value["Word"].tolist() == ["Capacity"]
    assert app.dataframe[-1].value["Review"].tolist() == ["Verify"]



def test_map_navigation(monkeypatch):
    from frontend.streamlit_app.components import pdf_map
    from tests.unit.test_pdf_map import pages

    owner = uuid4()
    row = SimpleNamespace(id=uuid4(), file_name="sample.pdf", file_size=10,
                          job=uuid4(), status="partial", error_code="ocr_pending")
    monkeypatch.setattr(parsing_dashboard, "owners", lambda *_: {owner: "Test"})
    monkeypatch.setattr(parsing_dashboard, "documents", lambda *_: [row])
    monkeypatch.setattr(pdf_map, "load_map", lambda *_: (row, pages(), {}, {}))
    app = AppTest.from_file(str(APP), default_timeout=20).run()
    next(b for b in app.button if b.label == "Document map").click().run()
    assert not app.exception and not app.error
    assert app.metric[1].value == "1"
    next(b for b in app.selectbox if b.label == "Show").set_value("OCR recommended").run()
    assert next(b for b in app.selectbox if b.label == "Inspect page").value == 2
    next(b for b in app.button if b.label == "Approve page").click().run()
    assert app.warning and not app.exception

