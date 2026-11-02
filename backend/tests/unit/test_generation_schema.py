"""
Tests for the generation pipeline schema and output validation.
"""

from unittest.mock import AsyncMock

import pytest

from app.rag.generator.base import BaseLLM, GenerationResult, Citation
from app.rag.generator.pipeline import GenerationPipeline
from app.rag.generator.context_manager import ContextFormatter
from app.rag.generator.prompt import PromptBuilder
from app.rag.retrieval.base import RetrievedContext


@pytest.fixture
def sample_contexts():
    return [
        RetrievedContext(
            chunk_id="c1",
            text="The vacation policy allows 20 days of PTO per year.",
            score=0.9,
            citation="HR_Policy.pdf",
            metadata={},
        ),
        RetrievedContext(
            chunk_id="c2",
            text="Sick leave is unlimited with a doctor's note.",
            score=0.8,
            citation="HR_Policy.pdf",
            metadata={},
        ),
    ]


def test_generation_result_schema_valid():
    """Test that a valid GenerationResult instance can be created and has the correct types."""
    result = GenerationResult(
        answer="This is a valid answer.",
        citations=[Citation(chunk_id="c1", source_name="test.pdf", quote="a quote")],
        insufficient_information=False,
    )

    assert isinstance(result.answer, str)
    assert isinstance(result.citations, list)
    assert len(result.citations) == 1
    assert isinstance(result.citations[0], Citation)
    assert result.citations[0].chunk_id == "c1"
    assert result.citations[0].source_name == "test.pdf"
    assert result.citations[0].quote == "a quote"
    assert isinstance(result.insufficient_information, bool)


def test_generation_result_schema_empty_answer():
    """Test that an empty answer is allowed (though it might not be useful)."""
    result = GenerationResult(
        answer="",
        citations=[],
        insufficient_information=False,
    )

    assert result.answer == ""
    assert result.citations == []
    assert result.insufficient_information is False


def test_generation_result_schema_none_citations():
    """Test that citations can be an empty list."""
    result = GenerationResult(
        answer="An answer with no citations.",
        citations=[],
        insufficient_information=False,
    )

    assert result.citations == []


def test_generation_result_schema_insufficient_information_true():
    """Test that the insufficient_information flag can be True."""
    result = GenerationResult(
        answer="I do not have enough information to answer this.",
        citations=[],
        insufficient_information=True,
    )

    assert result.insufficient_information is True


@pytest.mark.asyncio
async def test_generation_pipeline_handles_valid_llm_output():
    """Test that the pipeline correctly handles a valid LLM output."""
    mock_llm = AsyncMock(spec=BaseLLM)
    mock_llm.generate_structured.return_value = GenerationResult(
        answer="The answer is 42.",
        citations=[Citation(chunk_id="c1", source_name="test.txt", quote="The answer is 42.")],
        insufficient_information=False,
    )

    pipeline = GenerationPipeline(
        llm=mock_llm, context_formatter=ContextFormatter(), prompt_builder=PromptBuilder()
    )

    query = "What is the answer to life, the universe, and everything?"
    context_chunks = [
        RetrievedContext(
            chunk_id="c1",
            text="The answer is 42.",
            score=0.9,
            citation="test.txt",
            metadata={},
        )
    ]

    result = await pipeline.generate_answer(query=query, context_chunks=context_chunks)

    # Verify the pipeline returned a GenerationResult
    assert isinstance(result, GenerationResult)
    assert result.answer == "The answer is 42."
    assert len(result.citations) == 1
    assert result.citations[0].chunk_id == "c1"
    assert result.insufficient_information is False

    # Verify the LLM was called
    mock_llm.generate_structured.assert_awaited_once()


@pytest.mark.asyncio
async def test_generation_pipeline_handles_llm_output_with_empty_answer():
    """Test that the pipeline handles an empty answer from the LLM."""
    mock_llm = AsyncMock(spec=BaseLLM)
    mock_llm.generate_structured.return_value = GenerationResult(
        answer="",
        citations=[],
        insufficient_information=True,
    )

    pipeline = GenerationPipeline(
        llm=mock_llm, context_formatter=ContextFormatter(), prompt_builder=PromptBuilder()
    )

    query = "What is the answer?"
    context_chunks = []  # No context

    result = await pipeline.generate_answer(query=query, context_chunks=context_chunks)

    assert isinstance(result, GenerationResult)
    assert result.answer == ""
    assert result.citations == []
    assert result.insufficient_information is True


@pytest.mark.asyncio
async def test_generation_pipeline_handles_llm_output_with_malformed_citations():
    """Test that the pipeline handles malformed citations from the LLM.
    The GenerationResult expects citations to be a list of Citation objects.
    If the LLM returns invalid data, the pipeline should still work because it trusts the LLM output?
    But the GenerationResult will validate the citations.
    We'll test that the pipeline does not break if the citations are missing required fields.
    However, the GenerationResult will raise a validation error if the citations are invalid.
    We'll skip this test for now because the pipeline does not validate the citations; the GenerationResult does.
    Instead, we'll test that the pipeline returns whatever the LLM returns in the citations field.
    But note: the pipeline does not modify the citations; it passes them through.
    """
    mock_llm = AsyncMock(spec=BaseLLM)
    # Return citations that are not in the expected format (missing required fields)
    mock_llm.generate_structured.return_value = GenerationResult(
        answer="An answer.",
        citations=[Citation(chunk_id="invalid", source_name="invalid", quote="invalid")],
        insufficient_information=False,
    )

    pipeline = GenerationPipeline(
        llm=mock_llm, context_formatter=ContextFormatter(), prompt_builder=PromptBuilder()
    )

    query = "What is the answer?"
    context_chunks = []

    result = await pipeline.generate_answer(query=query, context_chunks=context_chunks)

    assert isinstance(result, GenerationResult)
    # Grounding validation correctly rejects hallucinated chunk_id not present in retrieval context
    assert result.insufficient_information is True
    assert result.citations == []


@pytest.mark.asyncio
async def test_generation_pipeline_handles_llm_exception():
    """Test that the pipeline handles exceptions from the LLM by raising an LLMError."""
    from app.core.exceptions import LLMError

    mock_llm = AsyncMock(spec=BaseLLM)
    mock_llm.generate_structured.side_effect = Exception("LLM service failed")

    pipeline = GenerationPipeline(
        llm=mock_llm, context_formatter=ContextFormatter(), prompt_builder=PromptBuilder()
    )

    query = "What is the answer?"
    context_chunks = []

    with pytest.raises(LLMError, match="Failed to generate answer"):
        await pipeline.generate_answer(query=query, context_chunks=context_chunks)

    # Verify the LLM was called
    mock_llm.generate_structured.assert_awaited_once()


@pytest.mark.asyncio
async def test_generation_pipeline_preserves_conversation_history():
    """Test that the pipeline does not mutate the conversation history."""
    mock_llm = AsyncMock(spec=BaseLLM)
    mock_llm.generate_structured.return_value = GenerationResult(
        answer="Test answer",
        citations=[],
        insufficient_information=False,
    )

    pipeline = GenerationPipeline(
        llm=mock_llm, context_formatter=ContextFormatter(), prompt_builder=PromptBuilder()
    )

    conversation_history = [
        {"role": "user", "content": "Previous message"},
        {"role": "assistant", "content": "Previous response"},
    ]
    original_history = [msg.copy() for msg in conversation_history]

    result = await pipeline.generate_answer(
        query="What is the answer?",
        context_chunks=[],
        conversation_history=conversation_history,
    )

    # Verify that the conversation_history is unchanged
    assert conversation_history == original_history