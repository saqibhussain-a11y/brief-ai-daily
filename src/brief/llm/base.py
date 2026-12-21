"""LLM client interface and JSON extraction helpers."""
from __future__ import annotations

import json
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any


class LLMError(RuntimeError):
    """Provider call failed or returned unusable output."""


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    calls: int = 0

    def add(self, inp: int | None, out: int | None) -> None:
        self.input_tokens += inp or 0
        self.output_tokens += out or 0
        self.calls += 1


def extract_json(text: str) -> dict[str, Any]:
    """Parse a JSON object from model text, tolerating code fences and surrounding prose."""
    text = text.strip()
    fence = re.match(r"^```(?:json)?\s*(.*?)\s*```$", text, flags=re.S)
    if fence:
        text = fence.group(1)
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start < 0 or end <= start:
            raise
        data = json.loads(text[start : end + 1])
    if not isinstance(data, dict):
        raise ValueError("expected a JSON object at top level")
    return data


class LLMClient(ABC):
    provider: str = ""

    def __init__(self, model: str) -> None:
        self.model = model
        self.usage = Usage()

    @abstractmethod
    def complete_text(self, system: str, user: str) -> str:
        """Single-turn completion returning raw text. Must record token usage in self.usage."""

    def complete_json(self, system: str, user: str) -> dict[str, Any]:
        """Single-turn completion parsed as a JSON object (raises ValueError on malformed output)."""
        return extract_json(self.complete_text(system, user))
