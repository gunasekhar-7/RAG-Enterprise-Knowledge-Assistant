"""Parser for Plain Text (.txt) and Markdown (.md) documents."""

import re
from typing import Any

from app.core.logging import logger
from app.ingestion.exceptions import DocumentParsingError
from app.ingestion.models import DocumentMetadata, DocumentType, ExtractedPage
from app.ingestion.parsers.base import BaseParser


class TextParser(BaseParser):
    """Parses plain text and Markdown documents, segmenting long texts into logical pages/sections."""

    WORDS_PER_PAGE = 500

    def parse(
        self, content: bytes, metadata: DocumentMetadata
    ) -> tuple[list[ExtractedPage], dict[str, Any]]:
        extracted_pages: list[ExtractedPage] = []
        extracted_meta: dict[str, Any] = {}

        try:
            # Decode text with UTF-8 primary, fallback to Latin-1
            try:
                raw_text = content.decode("utf-8")
            except UnicodeDecodeError:
                raw_text = content.decode("latin-1")

            cleaned_text = self.clean_text(raw_text)

            # Metadata extraction: extract title from Markdown '# Title' if present
            title = None
            if metadata.file_type == DocumentType.MARKDOWN:
                title_match = re.search(r"^#\s+(.+)$", cleaned_text, re.MULTILINE)
                if title_match:
                    title = title_match.group(1).strip()

            extracted_meta = {
                "title": title or metadata.sanitized_filename,
                "format": metadata.file_type.value,
            }

            if metadata.file_type == DocumentType.MARKDOWN:
                # For Markdown, split by headings to preserve section structure
                extracted_pages = self._parse_markdown_by_headings(cleaned_text)
            else:
                # For plain text, segment by word thresholds
                extracted_pages = self._segment_text_by_words(cleaned_text)

            logger.info(
                "text_document_parsed",
                filename=metadata.filename,
                total_sections=len(extracted_pages),
            )

        except Exception as err:
            logger.error("text_parse_error", error=str(err), filename=metadata.filename)
            raise DocumentParsingError(
                f"Failed to parse text document '{metadata.filename}': {err}"
            ) from err

        return extracted_pages, extracted_meta

    def _parse_markdown_by_headings(self, text: str) -> list[ExtractedPage]:
        """Parse Markdown by splitting on headings (#, ##, ###) to preserve section structure."""
        # Split by markdown headings (# through ######)
        heading_pattern = re.compile(r'^(#{1,6})\s+(.+)$', re.MULTILINE)
        sections = []
        last_end = 0

        for match in heading_pattern.finditer(text):
            # Add text before this heading as part of previous section (if any)
            if match.start() > last_end:
                sections.append((None, text[last_end:match.start()].strip()))

            level = len(match.group(1))
            heading_text = match.group(2).strip()
            sections.append((heading_text, heading_text))
            last_end = match.end()

        # Add remaining text after last heading
        if last_end < len(text):
            sections.append((None, text[last_end:].strip()))

        # Now build pages from sections, combining small ones
        pages = []
        current_page = 1
        current_words: list[str] = []

        for heading, section_text in sections:
            section_text = section_text.strip()
            if not section_text:
                continue

            words = section_text.split()

            for word in words:
                current_words.append(word)
                if len(current_words) >= self.WORDS_PER_PAGE:
                    pages.append(
                        ExtractedPage(
                            page_number=current_page,
                            text=" ".join(current_words),
                            metadata={"type": "markdown_section"},
                        )
                    )
                    current_words = []
                    current_page += 1

        if current_words:
            pages.append(
                ExtractedPage(
                    page_number=current_page,
                    text=" ".join(current_words),
                    metadata={"type": "markdown_section"},
                )
            )

        if not pages:
            pages.append(ExtractedPage(page_number=1, text="", metadata={"type": "empty_text"}))

        return pages

    def _segment_text_by_words(self, text: str) -> list[ExtractedPage]:
        """Segment plain text by word thresholds."""
        words = text.split()
        if not words:
            return [ExtractedPage(page_number=1, text="", metadata={"type": "empty_text"})]

        pages = []
        current_page = 1
        chunk_words: list[str] = []

        for word in words:
            chunk_words.append(word)
            if len(chunk_words) >= self.WORDS_PER_PAGE:
                pages.append(
                    ExtractedPage(
                        page_number=current_page,
                        text=" ".join(chunk_words),
                        metadata={"type": "text_section"},
                    )
                )
                chunk_words = []
                current_page += 1

        if chunk_words:
            pages.append(
                ExtractedPage(
                    page_number=current_page,
                    text=" ".join(chunk_words),
                    metadata={"type": "text_section"},
                )
            )

        return pages
