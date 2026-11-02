"""Data models for document chunks, chunk metadata, and chunking configurations."""

from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ChunkMetadata(BaseModel):
    """Rich metadata preserved with every document chunk for retrieval and citations."""

    document_id: UUID = Field(..., description="ID of parent document")
    tenant_id: UUID = Field(..., description="ID of the tenant owner")
    chunk_index: int = Field(..., ge=0, description="Sequential 0-indexed position within document")
    page_number: int = Field(..., ge=1, description="Primary starting page number for citations")
    page_end: int | None = Field(None, ge=1, description="Ending page number if chunk spans pages")
    section_heading: str | None = Field(None, description="Active section or header context")
    filename: str = Field(..., description="Original source document filename")
    token_count: int = Field(..., ge=0, description="Exact token count of chunk text")
    char_count: int = Field(..., ge=0, description="Character count of chunk text")
    custom_metadata: dict[str, Any] = Field(
        default_factory=dict, description="Custom tenant or domain metadata"
    )
    embedding_model: str | None = Field(None, description="Name of the embedding model used")
    embedding_dimension: int | None = Field(None, description="Dimension of the embedding vector")


class DocumentChunk(BaseModel):
    """An individual indexed passage ready for embedding and hybrid retrieval."""

    chunk_id: str = Field(
        ..., description="Deterministic unique ID: {document_id}_c{chunk_index:04d}"
    )
    document_id: UUID = Field(...)
    text: str = Field(..., min_length=1, description="Passage text content")
    metadata: ChunkMetadata
    embedding: list[float] | None = Field(default=None, description="Dense vector embedding")

    model_config = ConfigDict(extra="allow")

    @property
    def citation_source(self) -> str:
        """Human-readable citation label, e.g. 'Employee_Handbook.pdf (Page 3)'."""
        if self.metadata.page_end and self.metadata.page_end != self.metadata.page_number:
            return f"{self.metadata.filename} (Pages {self.metadata.page_number}-{self.metadata.page_end})"
        return f"{self.metadata.filename} (Page {self.metadata.page_number})"


class ChunkingConfig(BaseModel):
    """Fine-grained configuration for experimental tuning of the chunking engine.

    Each parameter is deliberately exposed so that quality experiments can be
    reproduced by changing one value at a time and running the chunking pipeline
    on the same document set.  Do not enable multiple unrelated changes in a
    single run.
    """

    chunk_size: int = Field(
        default=512,
        ge=16,
        le=4096,
        description="Target maximum chunk size in tokens",
    )
    chunk_overlap: int = Field(
        default=64,
        ge=0,
        le=512,
        description="Number of overlapping tokens between consecutive chunks",
    )
    tokenizer_encoding: str = Field(
        default="cl100k_base",
        description="tiktoken encoding used for token measurement (e.g. cl100k_base for OpenAI)",
    )
    min_chunk_size_chars: int = Field(
        default=25,
        ge=1,
        description="Discard noise chunks smaller than this character threshold",
    )
    preserve_page_boundaries: bool = Field(
        default=True,
        description="If True, chunks never cross page boundaries to ensure 100% exact page citations",
    )
    extract_section_headers: bool = Field(
        default=True,
        description="If True, detect Markdown/text section headers and bind them to chunk metadata",
    )
    separators: list[str] = Field(
        default_factory=lambda: [
            "\n\n",  # Paragraph breaks
            "\n",  # Line breaks
            ". ",  # Sentences
            "? ",  # Questions
            "! ",  # Exclamations
            "; ",  # Clauses
            " ",  # Words
            "",  # Character fallback
        ]
    )
    # --- Semantic / structural chunking controls ---
    # When use_semantic_chunking is False (default), the chunker behaves exactly
    # as it has historically: recursive-separator splitting with overlap.
    # When True, the chunker may use sentence-level boundaries and TF-IDF-based
    # segment detection.  This flag is intentionally narrow so that experiments
    # can isolate its effect.
    use_semantic_chunking: bool = Field(
        default=False,
        description="If True, enable sentence-aware semantic segment splitting.",
    )
    # When use_parent_child is False (default), chunks are flat index entries.
    # When True, each logical document produces a parent chunk (one per page or
    # per major section) and child chunks (one per paragraph/subsection).  The
    # parent chunk's text summarises its children; child chunks carry the full
    # paragraph text.  This is only enabled when the document parser has already
    # extracted page-level and section-level metadata.
    use_parent_child: bool = Field(
        default=False,
        description="If True, produce parent-child chunk pairs for hierarchical retrieval.",
    )
    # Parent chunk size as a fraction of the configured chunk_size.  When
    # use_parent_child is True, the parent is made smaller so that the child
    # provides the detailed context.
    parent_chunk_fraction: float = Field(
        default=0.5,
        ge=0.1,
        le=0.9,
        description="Fraction of chunk_size used for parent chunks (0.5 = half).",
    )
