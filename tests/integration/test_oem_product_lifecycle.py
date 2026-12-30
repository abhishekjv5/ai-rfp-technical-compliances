
from hashlib import sha256
from uuid import uuid4

import pytest

from sqlalchemy import func, select

from backend.core.exceptions import (
    ResourceNotFoundError,
)

from backend.models.project import Project
from backend.models.rfp_document import RFPDocument
from backend.models.oem_product import OEMProduct
from backend.models.oem_document import OEMDocument
from backend.models.requirement import Requirement
from backend.models.document_chunk import DocumentChunk
from backend.models.analysis_run import AnalysisRun
from backend.models.compliance_result import ComplianceResult
from backend.models.compliance_evidence import ComplianceEvidence

from backend.repositories.document_chunk_repository import (
    DocumentChunkRepository,
)

from backend.schemas.oem_product import (
    OEMProductCreate,
)

from backend.services.oem_product_service import (
    OEMProductService,
)


pytestmark = pytest.mark.integration


# ==================================================
# Test constants
# ==================================================

EMBEDDING_MODEL = "test-embedding-model"

EMBEDDING_DIMENSIONS = 1536

SAMPLE_EMBEDDING = [
    1.0
] + [
    0.0
] * (
    EMBEDDING_DIMENSIONS - 1
)

EVIDENCE_TEXT = (
    "The storage system supports "
    "block and file protocols."
)


# ==================================================
# Service fixture
# ==================================================

@pytest.fixture
def service(test_session_factory):

    return OEMProductService(
        session_factory=test_session_factory,
    )


# ==================================================
# Product fixture
# ==================================================

@pytest.fixture
def product(service):

    return service.create_product(
        OEMProductCreate(
            manufacturer="Dell Technologies",
            model_name="PowerStore 1200T",
            category="Storage",
            product_family="PowerStore",
            description="Enterprise storage system",
        )
    )



# ==================================================
# Complete OEM knowledge base fixture
# ==================================================

@pytest.fixture
def knowledge_base(
    product,
    test_session_factory,
):

    from datetime import datetime, timezone

    now = datetime.now(timezone.utc)

    rfp_content = b"Sample RFP requirement"

    oem_content = EVIDENCE_TEXT.encode("utf-8")

    with test_session_factory.begin() as session:

        # ----------------------------------------------
        # 1. Customer project
        # ----------------------------------------------

        project = Project(
            name="Enterprise Storage RFP",
            customer_name="Verification Customer",
            rfp_reference=f"RFP-{uuid4().hex[:12]}",
            description="Lifecycle preservation test",
            status="completed",
        )

        session.add(project)
        session.flush()

        # ----------------------------------------------
        # 2. Customer RFP document
        # ----------------------------------------------

        rfp_document_id = uuid4()

        rfp_document = RFPDocument(
            id=rfp_document_id,
            project_id=project.id,
            file_name="customer_rfp.pdf",
            file_path=(
                f"rfp/{project.id}/"
                f"{rfp_document_id}.pdf"
            ),
            file_type="pdf",
            file_size=len(rfp_content),
            file_hash=sha256(
                rfp_content
            ).hexdigest(),
            status="processed",
            processed_at=now,
        )

        session.add(rfp_document)
        session.flush()

        # ----------------------------------------------
        # 3. OEM technical document
        # ----------------------------------------------

        oem_document_id = uuid4()

        oem_document = OEMDocument(
            id=oem_document_id,
            product_id=product.id,
            file_name="storage_datasheet.pdf",
            file_path=(
                f"oem/{product.id}/"
                f"{oem_document_id}.pdf"
            ),
            file_type="pdf",
            file_size=len(oem_content),
            file_hash=sha256(
                oem_content
            ).hexdigest(),
            document_type="datasheet",
            document_version="1.0",
            status="processed",
            processed_at=now,
            is_active=True,
        )

        session.add(oem_document)
        session.flush()

        # ----------------------------------------------
        # 4. Extracted customer requirement
        # ----------------------------------------------

        requirement = Requirement(
            rfp_document_id=rfp_document.id,
            requirement_number="REQ-001",
            requirement_text=(
                "The proposed storage solution must "
                "support block and file protocols."
            ),
            original_text=(
                "The proposed storage solution must "
                "support block and file protocols."
            ),
            category="Storage",
            subcategory="Protocol Support",
            priority="mandatory",
            page_number=1,
            section_reference="Technical Specifications",
            source_reference={
                "page": 1,
                "section": "Technical Specifications",
            },
            extracted_specifications={
                "protocols": [
                    "block",
                    "file",
                ],
            },
            review_status="approved",
        )

        session.add(requirement)
        session.flush()

        # ----------------------------------------------
        # 5. OEM document chunk and embedding
        # ----------------------------------------------

        chunk = DocumentChunk(
            oem_document_id=oem_document.id,
            chunk_index=0,
            chunk_text=EVIDENCE_TEXT,
            token_count=12,
            page_number=1,
            section_reference="Protocol Support",
            source_reference={
                "page": 1,
                "section": "Protocol Support",
            },
            embedding=SAMPLE_EMBEDDING.copy(),
            embedding_model=EMBEDDING_MODEL,
            embedded_at=now,
        )

        session.add(chunk)
        session.flush()

        # ----------------------------------------------
        # 6. Historical analysis run
        # ----------------------------------------------

        analysis_run = AnalysisRun(
            project_id=project.id,
            product_id=product.id,
            run_name="Historical Storage Analysis",
            status="completed",
            total_requirements=1,
            processed_requirements=1,
            ai_provider="test-provider",
            ai_model="test-model",
            embedding_model=EMBEDDING_MODEL,
            analysis_config={
                "verification": True,
            },
            started_at=now,
            completed_at=now,
        )

        session.add(analysis_run)
        session.flush()

        # ----------------------------------------------
        # 7. Historical compliance result
        # ----------------------------------------------

        compliance_result = ComplianceResult(
            analysis_run_id=analysis_run.id,
            requirement_id=requirement.id,
            requirement_snapshot={
                "requirement_number": "REQ-001",
                "requirement_text": (
                    requirement.requirement_text
                ),
                "priority": "mandatory",
            },
            ai_status="compliant",
            offered_specification=(
                "Block and file protocol support"
            ),
            justification=(
                "The supplied technical evidence "
                "supports both required protocols."
            ),
            confidence_score=0.95,
            comparison_details={
                "block": True,
                "file": True,
            },
            review_status="approved",
            reviewed_at=now,
        )

        session.add(compliance_result)
        session.flush()

        # ----------------------------------------------
        # 8. Supporting compliance evidence
        # ----------------------------------------------

        evidence = ComplianceEvidence(
            compliance_result_id=(
                compliance_result.id
            ),
            document_chunk_id=chunk.id,
            evidence_text=EVIDENCE_TEXT,
            evidence_type="supporting",
            evidence_rank=1,
            similarity_score=1.0,
            page_number=1,
            section_reference="Protocol Support",
            source_snapshot={
                "document_id": str(
                    oem_document.id
                ),
                "file_name": (
                    oem_document.file_name
                ),
                "page": 1,
                "section": "Protocol Support",
            },
            explanation=(
                "Evidence supports the "
                "mandatory protocol requirement."
            ),
        )

        session.add(evidence)
        session.flush()

        return {
            "project_id": project.id,
            "rfp_document_id": rfp_document.id,
            "product_id": product.id,
            "oem_document_id": oem_document.id,
            "requirement_id": requirement.id,
            "chunk_id": chunk.id,
            "analysis_run_id": analysis_run.id,
            "compliance_result_id": (
                compliance_result.id
            ),
            "evidence_id": evidence.id,
        }



# ==================================================
# Product lifecycle state tests
# ==================================================

def test_new_product_is_active(product):

    assert product.is_active is True


def test_deactivate_active_product(
    service,
    product,
):

    result = service.deactivate_product(
        product.id
    )

    assert result.id == product.id
    assert result.is_active is False

    persisted = service.get_product(
        product.id
    )

    assert persisted.is_active is False


def test_activate_inactive_product(
    service,
    product,
):

    service.deactivate_product(
        product.id
    )

    result = service.activate_product(
        product.id
    )

    assert result.id == product.id
    assert result.is_active is True

    persisted = service.get_product(
        product.id
    )

    assert persisted.is_active is True


def test_lifecycle_preserves_product_metadata(
    service,
    product,
):

    deactivated = service.deactivate_product(
        product.id
    )

    reactivated = service.activate_product(
        product.id
    )

    original_metadata = product.model_dump(
        exclude={
            "is_active",
            "updated_at",
        },
    )

    assert deactivated.model_dump(
        exclude={
            "is_active",
            "updated_at",
        },
    ) == original_metadata

    assert reactivated.model_dump(
        exclude={
            "is_active",
            "updated_at",
        },
    ) == original_metadata


# ==================================================
# Lifecycle idempotency tests
# ==================================================


def test_repeated_deactivation_is_idempotent(
    service,
    product,
    test_session_factory,
):

    from sqlalchemy import event

    first = service.deactivate_product(
        product.id
    )

    statements = []

    def capture_sql(
        conn,
        cursor,
        statement,
        parameters,
        context,
        executemany,
    ):

        statements.append(
            statement.strip().upper()
        )

    connection = test_session_factory.kw["bind"]

    event.listen(
        connection,
        "before_cursor_execute",
        capture_sql,
    )

    try:

        second = service.deactivate_product(
            product.id
        )

    finally:

        event.remove(
            connection,
            "before_cursor_execute",
            capture_sql,
        )

    assert first.is_active is False
    assert second.is_active is False

    assert first.model_dump() == (
        second.model_dump()
    )

    assert not any(
        statement.startswith("UPDATE ")
        for statement in statements
    )


def test_repeated_activation_is_idempotent(
    service,
    product,
    test_session_factory,
):

    from sqlalchemy import event

    service.deactivate_product(
        product.id
    )

    first = service.activate_product(
        product.id
    )

    statements = []

    def capture_sql(
        conn,
        cursor,
        statement,
        parameters,
        context,
        executemany,
    ):

        statements.append(
            statement.strip().upper()
        )

    connection = test_session_factory.kw["bind"]

    event.listen(
        connection,
        "before_cursor_execute",
        capture_sql,
    )

    try:

        second = service.activate_product(
            product.id
        )

    finally:

        event.remove(
            connection,
            "before_cursor_execute",
            capture_sql,
        )

    assert first.is_active is True
    assert second.is_active is True

    assert first.model_dump() == (
        second.model_dump()
    )

    assert not any(
        statement.startswith("UPDATE ")
        for statement in statements
    )

# ==================================================
# Nonexistent product tests
# ==================================================

def test_activate_nonexistent_product(
    service,
):

    with pytest.raises(ResourceNotFoundError):

        service.activate_product(
            uuid4()
        )


def test_deactivate_nonexistent_product(
    service,
):

    with pytest.raises(ResourceNotFoundError):

        service.deactivate_product(
            uuid4()
        )



# ==================================================
# Catalogue visibility tests
# ==================================================

def test_inactive_product_catalogue_visibility(
    service,
    product,
):

    service.deactivate_product(
        product.id
    )

    active_catalogue = service.list_products()

    complete_catalogue = service.list_products(
        active_only=False,
    )

    assert active_catalogue.total == 0
    assert active_catalogue.items == []

    assert complete_catalogue.total == 1

    assert complete_catalogue.items[0].id == (
        product.id
    )

    assert (
        complete_catalogue.items[0].is_active
        is False
    )


def test_inactive_product_search_visibility(
    service,
    product,
):

    service.deactivate_product(
        product.id
    )

    active_search = service.search_products(
        keyword="powerstore",
    )

    complete_search = service.search_products(
        keyword="powerstore",
        active_only=False,
    )

    assert active_search.total == 0

    assert complete_search.total == 1

    assert complete_search.items[0].id == (
        product.id
    )


def test_inactive_product_filter_visibility(
    service,
    product,
):

    service.deactivate_product(
        product.id
    )

    assert service.get_products_by_manufacturer(
        manufacturer="Dell Technologies",
    ).total == 0

    assert service.get_products_by_category(
        category="Storage",
    ).total == 0

    assert service.get_products_by_manufacturer(
        manufacturer="Dell Technologies",
        active_only=False,
    ).total == 1

    assert service.get_products_by_category(
        category="Storage",
        active_only=False,
    ).total == 1


def test_lifecycle_dropdown_visibility(
    service,
    product,
):

    assert service.get_manufacturers() == [
        "Dell Technologies",
    ]

    assert service.get_categories() == [
        "Storage",
    ]

    service.deactivate_product(
        product.id
    )

    assert service.get_manufacturers() == []
    assert service.get_categories() == []

    assert service.get_manufacturers(
        active_only=False,
    ) == [
        "Dell Technologies",
    ]

    assert service.get_categories(
        active_only=False,
    ) == [
        "Storage",
    ]

    service.activate_product(
        product.id
    )

    assert service.get_manufacturers() == [
        "Dell Technologies",
    ]

    assert service.get_categories() == [
        "Storage",
    ]



# ==================================================
# OEM document preservation tests
# ==================================================

def test_deactivation_preserves_oem_document(
    service,
    knowledge_base,
    test_session_factory,
):

    service.deactivate_product(
        knowledge_base["product_id"]
    )

    with test_session_factory() as session:

        document = session.get(
            OEMDocument,
            knowledge_base["oem_document_id"],
        )

        assert document is not None

        assert document.product_id == (
            knowledge_base["product_id"]
        )

        assert document.file_name == (
            "storage_datasheet.pdf"
        )

        assert document.status == "processed"

        assert document.is_active is True

        assert document.document_version == "1.0"

        assert document.file_hash == sha256(
            EVIDENCE_TEXT.encode("utf-8")
        ).hexdigest()


def test_deactivation_preserves_document_chunk(
    service,
    knowledge_base,
    test_session_factory,
):

    service.deactivate_product(
        knowledge_base["product_id"]
    )

    with test_session_factory() as session:

        chunk = session.get(
            DocumentChunk,
            knowledge_base["chunk_id"],
        )

        assert chunk is not None

        assert chunk.oem_document_id == (
            knowledge_base["oem_document_id"]
        )

        assert chunk.chunk_text == EVIDENCE_TEXT

        assert chunk.chunk_index == 0

        assert chunk.token_count == 12

        assert chunk.page_number == 1

        assert chunk.section_reference == (
            "Protocol Support"
        )


def test_deactivation_preserves_vector_embedding(
    service,
    knowledge_base,
    test_session_factory,
):

    with test_session_factory() as session:

        original_chunk = session.get(
            DocumentChunk,
            knowledge_base["chunk_id"],
        )

        original_embedding = list(
            original_chunk.embedding
        )

        original_embedded_at = (
            original_chunk.embedded_at
        )

    service.deactivate_product(
        knowledge_base["product_id"]
    )

    with test_session_factory() as session:

        chunk = session.get(
            DocumentChunk,
            knowledge_base["chunk_id"],
        )

        assert chunk is not None

        assert chunk.embedding is not None

        assert len(chunk.embedding) == (
            EMBEDDING_DIMENSIONS
        )

        assert list(chunk.embedding) == (
            original_embedding
        )

        assert chunk.embedding_model == (
            EMBEDDING_MODEL
        )

        assert chunk.embedded_at == (
            original_embedded_at
        )



# ==================================================
# Historical analysis preservation tests
# ==================================================

def test_deactivation_preserves_analysis_run(
    service,
    knowledge_base,
    test_session_factory,
):

    service.deactivate_product(
        knowledge_base["product_id"]
    )

    with test_session_factory() as session:

        run = session.get(
            AnalysisRun,
            knowledge_base["analysis_run_id"],
        )

        assert run is not None

        assert run.product_id == (
            knowledge_base["product_id"]
        )

        assert run.project_id == (
            knowledge_base["project_id"]
        )

        assert run.status == "completed"

        assert run.total_requirements == 1

        assert run.processed_requirements == 1

        assert run.ai_provider == "test-provider"

        assert run.ai_model == "test-model"

        assert run.embedding_model == (
            EMBEDDING_MODEL
        )

        assert run.completed_at is not None


def test_deactivation_preserves_compliance_result(
    service,
    knowledge_base,
    test_session_factory,
):

    service.deactivate_product(
        knowledge_base["product_id"]
    )

    with test_session_factory() as session:

        result = session.get(
            ComplianceResult,
            knowledge_base["compliance_result_id"],
        )

        assert result is not None

        assert result.analysis_run_id == (
            knowledge_base["analysis_run_id"]
        )

        assert result.requirement_id == (
            knowledge_base["requirement_id"]
        )

        assert result.ai_status == "compliant"

        assert result.final_status == "compliant"

        assert result.review_status == "approved"

        assert result.reviewed_at is not None

        assert result.confidence_score == (
            pytest.approx(0.95)
        )

        assert result.requirement_snapshot[
            "requirement_number"
        ] == "REQ-001"

        assert result.comparison_details == {
            "block": True,
            "file": True,
        }


def test_deactivation_preserves_compliance_evidence(
    service,
    knowledge_base,
    test_session_factory,
):

    service.deactivate_product(
        knowledge_base["product_id"]
    )

    with test_session_factory() as session:

        evidence = session.get(
            ComplianceEvidence,
            knowledge_base["evidence_id"],
        )

        assert evidence is not None

        assert evidence.compliance_result_id == (
            knowledge_base["compliance_result_id"]
        )

        assert evidence.document_chunk_id == (
            knowledge_base["chunk_id"]
        )

        assert evidence.evidence_text == (
            EVIDENCE_TEXT
        )

        assert evidence.evidence_type == (
            "supporting"
        )

        assert evidence.evidence_rank == 1

        assert evidence.page_number == 1

        assert evidence.source_snapshot[
            "document_id"
        ] == str(
            knowledge_base["oem_document_id"]
        )

        assert evidence.source_snapshot[
            "file_name"
        ] == "storage_datasheet.pdf"



# ==================================================
# Complete relationship preservation test
# ==================================================

def test_complete_lifecycle_preserves_all_records(
    service,
    knowledge_base,
    test_session_factory,
):

    model_mapping = {
        "project_id": Project,
        "rfp_document_id": RFPDocument,
        "product_id": OEMProduct,
        "oem_document_id": OEMDocument,
        "requirement_id": Requirement,
        "chunk_id": DocumentChunk,
        "analysis_run_id": AnalysisRun,
        "compliance_result_id": ComplianceResult,
        "evidence_id": ComplianceEvidence,
    }

    def verify_records():

        with test_session_factory() as session:

            for key, model in model_mapping.items():

                record = session.get(
                    model,
                    knowledge_base[key],
                )

                assert record is not None, (
                    f"Missing record: {key}"
                )

                count = session.scalar(
                    select(
                        func.count()
                    ).select_from(model)
                )

                assert count == 1, (
                    f"Unexpected record count: {key}"
                )

    verify_records()

    deactivated = service.deactivate_product(
        knowledge_base["product_id"]
    )

    assert deactivated.is_active is False

    verify_records()

    reactivated = service.activate_product(
        knowledge_base["product_id"]
    )

    assert reactivated.is_active is True

    assert reactivated.id == (
        knowledge_base["product_id"]
    )

    verify_records()


# ==================================================
# AI retrieval eligibility test
# ==================================================

def test_lifecycle_controls_document_retrieval(
    service,
    knowledge_base,
    test_session_factory,
):

    product_id = knowledge_base["product_id"]

    def verify_retrieval(expected_count):

        with test_session_factory() as session:

            repository = DocumentChunkRepository(
                session
            )

            semantic_results = (
                repository.semantic_search(
                    product_id=product_id,
                    query_embedding=(
                        SAMPLE_EMBEDDING.copy()
                    ),
                    embedding_model=(
                        EMBEDDING_MODEL
                    ),
                    limit=10,
                )
            )

            keyword_results = (
                repository.keyword_search(
                    product_id=product_id,
                    keyword="protocols",
                    limit=10,
                )
            )

            assert len(semantic_results) == (
                expected_count
            )

            assert len(keyword_results) == (
                expected_count
            )

            if expected_count == 1:

                chunk, similarity = (
                    semantic_results[0]
                )

                assert chunk.id == (
                    knowledge_base["chunk_id"]
                )

                assert similarity == (
                    pytest.approx(1.0)
                )

                assert keyword_results[0].id == (
                    knowledge_base["chunk_id"]
                )

    # Active product: retrieval allowed

    verify_retrieval(
        expected_count=1,
    )

    # Inactive product: retrieval excluded

    service.deactivate_product(
        product_id
    )

    verify_retrieval(
        expected_count=0,
    )

    # Reactivated product: retrieval restored

    service.activate_product(
        product_id
    )

    verify_retrieval(
        expected_count=1,
    )
