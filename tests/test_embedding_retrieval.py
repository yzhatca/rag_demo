"""Regression tests for format-aware extraction and pgvector-style retrieval."""

from __future__ import annotations

import importlib
import unittest
from typing import cast

from apps.backend.app.connectors.google_drive import GoogleDriveConnector
from apps.backend.app.interfaces.connectors import RepositoryConnector
from apps.backend.app.models.domain import QueryInput, UserAccessContext
from apps.backend.app.services.answering import GroundedAnswerBuilder
from apps.backend.app.services.document_processing import FormatAwareDocumentParser
from apps.backend.app.services.embeddings import BgeM3EmbeddingProvider
from apps.backend.app.services.query_service import QueryService
from apps.backend.app.services.retrieval import (
    ChunkEmbeddingRecord,
    IndexedChunkRecord,
    InMemoryPgvectorStore,
    PgvectorBackedRetriever,
)
from apps.backend.app.services.router import HybridQueryRouter


class BrokenDocxConnector(RepositoryConnector):
    """Repository connector that exposes one invalid DOCX payload."""

    def list_documents(self) -> list[dict[str, object]]:
        """List the single broken document descriptor.

        Returns:
            list[dict[str, object]]: One invalid DOCX document descriptor.
        """

        return [
            {
                "document_id": "doc-bad",
                "external_id": "drive-doc-bad",
                "title": "Broken DOCX",
                "source_system": "google_drive",
                "source_path": "/Broken/Broken.docx",
                "version_id": "v1",
                "metadata": {
                    "doc_type": "docx",
                    "permissions_status": "current",
                    "permissions_ref": "perm-public-bad",
                    "allowed_principals": ["tenant:local-poc", "group:all-users"],
                    "default_section_path": "root/broken-docx",
                    "default_page_or_sheet_ref": "page-1",
                },
                "chunks": [
                    {
                        "chunk_id": "chunk-bad",
                        "title": "Broken DOCX",
                        "text": "",
                        "section_path": "root/broken-docx",
                        "page_or_sheet_ref": "page-1",
                        "token_count": 0,
                        "content_hash": "hash-bad",
                        "metadata": {"doc_type": "docx"},
                    }
                ],
            }
        ]

    def fetch_document(self, document_id: str) -> bytes:
        """Fetch the broken DOCX payload.

        Args:
            document_id: The connector document identifier to fetch.

        Returns:
            bytes: Invalid DOCX bytes that should fail extraction.
        """

        _ = document_id
        return b"not-a-valid-docx"

    def get_document_metadata(self, document_id: str) -> dict[str, object]:
        """Return metadata for the broken document.

        Args:
            document_id: The connector document identifier to inspect.

        Returns:
            dict[str, object]: Metadata for the broken document.
        """

        _ = document_id
        return cast(dict[str, object], self.list_documents()[0]["metadata"]) | {
            "document_id": "doc-bad",
            "external_id": "drive-doc-bad",
            "title": "Broken DOCX",
            "source_system": "google_drive",
            "source_path": "/Broken/Broken.docx",
            "version_id": "v1",
        }

    def get_sync_cursor(self) -> str | None:
        """Return a deterministic sync cursor.

        Returns:
            str | None: The connector cursor.
        """

        return "broken-docx-cursor"


class MalformedDocxXmlConnector(RepositoryConnector):
    """Repository connector that exposes a DOCX archive with malformed XML."""

    def list_documents(self) -> list[dict[str, object]]:
        """List the single malformed-XML document descriptor.

        Returns:
            list[dict[str, object]]: One DOCX descriptor with unreadable XML content.
        """

        return [
            {
                "document_id": "doc-malformed",
                "external_id": "drive-doc-malformed",
                "title": "Malformed DOCX",
                "source_system": "google_drive",
                "source_path": "/Broken/Malformed.docx",
                "version_id": "v1",
                "metadata": {
                    "doc_type": "docx",
                    "permissions_status": "current",
                    "permissions_ref": "perm-public-malformed",
                    "allowed_principals": ["tenant:local-poc", "group:all-users"],
                    "default_section_path": "root/malformed-docx",
                    "default_page_or_sheet_ref": "page-1",
                },
                "chunks": [
                    {
                        "chunk_id": "chunk-malformed",
                        "title": "Malformed DOCX",
                        "text": "",
                        "section_path": "root/malformed-docx",
                        "page_or_sheet_ref": "page-1",
                        "token_count": 0,
                        "content_hash": "hash-malformed",
                        "metadata": {"doc_type": "docx"},
                    }
                ],
            }
        ]

    def fetch_document(self, document_id: str) -> bytes:
        """Fetch the malformed DOCX payload.

        Args:
            document_id: The connector document identifier to fetch.

        Returns:
            bytes: DOCX bytes with malformed `word/document.xml` content.
        """

        _ = document_id
        seed_docx = GoogleDriveConnector.build_default().fetch_document(document_id="doc-002")
        return seed_docx.replace(b"w:document", b"w:documen", 1)

    def get_document_metadata(self, document_id: str) -> dict[str, object]:
        """Return metadata for the malformed-XML document.

        Args:
            document_id: The connector document identifier to inspect.

        Returns:
            dict[str, object]: Metadata for the malformed document.
        """

        _ = document_id
        return cast(dict[str, object], self.list_documents()[0]["metadata"]) | {
            "document_id": "doc-malformed",
            "external_id": "drive-doc-malformed",
            "title": "Malformed DOCX",
            "source_system": "google_drive",
            "source_path": "/Broken/Malformed.docx",
            "version_id": "v1",
        }

    def get_sync_cursor(self) -> str | None:
        """Return a deterministic sync cursor.

        Returns:
            str | None: The connector cursor.
        """

        return "malformed-docx-cursor"


class FakeDenseVectors:
    """Array-like dense vector payload that exposes ``tolist()``."""

    def __init__(self, values: list[list[float]]) -> None:
        """Store the array-like dense vector values.

        Args:
            values: Dense vector values returned by the fake provider backend.
        """

        self.values = values

    def tolist(self) -> list[list[float]]:
        """Return the stored dense vectors as a list payload.

        Returns:
            list[list[float]]: The dense vectors in list form.
        """

        return self.values


class FakeEmbeddingBackend:
    """Embedding backend stub that returns array-like dense vectors."""

    def __init__(self, values: list[list[float]]) -> None:
        """Store the dense vectors that should be returned from ``encode``.

        Args:
            values: Dense vectors to return from the fake backend.
        """

        self.values = values

    def encode(
        self,
        texts: list[str],
        batch_size: int,
        max_length: int,
    ) -> dict[str, FakeDenseVectors]:
        """Return the fake dense vectors in a FlagEmbedding-like payload.

        Args:
            texts: The texts being embedded.
            batch_size: The requested batch size.
            max_length: The requested max token length.

        Returns:
            dict[str, FakeDenseVectors]: A dense-vector payload with ``tolist()`` support.
        """

        _ = texts
        _ = batch_size
        _ = max_length
        return {"dense_vecs": FakeDenseVectors(self.values)}


class ShortEmbeddingProvider(BgeM3EmbeddingProvider):
    """Embedding provider stub that returns too few vectors."""

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        """Return one fewer embedding than the chunk count.

        Args:
            texts: Chunk texts that require embeddings.

        Returns:
            list[list[float]]: An intentionally short embedding list.
        """

        _ = texts
        return []

    def embed_query(self, text: str) -> list[float]:
        """Return a valid query vector for test completeness.

        Args:
            text: The query text to embed.

        Returns:
            list[float]: A zero vector with the configured dimension.
        """

        _ = text
        return [0.0] * self.vector_dimension


class EmbeddingRetrievalTests(unittest.TestCase):
    """Validate readable extraction and stored-vector retrieval behavior."""

    def setUp(self) -> None:
        """Create shared services for vector retrieval tests."""

        self.connector = GoogleDriveConnector.build_default()
        self.parser = FormatAwareDocumentParser()
        self.access_context = UserAccessContext(
            user_id="user:test",
            source_principals=["principal:test"],
            source_groups=["group:all-users"],
        )

    def test_supported_formats_parse_into_readable_text(self) -> None:
        """Ensure supported source formats produce readable extracted text."""

        expectations = {
            "doc-001": "PDF, DOCX, XLSX, Markdown, and TXT",
            "doc-002": "bounded agentic path",
            "doc-004": "Google Drive connector first",
            "doc-005": "trace summary",
            "doc-007": "7 years after closure",
        }
        for document_id, phrase in expectations.items():
            metadata = self.connector.get_document_metadata(document_id=document_id)
            parsed_document = self.parser.parse(
                content=self.connector.fetch_document(document_id=document_id),
                metadata=metadata,
            )
            self.assertIn(phrase, parsed_document["text"])
            self.assertNotIn("%PDF", parsed_document["text"])
            self.assertNotIn("<w:document", parsed_document["text"])
            self.assertNotIn("<worksheet", parsed_document["text"])

    def test_real_pdf_text_is_extracted_without_binary_garbage(self) -> None:
        """Ensure real PDF bytes are parsed through a text extractor when available."""

        try:
            fitz = importlib.import_module("fitz")
        except Exception as error:
            self.skipTest(f"PyMuPDF is not installed: {error}")
        pdf_document = fitz.open()
        try:
            page = pdf_document.new_page()
            page.insert_text(
                (72, 72),
                "University of Toronto course outline information sheet",
            )
            pdf_bytes = bytes(pdf_document.write())
        finally:
            pdf_document.close()

        parsed_document = self.parser.parse(
            content=pdf_bytes,
            metadata={
                "document_id": "doc-real-pdf",
                "doc_type": "pdf",
                "default_section_path": "root/page-1",
                "default_page_or_sheet_ref": "page-1",
            },
        )

        self.assertIn("University of Toronto course outline", parsed_document["text"])
        self.assertNotIn("/B/E/G/N", parsed_document["text"])

    def test_pgvector_retrieval_returns_deterministic_top_k_from_stored_vectors(self) -> None:
        """Ensure stored vectors drive stable deterministic top-k retrieval."""

        retriever = PgvectorBackedRetriever.build_default()
        first_hits = retriever.search(
            query="What document formats are supported?",
            filters={},
            top_k=3,
            access_context=self.access_context,
        )
        second_hits = retriever.search(
            query="What document formats are supported?",
            filters={},
            top_k=3,
            access_context=self.access_context,
        )

        self.assertEqual(
            [item.chunk_id for item in first_hits], [item.chunk_id for item in second_hits]
        )
        self.assertEqual(first_hits[0].chunk_id, "chunk-001")
        self.assertEqual(first_hits[0].section_path, "root/supported-formats")
        self.assertEqual(first_hits[0].page_or_sheet_ref, "page-1")
        self.assertIn("PDF, DOCX, XLSX, Markdown, and TXT", first_hits[0].text)
        self.assertNotIn("%PDF", first_hits[0].text)
        self.assertTrue(retriever.vector_store.chunk_embeddings)
        self.assertTrue(
            all(
                record.vector_dimension == 1024
                for record in retriever.vector_store.chunk_embeddings.values()
            )
        )

    def test_pgvector_retrieval_boosts_explicit_title_matches(self) -> None:
        """Ensure explicit filename queries prioritize matching document titles."""

        vector_store = InMemoryPgvectorStore()
        shared_metadata = {
            "allowed_principals": ["user:tester"],
            "permissions_status": "current",
        }
        vector_store.upsert_chunk(
            chunk=IndexedChunkRecord(
                chunk_id="chunk-course",
                document_id="doc-course",
                version_id="v1",
                title="course-outline-template.docx",
                text="Course outline policies and assignments.",
                source_system="google_drive",
                section_path="root/body",
                page_or_sheet_ref=None,
                token_count=5,
                content_hash="course",
                metadata=dict(shared_metadata),
                order_index=0,
            ),
            embedding_record=ChunkEmbeddingRecord(
                chunk_id="chunk-course",
                embedding=[1.0, 0.0],
                embedding_model="test",
                vector_dimension=2,
                backend_name="test",
            ),
        )
        vector_store.upsert_chunk(
            chunk=IndexedChunkRecord(
                chunk_id="chunk-info",
                document_id="doc-info",
                version_id="v1",
                title="infosheet.pdf",
                text="Writing support details for CSC 301 assignments.",
                source_system="google_drive",
                section_path="root/body",
                page_or_sheet_ref=None,
                token_count=7,
                content_hash="info",
                metadata=dict(shared_metadata),
                order_index=0,
            ),
            embedding_record=ChunkEmbeddingRecord(
                chunk_id="chunk-info",
                embedding=[0.92, 0.08],
                embedding_model="test",
                vector_dimension=2,
                backend_name="test",
            ),
        )

        results = vector_store.search(
            query_text="please summarize infosheet.pdf",
            query_embedding=[1.0, 0.0],
            filters={},
            top_k=2,
            access_context=UserAccessContext(user_id="user:tester"),
        )

        self.assertEqual(results[0].title, "infosheet.pdf")

    def test_query_embeddings_use_the_same_provider_contract_as_chunk_embeddings(self) -> None:
        """Ensure query and chunk embeddings share the same provider and dimension."""

        retriever = PgvectorBackedRetriever.build_default()
        retriever.search(
            query="What document formats are supported?",
            filters={},
            top_k=3,
            access_context=self.access_context,
        )

        query_vector = retriever.embedding_provider.embed_query(
            "What document formats are supported?"
        )
        stored_embedding = retriever.vector_store.chunk_embeddings["chunk-001"]
        self.assertEqual(len(query_vector), 1024)
        self.assertEqual(stored_embedding.vector_dimension, len(query_vector))
        self.assertEqual(stored_embedding.embedding_model, "BAAI/bge-m3")

    def test_flag_embedding_payloads_accept_array_like_dense_vectors(self) -> None:
        """Ensure the FlagEmbedding adapter accepts ``tolist()`` dense-vector payloads."""

        provider = BgeM3EmbeddingProvider()
        provider._backend = FakeEmbeddingBackend(  # type: ignore[attr-defined]
            [[1.0] * provider.vector_dimension]
        )
        provider._backend_name = "flag_embedding"  # type: ignore[attr-defined]

        vectors = provider.embed_documents(["supported formats"])

        self.assertEqual(len(vectors), 1)
        self.assertEqual(len(vectors[0]), provider.vector_dimension)
        self.assertAlmostEqual(sum(component * component for component in vectors[0]), 1.0)

    def test_indexing_fails_when_embedding_count_does_not_match_chunks(self) -> None:
        """Ensure vector indexing fails with an AI-friendly mismatch envelope."""

        query_service = QueryService(
            router=HybridQueryRouter(),
            retriever=PgvectorBackedRetriever(
                connector=self.connector,
                parser=FormatAwareDocumentParser(),
                embedding_provider=ShortEmbeddingProvider(),
                vector_store=InMemoryPgvectorStore(),
            ),
            answer_builder=GroundedAnswerBuilder(),
        )

        result = query_service.run_query(
            QueryInput(question="What document formats are supported?")
        )

        self.assertEqual(result.errors[0].error_code, "embedding.count_mismatch")
        self.assertEqual(result.errors[0].context["document_id"], "doc-001")
        self.assertGreater(result.errors[0].context["chunk_count"], 0)
        self.assertEqual(result.errors[0].context["embedding_count"], 0)

    def test_extraction_failures_return_ai_friendly_error_envelopes(self) -> None:
        """Ensure parser failures surface as AI-friendly query envelopes."""

        query_service = QueryService(
            router=HybridQueryRouter(),
            retriever=PgvectorBackedRetriever(
                connector=BrokenDocxConnector(),
                parser=FormatAwareDocumentParser(),
                embedding_provider=BgeM3EmbeddingProvider(),
                vector_store=InMemoryPgvectorStore(),
            ),
            answer_builder=GroundedAnswerBuilder(),
        )
        result = query_service.run_query(QueryInput(question="What does the broken document say?"))
        self.assertEqual(result.errors[0].error_code, "parsing.extraction_failed")
        self.assertEqual(result.errors[0].context["document_id"], "doc-bad")
        self.assertEqual(result.errors[0].context["stage"], "run_deterministic_path")

    def test_malformed_docx_xml_returns_ai_friendly_error_envelope(self) -> None:
        """Ensure malformed Office XML is wrapped in the extraction error envelope."""

        query_service = QueryService(
            router=HybridQueryRouter(),
            retriever=PgvectorBackedRetriever(
                connector=MalformedDocxXmlConnector(),
                parser=FormatAwareDocumentParser(),
                embedding_provider=BgeM3EmbeddingProvider(),
                vector_store=InMemoryPgvectorStore(),
            ),
            answer_builder=GroundedAnswerBuilder(),
        )

        result = query_service.run_query(
            QueryInput(question="What does the malformed document say?")
        )
        self.assertEqual(result.errors[0].error_code, "parsing.extraction_failed")
        self.assertEqual(result.errors[0].context["document_id"], "doc-malformed")
        self.assertEqual(result.errors[0].context["stage"], "run_deterministic_path")


if __name__ == "__main__":
    unittest.main()
