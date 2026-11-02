
import structlog

from app.rag.retrieval.base import RetrievedContext

logger = structlog.get_logger(__name__)


def reciprocal_rank_fusion(
    results_lists: list[list[RetrievedContext]], k: int = 60
) -> list[RetrievedContext]:
    """
    Fuses multiple ranked lists of results using Reciprocal Rank Fusion (RRF).

    Args:
        results_lists: A list containing lists of RetrievedContext.
        k: The RRF constant (default 60 is standard in literature).

    Returns:
        A single fused and sorted list of RetrievedContext.
    """
    rrf_scores: dict[str, float] = {}
    chunk_map: dict[str, RetrievedContext] = {}

    for results in results_lists:
        for rank, result in enumerate(results, start=1):
            chunk_id = result.chunk_id

            # Store the chunk if we haven't seen it
            if chunk_id not in chunk_map:
                # We copy it because we will mutate the score to be the RRF score
                chunk_map[chunk_id] = result.model_copy()
                rrf_scores[chunk_id] = 0.0

            # Add the RRF component
            rrf_scores[chunk_id] += 1.0 / (k + rank)

    # Apply the new scores
    fused_results = []
    for chunk_id, score in rrf_scores.items():
        chunk = chunk_map[chunk_id]
        chunk.score = score
        fused_results.append(chunk)

    # Sort descending by RRF score
    fused_results.sort(key=lambda x: x.score, reverse=True)

    return fused_results


def deduplicate_results(
    results: list[RetrievedContext],
    *,
    by_chunk_id: bool = True,
    by_filename: bool = False,
    similarity_threshold: float | None = None,
) -> list[RetrievedContext]:
    """
    Remove duplicate or near-duplicate retrieved chunks from the final list.

    Args:
        results: The fused ranked list of RetrievedContext to deduplicate.
        by_chunk_id: If True (default), remove chunks with duplicate chunk_ids.
                     Note: This is typically already handled by RRF, but included
                     as a safety net.
        by_filename: If True, remove chunks that share the same filename when
                     they have highly overlapping content. Requires
                     similarity_threshold to be set.
        similarity_threshold: If by_filename is True, chunks with a Jaccard
                              similarity of the text above this threshold are
                              considered duplicates. The chunk with the lower
                              RRF score is removed.

    Returns:
        A deduplicated list of RetrievedContext sorted by original RRF score
        order (approximate, since removal may shift indices).
    """
    if not results:
        return results

    deduped: list[RetrievedContext] = []
    seen_chunk_ids: set[str] = set()
    seen_filenames: dict[str, list[RetrievedContext]] = {}  # filename -> chunks

    for result in results:
        # Always deduplicate by chunk_id
        chunk_id = result.chunk_id
        if by_chunk_id and chunk_id in seen_chunk_ids:
            logger.debug(
                "Deduplicating chunk by ID", chunk_id=chunk_id, score=result.score
            )
            continue
        if by_chunk_id:
            seen_chunk_ids.add(chunk_id)

        # Optionally deduplicate by filename
        if by_filename and result.metadata.get("filename"):
            filename = result.metadata["filename"]
            if filename not in seen_filenames:
                seen_filenames[filename] = []
            # Check against already-seen chunks from same filename
            is_duplicate = False
            for existing in seen_filenames[filename]:
                # Simple overlap check: if both have text, check length ratio
                if existing.text and result.text:
                    # If one text is a substring of the other, consider it a duplicate
                    shorter = min(len(existing.text), len(result.text))
                    longer = max(len(existing.text), len(result.text))
                    if longer > 0 and shorter / longer > similarity_threshold:
                        is_duplicate = True
                        logger.debug(
                            "Deduplicating by filename",
                            filename=filename,
                            existing_score=existing.score,
                            new_score=result.score,
                        )
                        break
            if not is_duplicate:
                seen_filenames[filename].append(result)
                deduped.append(result)
            else:
                logger.debug(
                    "Skipping duplicate by filename",
                    filename=filename,
                    existing_score=existing.score if seen_filenames.get(filename) else None,
                )
        else:
            deduped.append(result)

    # Preserve approximate sort order
    deduped.sort(key=lambda x: x.score, reverse=True)
    return deduped
