"""Configuration: config.yaml merged with environment variables."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]


@dataclass
class Config:
    window_hours: int
    user_agent: str
    http: dict[str, Any]
    limits: dict[str, int]
    llm: dict[str, Any]
    sources: dict[str, dict[str, dict[str, Any]]]
    filters: dict[str, Any]
    # environment
    llm_provider: str = ""
    llm_model: str = ""
    aws_region: str = ""
    groq_api_key: str = ""
    nvd_api_key: str = ""
    github_token: str = ""
    raw: dict[str, Any] = field(default_factory=dict)

    def enabled_sources(self, section: str) -> dict[str, dict[str, Any]]:
        return {k: v for k, v in self.sources.get(section, {}).items() if v.get("enabled", True)}


def load_config(path: Path | str | None = None) -> Config:
    """Load config.yaml (default: repo root) plus .env / process environment."""
    load_dotenv(ROOT / ".env")
    path = Path(path) if path else ROOT / "config.yaml"
    raw = yaml.safe_load(path.read_text())
    env = os.environ.get
    return Config(
        window_hours=int(raw.get("window_hours", 24)),
        user_agent=raw["user_agent"],
        http=raw.get("http", {}),
        limits=raw.get("limits", {}),
        llm=raw.get("llm", {}),
        sources=raw["sources"],
        filters=raw.get("filters", {}),
        llm_provider=(env("LLM_PROVIDER") or "").strip().lower(),
        llm_model=(env("LLM_MODEL") or "").strip(),
        aws_region=(env("AWS_REGION") or "").strip(),
        groq_api_key=(env("GROQ_API_KEY") or "").strip(),
        nvd_api_key=(env("NVD_API_KEY") or "").strip(),
        github_token=(env("GITHUB_TOKEN") or "").strip(),
        raw=raw,
    )
