"""Thin async wrapper over any OpenAI-compatible endpoint (Groq, Together, vLLM, Ollama...)."""
from __future__ import annotations

import json
import re
from typing import Any

from openai import AsyncOpenAI, BadRequestError

from app.core.config import Settings, get_settings


class LLM:
    def __init__(self, settings: Settings | None = None):
        s = settings or get_settings()
        self.s = s
        self.client = AsyncOpenAI(base_url=s.llm_base_url, api_key=s.llm_api_key, timeout=60.0, max_retries=s.llm_max_retries)

    @staticmethod
    def _extra(model: str) -> dict[str, Any]:
        # gpt-oss models spend hidden reasoning tokens; keep it low for latency and to avoid truncated output
        return {"extra_body": {"reasoning_effort": "low"}} if "gpt-oss" in model else {}

    async def text(self, model: str, system: str, user: str, *, temperature: float = 0.2,
                   max_tokens: int = 1800) -> str:
        r = await self.client.chat.completions.create(
            model=model,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            temperature=temperature,
            max_tokens=max_tokens,
            **self._extra(model),
        )
        return (r.choices[0].message.content or "").strip()

    async def json(self, model: str, system: str, user: str, *, max_tokens: int = 1500) -> dict[str, Any]:
        """JSON-object mode with a tolerant parser; raises ValueError if no JSON can be recovered."""
        msgs = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        try:
            r = await self.client.chat.completions.create(
                model=model, messages=msgs, temperature=0, max_tokens=max_tokens,
                response_format={"type": "json_object"}, **self._extra(model),
            )
        except BadRequestError:  # provider-side JSON validation failed: retry once in plain mode
            r = await self.client.chat.completions.create(
                model=model, messages=msgs, temperature=0, max_tokens=max_tokens, **self._extra(model))
        raw = (r.choices[0].message.content or "").strip()
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            m = re.search(r"\{.*\}", raw, re.S)
            if not m:
                raise ValueError(f"LLM returned no JSON: {raw[:200]}")
            return json.loads(m.group(0))
