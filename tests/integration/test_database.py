
import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session


@pytest.mark.integration
def test_database_connection(db_session: Session):

    database_name = db_session.execute(
        text("SELECT current_database()")
    ).scalar_one()

    assert database_name == "rfpdb_test"


@pytest.mark.integration
def test_pgvector_extension(db_session: Session):

    extension_name = db_session.execute(
        text(
            "SELECT extname FROM pg_extension "
            "WHERE extname = 'vector'"
        )
    ).scalar_one_or_none()

    assert extension_name == "vector"


@pytest.mark.integration
def test_database_tables(db_session: Session):

    expected_tables = {
        "projects",
        "rfp_documents",
        "oem_products",
        "oem_documents",
        "requirements",
        "document_chunks",
        "analysis_runs",
        "compliance_results",
        "compliance_evidence",
        "alembic_version",
    }

    actual_tables = set(
        db_session.execute(
            text(
                "SELECT tablename FROM pg_tables "
                "WHERE schemaname = 'public'"
            )
        ).scalars().all()
    )

    assert expected_tables.issubset(actual_tables)


@pytest.mark.integration
def test_embedding_column_type(db_session: Session):

    column_type = db_session.execute(
        text(
            "SELECT format_type(atttypid, atttypmod) "
            "FROM pg_attribute "
            "WHERE attrelid = 'public.document_chunks'::regclass "
            "AND attname = 'embedding'"
        )
    ).scalar_one()

    assert column_type == "vector(1536)"
