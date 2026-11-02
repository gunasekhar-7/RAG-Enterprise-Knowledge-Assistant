import structlog

from app.rag.generator.base import GenerationResult
from app.rag.generator.citation_validation import validate_citations

logger = structlog.get_logger(__name__)


class GenerationPipeline:
    def __init__(self, llm, context_formatter, prompt_builder):
        self.llm = llm
        self.context_formatter = context_formatter
        self.prompt_builder = prompt_builder
        self.validator = validate_citations

    async def generate_answer(self, query, context_chunks, conversation_history=None, user_tenant_id=None):
        formatted_context = self.context_formatter.build_context_string(context_chunks)
        system_prompt = self.prompt_builder.build_system_prompt(formatted_context)
        messages = []
        messages.append({"role": "user", "content": query})
        try:
            result = await self.llm.generate_structured(
                system_prompt=system_prompt, messages=messages, request_id=getattr(self.llm, "request_id", None)
            )
        except Exception as e:
            from app.core.exceptions import LLMError
            raise LLMError(message="Failed to generate answer", model=getattr(self.llm, "model_name", "unknown"), retryable=True, details={"error": str(e)})
        # Validate citations
        grounding = self.validator(result.citations, context_chunks, user_tenant_id, strict=True)
        if not grounding.is_valid and grounding.abstention_reason:
            result = GenerationResult(answer="", citations=[], insufficient_information=True)
        return result
