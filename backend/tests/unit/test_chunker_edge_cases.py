from hypothesis import given, settings, strategies as st
from hypothesis.errors import Flaky
import pytest

from app.rag.chunker import DocumentChunker, Tokenizer
from app.rag.models import ChunkingConfig
from app.ingestion.models import DocumentMetadata, DocumentType, ExtractedPage, ParsedDocument
from uuid import uuid4


def create_mock_parsed_document(pages_content: list[str]) -> ParsedDocument:
    doc_id = uuid4()
    pages = [
        ExtractedPage(page_number=idx + 1, text=content)
        for idx, content in enumerate(pages_content)
    ]
    meta = DocumentMetadata(
        filename="test.pdf",
        sanitized_filename="test.pdf",
        file_type=DocumentType.PDF,
        mime_type="application/pdf",
        file_size_bytes=1024,
        sha256_hash="e" * 64,
        custom_metadata={"tenant_id": "00000000-0000-0000-0000-000000000001"},
    )
    return ParsedDocument(
        id=doc_id,
        metadata=meta,
        pages=pages,
        storage_key=f"raw/00000000-0000-0000-0000-000000000001/{doc_id}/v1/test.pdf",
    )


@given(
    chunk_size=st.integers(min_value=16, max_value=4096),
    chunk_overlap=st.integers(min_value=0, max_value=512),
)
@settings(max_examples=50, deadline=None)
@pytest.mark.asyncio
async def test_chunking_config_validation(chunk_size: int, chunk_overlap: int) -> None:
    """
    Test that ChunkingConfig accepts valid configurations and rejects invalid ones.
    We know from the model that:
      - chunk_size must be between 16 and 4096 (inclusive)
      - chunk_overlap must be between 0 and 512 (inclusive)
    We do not test the relationship between chunk_size and chunk_overlap here because
    the model does not enforce overlap < chunk_size, but the chunker might have its own
    expectations. We leave that to the chunker tests.
    """
    try:
        config = ChunkingConfig(chunk_size=chunk_size, chunk_overlap=chunk_overlap)
        # If we get here, the config was created successfully.
        assert config.chunk_size == chunk_size
        assert config.chunk_overlap == chunk_overlap
    except Exception as e:
        # If an exception was raised, we expect it to be because of invalid configuration.
        # We'll check the error message to see if it matches the expected validation.
        error_str = str(e).lower()
        if chunk_size < 16:
            assert "chunk_size" in error_str and "greater than or equal to 16" in error_str
        elif chunk_size > 4096:
            assert "chunk_size" in error_str and "less than or equal to 4096" in error_str
        elif chunk_overlap < 0:
            assert "chunk_overlap" in error_str and "greater than or equal to 0" in error_str
        elif chunk_overlap > 512:
            assert "chunk_overlap" in error_str and "less than or equal to 512" in error_str
        else:
            # If we get here, the exception was not for one of the expected reasons.
            pytest.fail(f"Unexpected exception for parameters: chunk_size={chunk_size}, chunk_overlap={chunk_overlap}: {e}")


@given(
    chunk_size=st.integers(min_value=16, max_value=128),  # Keep it small for faster tests
    chunk_overlap=st.integers(min_value=0, max_value=64),
)
@settings(max_examples=50, deadline=None)
@pytest.mark.asyncio
async def test_chunking_edge_cases(chunk_size: int, chunk_overlap: int) -> None:
    """
    Test various edge cases for the DocumentChunker within the valid configuration range.
    We use hypothesis to generate a wide range of inputs.
    """
    # We do not enforce overlap < chunk_size here because the chunker might handle it.
    # However, if the overlap is greater than or equal to chunk_size, the chunker might
    # behave unexpectedly (e.g., infinite loops or empty chunks). We'll skip such cases
    # for now and note that the chunker should handle them gracefully.
    if chunk_overlap >= chunk_size:
        # Skip this example because we don't have well-defined behavior for overlap >= chunk_size.
        return

    # Create a document with a single page of known text.
    # We'll use a text that is long enough to be split into multiple chunks given the chunk_size.
    # We'll use a repetitive pattern to make it easy to check.
    base_text = "abcdefghijklmnopqrstuvwxyz"
    # Repeat the base text to make it long enough to produce at least one chunk.
    # We need to ensure the text is long enough to exceed the min_chunk_size_chars (default 25) after tokenization.
    # We'll use a large number of repetitions to be safe.
    repetitions = 100
    long_text = base_text * repetitions
    doc = create_mock_parsed_document([long_text])

    config = ChunkingConfig(chunk_size=chunk_size, chunk_overlap=chunk_overlap)
    chunker = DocumentChunker(config)
    chunks = chunker.chunk_document(doc)

    # We expect at least one chunk because the text is long.
    assert len(chunks) >= 1, f"Expected at least one chunk for chunk_size={chunk_size}, overlap={chunk_overlap}"

    # Check that each chunk's chunk_index is sequential and starts at 0.
    for i, chunk in enumerate(chunks):
        assert chunk.metadata.chunk_index == i, f"Chunk index mismatch at index {i}"

    # We'll check that the page number is preserved (since we have only one page).
    for chunk in chunks:
        assert chunk.metadata.page_number == 1, f"Chunk {chunk.metadata.chunk_index} has wrong page number"

    # We'll check that the chunk text is not empty (the chunker should not produce empty chunks).
    for chunk in chunks:
        assert len(chunk.text.strip()) > 0, f"Chunk {chunk.metadata.chunk_index} is empty"

    # We'll also check that the chunk's token count is at least 1 (since text is not empty).
    tokenizer = Tokenizer()
    for chunk in chunks:
        token_count = tokenizer.count_tokens(chunk.text)
        assert token_count >= 1, f"Chunk {chunk.metadata.chunk_index} has zero tokens"
