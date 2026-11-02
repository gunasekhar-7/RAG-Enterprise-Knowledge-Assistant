import json
import time
from collections.abc import Callable

import litellm
import structlog
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from app.core.config import settings
from app.core.exceptions import LLMError, LLMRateLimitError, LLMTimeoutError
from app.core.metrics import LLM_LATENCY, TOKEN_USAGE_TOTAL
from app.rag.generator.base import BaseLLM, GenerationResult

logger = structlog.get_logger(__name__)

# Circuit breaker state (per-model, set at instance level)
_circuit_breaker_state: dict = {}


class CircuitBreakerError(Exception):
    """Raised when circuit breaker is open - LLM calls are blocked."""
    pass


def _circuit_breaker(key: str, failure_threshold: int = 5, recovery_timeout: int = 300) -> Callable:
    """
    Decorator-based circuit breaker for LLM calls.
    
    - Tracks failures per model/key
    - Opens circuit after failure_threshold consecutive failures
    - Blocks calls for recovery_timeout seconds when open
    - Automatically closes after recovery_timeout for a test call
    """
    state = _circuit_breaker_state.setdefault(key, {
        "failures": 0,
        "open": False,
        "last_failure": 0,
    })

    def decorator(func: Callable) -> Callable:
        async def wrapper(*args, **kwargs):
            # Check if circuit is open
            if state["open"]:
                now = time.time()
                if now - state["last_failure"] > recovery_timeout:
                    # Try half-open: allow one test call through
                    state["open"] = False
                    state["failures"] = 0
                else:
                    # Circuit is fully open - block the call
                    raise CircuitBreakerError(
                        f"Circuit breaker open for {key}. "
                        f"LLM service appears unavailable. "
                        f"Retry after {recovery_timeout}s."
                    )
            try:
                result = await func(*args, **kwargs)
                # Success - reset failure count and close circuit if open
                state["failures"] = 0
                if state["open"]:
                    state["open"] = False
                return result
            except Exception:
                state["failures"] += 1
                state["last_failure"] = time.time()
                if state["failures"] >= failure_threshold:
                    state["open"] = True
                raise
        return wrapper
    return decorator


class LiteLLMGenerator(BaseLLM):
    """
    Implements LLM generation using LiteLLM to support multiple providers (OpenAI, Anthropic, etc).
    Handles automatic retries for rate limits and ensures structured Pydantic output.
    """

    def __init__(self, model_name: str = "gpt-4o-mini", temperature: float = 0.1, request_id: str | None = None):
        self.model_name = model_name
        self.temperature = temperature
        self.request_id = request_id
        logger.info("Initialized LiteLLMGenerator", model=model_name, temp=temperature, request_id=request_id)

    # Retry configuration from settings - computed at class load time
    _RETRY_ATTEMPTS = int(getattr(settings, "LLM_RETRY_ATTEMPTS", 3))
    _RETRY_MIN_WAIT = float(getattr(settings, "LLM_RETRY_MIN_WAIT_SECONDS", 2))
    _RETRY_MAX_WAIT = float(getattr(settings, "LLM_RETRY_MAX_WAIT_SECONDS", 10))
    _RETRY_BACKOFF_MULT = float(getattr(settings, "LLM_RETRY_BACKOFF_MULTIPLIER", 1.0))

    @retry(
        stop=stop_after_attempt(_RETRY_ATTEMPTS),
        retry=retry_if_exception_type(
            (litellm.exceptions.RateLimitError, litellm.exceptions.ServiceUnavailableError)
        ),
        wait=wait_exponential(
            multiplier=_RETRY_BACKOFF_MULT,
            min=_RETRY_MIN_WAIT,
            max=_RETRY_MAX_WAIT,
        ),
        reraise=True,
    )
    async def generate_structured(
        self,
        system_prompt: str,
        messages: list[dict],
        request_id: str | None = None,
    ) -> GenerationResult:
        """Execute LLM call for structured output with generation result schema."""
        full_messages = [{"role": "system", "content": system_prompt}] + messages

        schema = GenerationResult.model_json_schema()

        # Check if strict json_schema is supported by the model
        strict = self._is_strict_supported()

        logger.debug("Calling LLM for structured output", model=self.model_name, strict=strict)

        # Track LLM latency
        llm_start_time = time.time()

        # Circuit breaker: track failures and block after threshold
        from app.rag.generator.litellm_generator import CircuitBreakerError, _circuit_breaker_state

        cb_key = f"llm:{self.model_name}"
        state = _circuit_breaker_state.setdefault(cb_key, {
            "failures": 0,
            "open": False,
            "last_failure": 0,
        })

        # Check if circuit is open
        if state["open"]:
            now = time.time()
            if now - state["last_failure"] > 300:  # 5 minute recovery
                state["open"] = False
                state["failures"] = 0
            else:
                raise CircuitBreakerError(
                    f"Circuit breaker open for {cb_key}. "
                    f"LLM service appears unavailable. "
                    f"Retry after 300s."
                )

        # Build metadata with request ID for correlation
        metadata: list[tuple[str, str]] = []
        if self.request_id or request_id:
            metadata.append(("X-Request-ID", self.request_id or request_id))

        try:
            response = await litellm.acompletion(
                model=self.model_name,
                messages=full_messages,
                temperature=self.temperature,
                max_tokens=int(getattr(settings, "LLM_MAX_TOKENS", 1024)),
                response_format={
                    "type": "json_schema",
                    "json_schema": {
                        "name": "GenerationResult",
                        "schema": schema,
                        "strict": strict,
                    },
                },
                api_key=settings.OPENAI_API_KEY.get_secret_value(),
                metadata=metadata,
            )

            response_content = response.choices[0].message.content

            if not response_content:
                raise ValueError("LLM returned empty content.")

            # Extract token usage from litellm response
            usage = getattr(response, 'usage', None)
            prompt_tokens = usage.prompt_tokens if usage else 0
            completion_tokens = usage.completion_tokens if usage else 0
            total_tokens = usage.total_tokens if usage else 0

            data = json.loads(response_content)
            result = GenerationResult(**data)

            # Populate token usage
            result.prompt_tokens = prompt_tokens
            result.completion_tokens = completion_tokens
            result.total_tokens = total_tokens

            # Record token usage metrics
            TOKEN_USAGE_TOTAL.labels(model_name=self.model_name, token_type="input").inc(prompt_tokens)
            TOKEN_USAGE_TOTAL.labels(model_name=self.model_name, token_type="output").inc(completion_tokens)

            logger.info(
                "LLM generation successful",
                citations=len(result.citations),
                insufficient=result.insufficient_information,
                model=self.model_name,
            )
            return result

        except litellm.exceptions.RateLimitError as e:
            logger.error("LLM rate limit exceeded", error=str(e))
            state["failures"] += 1
            state["last_failure"] = time.time()
            if state["failures"] >= 5:
                state["open"] = True
            raise LLMRateLimitError(model=self.model_name) from e
        except litellm.exceptions.ServiceUnavailableError as e:
            logger.error("LLM service unavailable", error=str(e))
            state["failures"] += 1
            state["last_failure"] = time.time()
            if state["failures"] >= 5:
                state["open"] = True
            raise LLMError(message="LLM service unavailable", model=self.model_name, retryable=True, details={"error": str(e)}) from e
        except litellm.exceptions.TimeoutError as e:
            logger.error("LLM request timed out", error=str(e))
            state["failures"] += 1
            state["last_failure"] = time.time()
            if state["failures"] >= 5:
                state["open"] = True
            raise LLMTimeoutError(model=self.model_name, timeout_seconds=int(getattr(settings, "LLM_MAX_TOKENS", 1024))) from e
        except litellm.exceptions.AuthenticationError as e:
            logger.error("LLM authentication failed", error=str(e))
            state["failures"] += 1
            state["last_failure"] = time.time()
            if state["failures"] >= 5:
                state["open"] = True
            raise LLMError(message="LLM authentication failed", model=self.model_name, retryable=False, details={"error": str(e)}) from e
        except json.JSONDecodeError as e:
            logger.error("LLM returned invalid JSON", error=str(e))
            state["failures"] += 1
            state["last_failure"] = time.time()
            if state["failures"] >= 5:
                state["open"] = True
            raise LLMError(message="LLM returned invalid response format", model=self.model_name, details={"error": str(e)}) from e
        except Exception as e:
            logger.error("LLM Generation failed", error=str(e))
            state["failures"] += 1
            state["last_failure"] = time.time()
            if state["failures"] >= 5:
                state["open"] = True
            raise LLMError(message="LLM generation failed", model=self.model_name, details={"error": str(e)}) from e

        finally:
            # Record LLM latency regardless of success/failure
            latency = time.time() - llm_start_time
            LLM_LATENCY.labels(model_name=self.model_name, operation="generate").observe(latency)
