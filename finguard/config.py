from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    provider: str = "ollama"
    model: str = "qwen2.5:3b"
    base_url: str = "http://localhost:11434/v1"
    api_key: str = ""
    timeout_seconds: float = 15.0
    max_rows: int = 100

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            provider=os.getenv("FINGUARD_PROVIDER", "ollama").lower(),
            model=os.getenv("FINGUARD_MODEL", "qwen2.5:3b"),
            base_url=os.getenv("FINGUARD_BASE_URL", "http://localhost:11434/v1").rstrip("/"),
            api_key=os.getenv("FINGUARD_API_KEY", ""),
            timeout_seconds=float(os.getenv("FINGUARD_TIMEOUT_SECONDS", "15")),
            max_rows=min(max(int(os.getenv("FINGUARD_MAX_ROWS", "100")), 1), 500),
        )

