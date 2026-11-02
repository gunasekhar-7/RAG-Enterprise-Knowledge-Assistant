"""
End-to-end tests for the document ingestion pipeline.
"""

import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.ingestion.models import ParsedDocument, ExtractedPage, DocumentMetadata, DocumentType
from app.ingestion.pipeline import DocumentIngestionPipeline
from app.ingestion.validator import FileValidator


class TestDocumentIngestionPipelineE2E:
    """Test end-to-end document ingestion pipeline with mocked external services."""

    @pytest.fixture
    def pipeline(self):
        return DocumentIngestionPipeline()

    @pytest.fixture
    def sample_file_content(self):
        return b"This is a test document content for processing."

    @pytest.fixture
    def sample_filename(self):
        return "test.txt"

    @pytest.fixture
    def sample_tenant_id(self):
        return "default"

    @pytest.mark.asyncio
    async def test_ingest_successful_document(self, pipeline, sample_filename, sample_file_content, sample_tenant_id):
        """Test that a valid document flows through the pipeline to produce a ParsedDocument."""
        # Mock the validator to return valid metadata
        mock_validator = MagicMock(spec=FileValidator)
        mock_validator.validate.return_value = (
            "test.txt",  # sanitized_filename
            DocumentType.TXT,
            "text/plain",
            "a" * 64,  # sha256_hash
        )
        pipeline.validator = mock_validator

        # Mock the duplicate checker to return False (not a duplicate)
        async def mock_duplicate_checker(sha256_hash: str) -> bool:
            return False
        pipeline.duplicate_checker = mock_duplicate_checker

        # Use the real parser for TXT files
        # We do not mock the parser factory; we let it use the real parser.

        # Run ingestion
        result = await pipeline.process(
            filename=sample_filename,
            content=sample_file_content,
            tenant_id=sample_tenant_id,
        )

        # Verify that the validator was called
        mock_validator.validate.assert_called_once_with(sample_filename, sample_file_content)

        # Verify that the duplicate checker was called
        # Note: we cannot easily assert on the async mock, but we know it was called if no exception was raised

        # Verify the result
        assert isinstance(result, ParsedDocument)
        assert result.metadata.filename == "test.txt"
        assert result.metadata.sanitized_filename == "test.txt"
        assert result.metadata.file_type == DocumentType.TXT
        assert result.metadata.mime_type == "text/plain"
        assert result.metadata.sha256_hash == "a" * 64
        assert len(result.pages) == 1
        assert result.pages[0].text == "This is a test document content for processing."
        assert result.storage_key.startswith(f"raw/{sample_tenant_id}/")

    @pytest.mark.asyncio
    async def test_ingest_document_with_validation_failure(self, pipeline, sample_filename, sample_file_content, sample_tenant_id):
        """Test that the pipeline handles validation failures."""
        # Mock the validator to raise an exception
        mock_validator = MagicMock(spec=FileValidator)
        mock_validator.validate.side_effect = ValueError("Invalid file")
        pipeline.validator = mock_validator

        # Run ingestion and expect an exception
        with pytest.raises(ValueError, match="Invalid file"):
            await pipeline.process(
                filename=sample_filename,
                content=sample_file_content,
                tenant_id=sample_tenant_id,
            )

    @pytest.mark.asyncio
    async def test_ingest_duplicate_document(self, pipeline, sample_filename, sample_file_content, sample_tenant_id):
        """Test that the pipeline handles duplicate documents."""
        # Mock the validator to return valid metadata
        mock_validator = MagicMock(spec=FileValidator)
        mock_validator.validate.return_value = (
            "test.txt",
            DocumentType.TXT,
            "text/plain",
            "a" * 64,
        )
        pipeline.validator = mock_validator

        # Mock the duplicate checker to return True (duplicate)
        async def mock_duplicate_checker(sha256_hash: str) -> bool:
            return True
        pipeline.duplicate_checker = mock_duplicate_checker

        # Run ingestion and expect a DuplicateDocumentError
        from app.ingestion.exceptions import DuplicateDocumentError
        with pytest.raises(DuplicateDocumentError):
            await pipeline.process(
                filename=sample_filename,
                content=sample_file_content,
                tenant_id=sample_tenant_id,
            )

    @pytest.mark.asyncio
    async def test_ingest_document_with_parser_failure(self, pipeline, sample_filename, sample_file_content, sample_tenant_id):
        """Test that the pipeline handles parser failures."""
        # Mock the validator to return valid metadata
        mock_validator = MagicMock(spec=FileValidator)
        mock_validator.validate.return_value = (
            "test.txt",
            DocumentType.TXT,
            "text/plain",
            "a" * 64,
        )
        pipeline.validator = mock_validator

        # Mock the duplicate checker to return False
        async def mock_duplicate_checker(sha256_hash: str) -> bool:
            return False
        pipeline.duplicate_checker = mock_duplicate_checker

        # Mock the parser to raise an exception
        with patch("app.ingestion.pipeline.ParserFactory") as mock_parser_factory_class:
            mock_parser_factory_instance = MagicMock()
            mock_parser_factory_class.return_value = mock_parser_factory_instance
            mock_parser = MagicMock()
            mock_parser_factory_instance.get_parser.return_value = mock_parser
            mock_parser.parse.side_effect = Exception("Parser failed")

            # Run ingestion and expect an exception
            with pytest.raises(Exception, match="Parser failed"):
                await pipeline.process(
                    filename=sample_filename,
                    content=sample_file_content,
                    tenant_id=sample_tenant_id,
                )

            # Verify that the parser was called
            mock_parser_factory_instance.get_parser.assert_called_once_with(DocumentType.TXT)
            mock_parser.parse.assert_called_once()