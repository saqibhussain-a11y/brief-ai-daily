"""Groq chat-completions client with rate-limit aware retries."""
from __future__ import annotations

import logging
import time

from .base import LLMClient, LLMError

log = logging.getLogger(__name__)


class GroqClient(LLMClient):
    provider = "groq"

    def __init__(self, model: str, api_key: str, max_tokens: int = 16000, max_retries: int = 4) -> None:
        super().__init__(model)
        from groq import Groq

        self.max_tokens = max_tokens
        self.max_retries = max_retries
        self._client = Groq(api_key=api_key, max_retries=0)

    def complete_text(self, system: str, user: str) -> str:
        from groq import APIStatusError, RateLimitError

        for attempt in range(1, self.max_retries + 1):
            try:
                resp = self._client.chat.completions.create(
                    model=self.model, temperature=0.2, max_tokens=self.max_tokens,
                    response_format={"type": "json_object"},
                    messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
                )
                usage = resp.usage
                self.usage.add(getattr(usage, "prompt_tokens", 0), getattr(usage, "completion_tokens", 0))
                return resp.choices[0].message.content or ""
            except RateLimitError as exc:
                retry_after = float(getattr(exc.response, "headers", {}).get("retry-after", 15 * attempt))
                log.warning("Groq rate limit (attempt %d/%d); sleeping %.0fs", attempt, self.max_retries, retry_after)
                time.sleep(min(retry_after, 90))
            except APIStatusError as exc:
                if exc.status_code >= 500 and attempt < self.max_retries:
                    time.sleep(2**attempt)
                    continue
                raise LLMError(f"Groq call failed: {exc}") from exc
        raise LLMError("Groq rate limit not cleared after retries")
