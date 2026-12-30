
from collections.abc import Generator

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session,sessionmaker

from backend.core.config import settings


TEST_DATABASE_NAME = "rfpdb_test"


@pytest.fixture(scope="session")
def test_engine() -> Generator[Engine, None, None]:

    test_database_url = settings.database_url.set(
        database=TEST_DATABASE_NAME
    )

    engine = create_engine(
        test_database_url,
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=10,
        echo=False,
    )

    try:
        with engine.connect() as connection:

            database_name = connection.execute(
                text("SELECT current_database()")
            ).scalar_one()

            if database_name != TEST_DATABASE_NAME:
                raise RuntimeError(
                    f"Unsafe test database: {database_name}"
                )

        yield engine

    finally:
        engine.dispose()


@pytest.fixture(scope="function")
def db_session(
    test_engine: Engine,
) -> Generator[Session, None, None]:

    with test_engine.connect() as connection:

        transaction = connection.begin()

        session = Session(
            bind=connection,
            autoflush=False,
            expire_on_commit=False,
            join_transaction_mode="create_savepoint",
        )

        try:
            yield session

        finally:
            try:
                session.close()
            finally:
                if transaction.is_active:
                    transaction.rollback()

        
@pytest.fixture(scope="function")
def test_session_factory(test_engine):

    with test_engine.connect() as connection:

        transaction = connection.begin()

        factory = sessionmaker(
            bind=connection,
            autoflush=False,
            expire_on_commit=False,
            join_transaction_mode="create_savepoint",
        )

        try:

            yield factory

        finally:

            if transaction.is_active:

                transaction.rollback()



@pytest.fixture
def pptx_content():
    from io import BytesIO
    from pptx import Presentation

    deck = Presentation()
    for title in ("Storage requirements", "Technical specifications"):
        slide = deck.slides.add_slide(deck.slide_layouts[0])
        slide.shapes.title.text = title
    buffer = BytesIO()
    deck.save(buffer)
    return buffer.getvalue()


@pytest.fixture(params=[
    ("png", "PNG"), ("jpg", "JPEG"), ("jpeg", "JPEG"),
    ("tif", "TIFF"), ("tiff", "TIFF"),
])
def image_upload(request):
    from io import BytesIO
    from PIL import Image

    extension, codec = request.param
    output = BytesIO()
    first = Image.new("RGB", (32, 24), "white")
    if codec == "TIFF":
        second = Image.new("RGB", (24, 32), "blue")
        first.save(output, codec, save_all=True, append_images=[second])
    else:
        first.save(output, codec)
    return extension, output.getvalue(), "image/" + codec.lower()
