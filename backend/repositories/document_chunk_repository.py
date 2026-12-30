
import math

from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select, func
from sqlalchemy.orm import Session

from backend.models.document_chunk import DocumentChunk
from backend.models.oem_document import OEMDocument
from backend.models.oem_product import OEMProduct
from backend.repositories.base_repository import BaseRepository


class DocumentChunkRepository(BaseRepository[DocumentChunk]):
    """
    Repository for managing OEM document chunks,
    vector embeddings and semantic retrieval.
    """

    EMBEDDING_DIMENSIONS = 1536

    def __init__(self, session: Session) -> None:
        super().__init__(DocumentChunk, session)

    @staticmethod
    def _validate_pagination(
        offset: int,
        limit: int
    ) -> None:

        if offset < 0:
            raise ValueError("Offset cannot be negative.")

        if not 1 <= limit <= 1000:
            raise ValueError(
                "Limit must be between 1 and 1000."
            )

    @classmethod
    def _validate_embedding(
        cls,
        embedding: list[float]
    ) -> None:

        if len(embedding) != cls.EMBEDDING_DIMENSIONS:
            raise ValueError(
                f"Embedding must contain exactly "
                f"{cls.EMBEDDING_DIMENSIONS} dimensions."
            )

        if not all(math.isfinite(value) for value in embedding):
            raise ValueError(
                "Embedding contains non-finite values."
            )

        if not any(value != 0 for value in embedding):
            raise ValueError(
                "Embedding cannot be a zero vector."
            )

    @staticmethod
    def _validate_embedding_model(
        embedding_model: str
    ) -> str:

        embedding_model = embedding_model.strip()

        if not embedding_model:
            raise ValueError(
                "Embedding model cannot be empty."
            )

        if len(embedding_model) > 150:
            raise ValueError(
                "Embedding model exceeds 150 characters."
            )

        return embedding_model

    def add_many(
        self,
        chunks: list[DocumentChunk]
    ) -> list[DocumentChunk]:

        if not chunks:
            return []

        self.session.add_all(chunks)
        self.session.flush()

        return chunks

    def get_by_document(
        self,
        document_id: UUID,
        offset: int = 0,
        limit: int = 100
    ) -> list[DocumentChunk]:

        self._validate_pagination(offset, limit)

        statement = (
            select(DocumentChunk)
            .where(
                DocumentChunk.oem_document_id == document_id
            )
            .order_by(
                DocumentChunk.chunk_index,
                DocumentChunk.id
            )
            .offset(offset)
            .limit(limit)
        )

        return list(
            self.session.scalars(statement).all()
        )

    def get_by_chunk_index(
        self,
        document_id: UUID,
        chunk_index: int
    ) -> DocumentChunk | None:

        if chunk_index < 0:
            raise ValueError(
                "Chunk index cannot be negative."
            )

        statement = (
            select(DocumentChunk)
            .where(
                DocumentChunk.oem_document_id == document_id,
                DocumentChunk.chunk_index == chunk_index
            )
        )

        return self.session.scalars(
            statement
        ).one_or_none()

    def count_by_document(
        self,
        document_id: UUID
    ) -> int:

        statement = (
            select(func.count())
            .select_from(DocumentChunk)
            .where(
                DocumentChunk.oem_document_id == document_id
            )
        )

        return self.session.execute(
            statement
        ).scalar_one()

    def get_unembedded_chunks(
        self,
        document_id: UUID,
        limit: int = 100
    ) -> list[DocumentChunk]:

        self._validate_pagination(0, limit)

        statement = (
            select(DocumentChunk)
            .where(
                DocumentChunk.oem_document_id == document_id,
                DocumentChunk.embedding.is_(None)
            )
            .order_by(
                DocumentChunk.chunk_index,
                DocumentChunk.id
            )
            .limit(limit)
        )

        return list(
            self.session.scalars(statement).all()
        )

    def count_unembedded_chunks(
        self,
        document_id: UUID
    ) -> int:

        statement = (
            select(func.count())
            .select_from(DocumentChunk)
            .where(
                DocumentChunk.oem_document_id == document_id,
                DocumentChunk.embedding.is_(None)
            )
        )

        return self.session.execute(
            statement
        ).scalar_one()

    def update_embedding(
        self,
        chunk_id: UUID,
        embedding: list[float],
        embedding_model: str
    ) -> DocumentChunk | None:

        self._validate_embedding(embedding)

        embedding_model = self._validate_embedding_model(
            embedding_model
        )

        chunk = self.get_by_id(chunk_id)

        if chunk is None:
            return None

        chunk.embedding = embedding
        chunk.embedding_model = embedding_model
        chunk.embedded_at = datetime.now(timezone.utc)

        self.session.flush()

        return chunk

    def semantic_search(
        self,
        product_id: UUID,
        query_embedding: list[float],
        embedding_model: str,
        limit: int = 10,
        min_similarity: float | None = None
    ) -> list[tuple[DocumentChunk, float]]:

        self._validate_pagination(0, limit)
        self._validate_embedding(query_embedding)

        embedding_model = self._validate_embedding_model(
            embedding_model
        )

        if min_similarity is not None:
            if not -1 <= min_similarity <= 1:
                raise ValueError(
                    "Similarity must be between -1 and 1."
                )

        distance = DocumentChunk.embedding.cosine_distance(
            query_embedding
        )

        similarity = (
            1.0 - distance
        ).label("similarity")

        statement = (
            select(DocumentChunk, similarity)
            .join(
                OEMDocument,
                DocumentChunk.oem_document_id == OEMDocument.id
            )
            .join(
                OEMProduct,
                OEMDocument.product_id == OEMProduct.id
            )
            .where(
                OEMDocument.product_id == product_id,
                OEMProduct.is_active.is_(True),
                OEMDocument.is_active.is_(True),
                OEMDocument.status == "processed",
                DocumentChunk.embedding.is_not(None),
                DocumentChunk.embedding_model == embedding_model
            )
        )

        if min_similarity is not None:
            statement = statement.where(
                distance <= 1.0 - min_similarity
            )

        statement = (
            statement
            .order_by(distance.asc(), DocumentChunk.id)
            .limit(limit)
        )

        results = self.session.execute(statement).all()

        return [
            (
                chunk,
                max(-1.0, min(1.0, float(score)))
            )
            for chunk, score in results
        ]

    def keyword_search(
        self,
        product_id: UUID,
        keyword: str,
        offset: int = 0,
        limit: int = 100
    ) -> list[DocumentChunk]:

        self._validate_pagination(offset, limit)

        keyword = keyword.strip()

        if not keyword:
            raise ValueError(
                "Search keyword cannot be empty."
            )

        statement = (
            select(DocumentChunk)
            .join(
                OEMDocument,
                DocumentChunk.oem_document_id == OEMDocument.id
            )
            .join(
                OEMProduct,
                OEMDocument.product_id == OEMProduct.id
            )
            .where(
                OEMDocument.product_id == product_id,
                OEMProduct.is_active.is_(True),
                OEMDocument.is_active.is_(True),
                OEMDocument.status == "processed",
                DocumentChunk.chunk_text.icontains(
                    keyword,
                    autoescape=True
                )
            )
            .order_by(
                OEMDocument.id,
                DocumentChunk.chunk_index,
                DocumentChunk.id
            )
            .offset(offset)
            .limit(limit)
        )

        return list(
            self.session.scalars(statement).all()
        )
