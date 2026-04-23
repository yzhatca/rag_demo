"""Approved read-only runtime tools for the bounded agentic path."""

from __future__ import annotations

from dataclasses import dataclass

from apps.backend.app.models.domain import ChunkEvidence, UserAccessContext
from apps.backend.app.services.retrieval import Retriever


APPROVED_RUNTIME_TOOL_NAMES = (
    "search_documents",
    "filter_by_metadata",
    "fetch_chunk",
    "fetch_document_context",
    "assemble_citations",
)


@dataclass(slots=True)
class RuntimeToolRegistry:
    """Deny-by-default registry for approved runtime knowledge tools."""

    retriever: Retriever
    approved_tool_names: tuple[str, ...] = APPROVED_RUNTIME_TOOL_NAMES

    def invoke(self, tool_name: str, **arguments: object) -> object:
        """Invoke an approved runtime tool by name.

        Args:
            tool_name: The registered read-only tool name.
            **arguments: Keyword arguments forwarded to the tool implementation.

        Returns:
            object: The tool-specific result object.

        Raises:
            ValueError: Raised when the requested tool is not in the approved whitelist.
        """

        if tool_name not in self.approved_tool_names:
            approved_tools = ", ".join(self.approved_tool_names)
            raise ValueError(
                f"Runtime tool '{tool_name}' is not in the approved whitelist: {approved_tools}."
            )
        tool = getattr(self, f"_{tool_name}")
        return tool(**arguments)

    def _search_documents(
        self,
        query: str,
        filters: dict[str, object],
        top_k: int,
        access_context: UserAccessContext,
    ) -> list[ChunkEvidence]:
        """Return ranked authorized evidence for a subquery.

        Args:
            query: The normalized subquery to search for.
            filters: Structured metadata filters.
            top_k: Maximum number of hits to return.
            access_context: The request authorization context.

        Returns:
            list[ChunkEvidence]: Ranked authorized evidence candidates.
        """

        return self._filter_authorized_evidence(
            evidence=self.retriever.search(
                query=query,
                filters=filters,
                top_k=top_k,
                access_context=access_context,
            )
        )

    def _filter_by_metadata(
        self,
        candidates: list[ChunkEvidence],
        filters: dict[str, object],
    ) -> list[ChunkEvidence]:
        """Filter evidence candidates by exact metadata match.

        Args:
            candidates: Ranked evidence candidates from a prior retrieval call.
            filters: Structured metadata filters to enforce.

        Returns:
            list[ChunkEvidence]: Candidates that satisfy every filter constraint.
        """

        if not filters:
            return self._filter_authorized_evidence(evidence=candidates)
        filtered_items: list[ChunkEvidence] = []
        for item in candidates:
            if all(item.metadata.get(key) == value for key, value in filters.items()):
                filtered_items.append(item)
        return self._filter_authorized_evidence(evidence=filtered_items)

    def _fetch_chunk(
        self,
        chunk_id: str,
        access_context: UserAccessContext,
    ) -> ChunkEvidence | None:
        """Load a single authorized chunk by identifier.

        Args:
            chunk_id: The chunk identifier to load.
            access_context: The request authorization context.

        Returns:
            ChunkEvidence | None: The authorized chunk when found.
        """

        evidence = self.retriever.fetch_chunk(
            chunk_id=chunk_id,
            access_context=access_context,
        )
        if evidence is None:
            return None
        return evidence if self._is_authorized_evidence(item=evidence) else None

    def _fetch_document_context(
        self,
        document_id: str,
        chunk_id: str,
        access_context: UserAccessContext,
        window_size: int = 1,
    ) -> list[ChunkEvidence]:
        """Load authorized neighboring chunks around a cited chunk.

        Args:
            document_id: The parent document identifier.
            chunk_id: The anchor chunk identifier.
            access_context: The request authorization context.
            window_size: The number of neighboring chunks to include on each side.

        Returns:
            list[ChunkEvidence]: Authorized document-context chunks.
        """

        return self._filter_authorized_evidence(
            evidence=self.retriever.fetch_document_context(
                document_id=document_id,
                chunk_id=chunk_id,
                access_context=access_context,
                window_size=window_size,
            )
        )

    def _assemble_citations(
        self,
        evidence: list[ChunkEvidence],
        top_k: int,
    ) -> list[ChunkEvidence]:
        """Deduplicate and keep only citation-safe evidence candidates.

        Args:
            evidence: Evidence gathered so far in the agentic loop.
            top_k: Maximum number of evidence records to keep.

        Returns:
            list[ChunkEvidence]: Deduplicated authorized evidence records.
        """

        deduplicated_items: list[ChunkEvidence] = []
        seen_pairs: set[tuple[str, str]] = set()
        for item in sorted(evidence, key=lambda candidate: candidate.score, reverse=True):
            if not self._is_authorized_evidence(item=item):
                continue
            citation_key = (item.document_id, item.chunk_id)
            if citation_key in seen_pairs:
                continue
            seen_pairs.add(citation_key)
            deduplicated_items.append(item)
            if len(deduplicated_items) >= top_k:
                break
        return deduplicated_items

    def _filter_authorized_evidence(self, evidence: list[ChunkEvidence]) -> list[ChunkEvidence]:
        """Keep only evidence that satisfies runtime authorization requirements.

        Args:
            evidence: Evidence records returned by a retriever operation.

        Returns:
            list[ChunkEvidence]: Evidence records that are safe for runtime use.
        """

        return [item for item in evidence if self._is_authorized_evidence(item=item)]

    def _is_authorized_evidence(self, item: ChunkEvidence) -> bool:
        """Check whether a chunk remains safe to expose through a runtime tool.

        Args:
            item: The evidence record under evaluation.

        Returns:
            bool: True when the evidence remains authorized and permission metadata is current.
        """

        if item.authorization_status != "authorized":
            return False
        permissions_status = item.metadata.get("permissions_status")
        return permissions_status in {None, "", "current"}
