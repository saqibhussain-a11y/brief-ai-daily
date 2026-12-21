"""AWS Bedrock via the Converse API (model-agnostic)."""
from __future__ import annotations

from .base import LLMClient, LLMError


class BedrockClient(LLMClient):
    provider = "bedrock"

    def __init__(self, model: str, region: str, max_tokens: int = 16000) -> None:
        super().__init__(model)
        import boto3
        from botocore.config import Config

        self.max_tokens = max_tokens
        self._client = boto3.client(
            "bedrock-runtime", region_name=region or None,
            config=Config(retries={"max_attempts": 6, "mode": "adaptive"}, read_timeout=300),
        )

    def complete_text(self, system: str, user: str) -> str:
        try:
            resp = self._client.converse(
                modelId=self.model,
                system=[{"text": system}],
                messages=[{"role": "user", "content": [{"text": user}]}],
                inferenceConfig={"maxTokens": self.max_tokens, "temperature": 0.2},
            )
        except Exception as exc:
            raise LLMError(f"Bedrock call failed: {exc}") from exc
        usage = resp.get("usage", {})
        self.usage.add(usage.get("inputTokens"), usage.get("outputTokens"))
        parts = resp["output"]["message"]["content"]
        return "".join(p.get("text", "") for p in parts)
