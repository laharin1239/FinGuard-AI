from __future__ import annotations

import json
from typing import Any

import httpx

from finguard.config import Settings


class ModelClient:
    """Minimal OpenAI-compatible chat client (Ollama also exposes this API)."""

    def __init__(self, settings: Settings):
        self.settings = settings

    def complete(self, system: str, user: str) -> str:
        headers = {"Authorization": f"Bearer {self.settings.api_key}"} if self.settings.api_key else {}
        base_url = self.settings.base_url.rstrip("/")
        response = httpx.post(
            f"{base_url}/chat/completions",
            headers=headers,
            json={
                "model": self.settings.model,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                "temperature": 0,
            },
            timeout=self.settings.timeout_seconds,
        )
        response.raise_for_status()
        payload: dict[str, Any] = response.json()
        try:
            content = payload["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as error:
            raise ValueError("Model response is missing choices[0].message.content.") from error
        if not isinstance(content, str) or not content.strip():
            raise ValueError("Model returned an empty response.")
        return content

    def complete_json(self, system: str, user: str) -> dict[str, Any]:
        content = self.complete(system, user)
        if content.startswith("```"):
            content = content.strip("`").removeprefix("json").strip()
        result = json.loads(content)
        if not isinstance(result, dict):
            raise ValueError("Model response must be a JSON object.")
        return result

