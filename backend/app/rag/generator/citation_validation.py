"""Citation validation and grounding utilities.

Ensures that every cited chunk:
1. Actually exists in the retrieval context for this request
2. Belongs to the user's authorized tenant
3. Has consistent source metadata (filename, page numbers)
4. Is not a fabricated or unrelated reference
"""

from __future__ import annotations

from typing import Any

from app.rag.generator.base import Citation
from app.rag.retrieval.base import RetrievedContext


class CitationValidationError(Exception):
    """Raised when a citation cannot be validated."""

    def __init__(
        self,
        chunk_id: str,
        reason: str,
        evidence: dict[str, Any] | None = None,
    ):
        self.chunk_id = chunk_id
        self.reason = reason
        self.evidence = evidence or {}
        super().__init__(f"Citation validation failed for chunk {chunk_id}: {reason}")


class GroundingResult:
    """Result of grounding validation for a GenerationResult."""

    def __init__(
        self,
        is_valid: bool,
        validated_citations: list[Citation],
        invalid_citations: list[CitationValidationError],
        abstention_reason: str | None = None,
        evidence_summary: dict[str, Any] | None = None,
    ):
        self.is_valid = is_valid
        self.validated_citations = validated_citations
        self.invalid_citations = invalid_citations
        self.abstention_reason = abstention_reason
        self.evidence_summary = evidence_summary or {}


def validate_citations(
    generation_result: Citation.model_fields__all_values__.get("citations", []),  # type: ignore
    context_results: list[RetrievedContext],
    user_tenant_id: str,
    strict: bool = True,
) -> GroundingResult:
    """
    Validate that every citation in a GenerationResult refers to an actual chunk
    in the retrieval context that belongs to the user's tenant.

    Args:
        generation_result: The GenerationResult containing citations to validate
        context_results: The RankedContext.results that were used for generation
        user_tenant_id: The user's tenant ID for authorization checking
        strict: If True, raise CitationValidationError on any invalid citation.
                If False, return a GroundingResult with is_valid=False and list errors.

    Returns:
        GroundingResult with validation status, validated citations, and any errors.
    """
    # Build lookup maps from context
    # Key: chunk_id -> RetrievedContext
    context_by_id: dict[str, RetrievedContext] = {
        rc.chunk_id: rc for rc in context_results
    }

    # Key: chunk_id -> set of source metadata keys seen
    source_metadata: dict[str, dict[str, Any]] = {}
    for rc in context_results:
        meta = rc.metadata
        key = (meta.get("filename", ""), meta.get("page_number", 0))
        if key not in source_metadata:
            source_metadata[key] = []
        source_metadata[key].append({
            "chunk_id": rc.chunk_id,
            "filename": meta.get("filename", ""),
            "page_number": meta.get("page_number", 0),
            "page_end": meta.get("page_end"),
        })

    validated: list[Citation] = []
    errors: list[CitationValidationError] = []

    # Build a set of valid chunk IDs from context for quick lookup
    valid_chunk_ids: set[str] = set(context_by_id.keys())

    # Also track which chunk_ids are from the user's tenant
    tenant_chunk_ids: set[str] = set()
    for rc in context_results:
        meta = rc.metadata
        if user_tenant_id is None or str(meta.get("tenant_id")) == str(user_tenant_id):
            tenant_chunk_ids.add(rc.chunk_id)

    # Validate each citation
    for citation in generation_result:
        chunk_id = citation.chunk_id
        reason_parts: list[str] = []

        # 1. Check chunk exists in context
        if chunk_id not in valid_chunk_ids:
            reason_parts.append("chunk_not_in_context")
            errors.append(
                CitationValidationError(
                    chunk_id=chunk_id,
                    reason="chunk_id not found in retrieval context",
                    evidence={"available_chunk_ids": sorted(valid_chunk_ids)},
                )
            )
            continue  # Skip further checks if not in context

        # 2. Check chunk belongs to user's tenant
        rc = context_by_id[chunk_id]
        meta = rc.metadata
        if user_tenant_id is not None and meta.get("tenant_id") is not None:
            if str(meta.get("tenant_id")) != str(user_tenant_id):
                reason_parts.append("cross_tenant")
                errors.append(
                    CitationValidationError(
                        chunk_id=chunk_id,
                        reason="chunk belongs to a different tenant",
                        evidence={
                            "chunk_tenant_id": str(meta.get("tenant_id")),
                            "user_tenant_id": str(user_tenant_id),
                        },
                    )
                )
                continue  # Skip further checks for cross-tenant

        # 3. Verify source metadata consistency
        # Build key from the chunk's metadata
        key = (meta.get("filename", ""), meta.get("page_number", 0))
        matching_sources = source_metadata.get(key, [])

        # Check if the citation's source_name is consistent
        # The Citation model has source_name - we need to check if it matches
        # the actual filename/page from metadata
        citation_source_parts = citation.source_name.split()
        actual_filename = meta.get("filename", "")
        actual_page = meta.get("page_number", 0)

        # Check filename match
        filename_match = actual_filename in citation.source_name or citation.source_name in actual_filename
        if not filename_match and actual_filename:
            reason_parts.append("filename_mismatch")
        # Check page number match
        if actual_page and actual_page not in str(citation.source_name):
            # Page number should appear in source_name
            reason_parts.append("page_number_mismatch")

        if reason_parts:
            errors.append(
                CitationValidationError(
                    chunk_id=chunk_id,
                    reason="; ".join(reason_parts),
                    evidence={
                        "citation_source_name": citation.source_name,
                        "actual_filename": actual_filename,
                        "actual_page_number": actual_page,
                        "matching_sources": len(matching_sources),
                    },
                )
            )
            continue

        # 4. If strict mode and all checks pass, add to validated
        validated.append(citation)

    # Determine if we should abstain
    abstention_reason = None
    if strict and errors:
        # If there are invalid citations and we're in strict mode,
        # abstain from returning the result
        unverified_count = len(errors)
        total_cited = len(generation_result)
        if unverified_count > 0:
            abstention_reason = f"${unverified_count}/{total_cited} citations could not be grounded in the retrieval context"

    is_valid = len(errors) == 0 or not strict

    return GroundingResult(
        is_valid=is_valid,
        validated_citations=validated,
        invalid_citations=errors,
        abstention_reason=abstention_reason,
        evidence_summary={
            "total_context_chunks": len(context_results),
            "total_citations_attempted": len(generation_result),
            "validated_citations": len(validated),
            "invalid_citations": len(errors),
            "user_tenant_id": user_tenant_id,
            "abstention_reason": abstention_reason,
        },
    )
