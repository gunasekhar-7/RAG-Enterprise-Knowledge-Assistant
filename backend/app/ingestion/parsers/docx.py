"""Microsoft Word (.docx) document parser using python-docx."""

import io
from typing import Any

import docx
from docx.enum.style import WD_STYLE_TYPE

from app.core.logging import logger
from app.ingestion.exceptions import CorruptDocumentError, DocumentParsingError
from app.ingestion.models import DocumentMetadata, ExtractedPage
from app.ingestion.parsers.base import BaseParser


class DocxParser(BaseParser):
    """Parses DOCX documents into structured pages/sections, extracting paragraphs, tables, headings, and document metadata."""

    # Approximate word count per simulated page when physical page breaks are omitted
    WORDS_PER_PAGE_FALLBACK = 450

    def parse(
        self, content: bytes, metadata: DocumentMetadata
    ) -> tuple[list[ExtractedPage], dict[str, Any]]:
        extracted_pages: list[ExtractedPage] = []
        extracted_meta: dict[str, Any] = {}

        try:
            doc = docx.Document(io.BytesIO(content))
        except Exception as err:
            logger.error("docx_open_failed", error=str(err), filename=metadata.filename)
            raise CorruptDocumentError(
                f"Failed to open DOCX document '{metadata.filename}'. The file may be corrupt: {err}"
            ) from err

        try:
            # Extract document core properties
            props = doc.core_properties
            extracted_meta = {
                "title": props.title or None,
                "author": props.author or None,
                "created_at_meta": str(props.created) if props.created else None,
                "category": props.category or None,
                "subject": props.subject or None,
                "keywords": props.keywords or None,
                "last_modified_by": props.last_modified_by or None,
                "modified": str(props.modified) if props.modified else None,
            }

            # Collect structured content: paragraphs with heading info, tables
            text_blocks: list[tuple[str, dict[str, Any]]] = []  # (text, metadata)

            current_heading: str | None = None
            current_heading_level = 0

            for paragraph in doc.paragraphs:
                cleaned = self.clean_text(paragraph.text)
                if not cleaned:
                    continue

                # Check if paragraph is a heading
                heading_level = 0
                if paragraph.style and paragraph.style.type == WD_STYLE_TYPE.PARAGRAPH:
                    style_name = paragraph.style.name.lower()
                    if style_name.startswith("heading"):
                        try:
                            heading_level = int(style_name[-1]) if style_name[-1].isdigit() else 1
                        except ValueError:
                            heading_level = 1

                if heading_level > 0:
                    current_heading = cleaned
                    current_heading_level = heading_level
                    # Add heading as its own block
                    text_blocks.append((cleaned, {"type": "heading", "level": heading_level}))
                else:
                    text_blocks.append((cleaned, {"type": "paragraph", "heading": current_heading, "heading_level": current_heading_level}))

            # Process tables
            for table_idx, table in enumerate(doc.tables):
                table_lines = []
                for row in table.rows:
                    row_cells = [self.clean_text(cell.text) for cell in row.cells]
                    if any(row_cells):
                        table_lines.append(" | ".join(row_cells))
                if table_lines:
                    table_text = "\n".join(table_lines)
                    text_blocks.append((table_text, {"type": "table", "table_index": table_idx}))

            # Combine into pages (partitioning by natural size)
            all_text = "\n\n".join(block[0] for block in text_blocks)
            words = all_text.split()

            if not words:
                # Still emit a single empty page for valid empty documents
                extracted_pages.append(
                    ExtractedPage(page_number=1, text="", metadata={"type": "docx_empty"})
                )
            else:
                # Segment words into simulated pages of ~450 words, preserving structure where possible
                chunk_words: list[str] = []
                current_page = 1

                for word in words:
                    chunk_words.append(word)
                    if len(chunk_words) >= self.WORDS_PER_PAGE_FALLBACK:
                        page_text = " ".join(chunk_words)
                        extracted_pages.append(
                            ExtractedPage(
                                page_number=current_page,
                                text=self.clean_text(page_text),
                                metadata={"type": "docx_section"},
                            )
                        )
                        chunk_words = []
                        current_page += 1

                # Append remaining words
                if chunk_words:
                    page_text = " ".join(chunk_words)
                    extracted_pages.append(
                        ExtractedPage(
                            page_number=current_page,
                            text=self.clean_text(page_text),
                            metadata={"type": "docx_section"},
                        )
                    )

            logger.info(
                "docx_parsed_successfully",
                filename=metadata.filename,
                total_sections=len(extracted_pages),
            )

        except Exception as err:
            logger.error("docx_parse_error", error=str(err), filename=metadata.filename)
            raise DocumentParsingError(
                f"Unexpected error parsing DOCX '{metadata.filename}': {err}"
            ) from err

        return extracted_pages, extracted_meta
