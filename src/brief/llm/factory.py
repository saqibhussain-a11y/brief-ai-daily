"""Choose the LLM client from LLM_PROVIDER."""
from __future__ import annotations

from ..config import Config
from .base import LLMClient, LLMError


def get_client(cfg: Config) -> LLMClient:
    provider, model = cfg.llm_provider, cfg.llm_model
    if not provider:
        raise LLMError("LLM_PROVIDER is not set (use 'bedrock' or 'groq'), or run with --no-llm")
    if not model:
        raise LLMError("LLM_MODEL is not set: model IDs are never hardcoded, set it in .env / secrets")
    max_tokens = int(cfg.llm.get("max_tokens", 16000))
    if provider == "bedrock":
        from .bedrock import BedrockClient

        return BedrockClient(model, cfg.aws_region, max_tokens)
    if provider == "groq":
        if not cfg.groq_api_key:
            raise LLMError("GROQ_API_KEY is not set")
        from .groq_client import GroqClient

        return GroqClient(model, cfg.groq_api_key, max_tokens)
    raise LLMError(f"Unknown LLM_PROVIDER '{provider}' (expected bedrock or groq)")
