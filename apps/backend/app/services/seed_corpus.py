"""Seed corpus used for local retrieval tests and demos."""

from __future__ import annotations

from apps.backend.app.models.domain import ChunkEvidence


def build_seed_corpus() -> list[ChunkEvidence]:
    """Build the starter corpus for deterministic and agentic query tests.

    Returns:
        list[ChunkEvidence]: Seed chunk evidence records with stable metadata.
    """

    return [
        ChunkEvidence(
            document_id="doc-001",
            chunk_id="chunk-001",
            title="Supported document formats",
            text="The platform supports PDF, DOCX, XLSX, Markdown, and TXT documents for ingestion.",
            score=0.62,
            metadata={"source": "seed", "topic": "formats", "doc_type": "pdf"},
        ),
        ChunkEvidence(
            document_id="doc-002",
            chunk_id="chunk-002",
            title="Query routing architecture",
            text="Simple questions use a deterministic retrieval pipeline while complex questions use a bounded agentic path.",
            score=0.64,
            metadata={"source": "seed", "topic": "routing", "doc_type": "md"},
        ),
        ChunkEvidence(
            document_id="doc-003",
            chunk_id="chunk-003",
            title="Product runtime stack",
            text="The product runtime uses FastAPI, LangGraph, Postgres, and pgvector in a six-layer architecture.",
            score=0.66,
            metadata={"source": "seed", "topic": "architecture", "doc_type": "md"},
        ),
        ChunkEvidence(
            document_id="doc-004",
            chunk_id="chunk-004",
            title="Ingestion source strategy",
            text="The MVP uses a Google Drive connector first and keeps a SharePoint connector as a later migration target.",
            score=0.63,
            metadata={"source": "seed", "topic": "connectors", "doc_type": "docx"},
        ),
        ChunkEvidence(
            document_id="doc-005",
            chunk_id="chunk-005",
            title="Provider abstraction",
            text="The product uses provider abstraction so Groq can be replaced later without changing the upper graph logic.",
            score=0.61,
            metadata={"source": "seed", "topic": "providers", "doc_type": "md"},
        ),
        ChunkEvidence(
            document_id="doc-006",
            chunk_id="chunk-006",
            title="Deterministic retrieval expectations",
            text="Deterministic answers must include citations, confidence, and a trace summary, and must refuse when evidence is missing.",
            score=0.67,
            metadata={"source": "seed", "topic": "acceptance", "doc_type": "txt"},
        ),
    ]
