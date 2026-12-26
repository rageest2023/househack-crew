"""Provider-neutral LLM setup. This is the only file that knows providers exist."""

from __future__ import annotations

import json
import os
import re
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from .settings import SettingsError

M = TypeVar("M", bound=BaseModel)

KEY_FOR = {
    "anthropic": ("ANTHROPIC_API_KEY",),
    "openai": ("OPENAI_API_KEY",),
    "gemini": ("GEMINI_API_KEY", "GOOGLE_API_KEY"),
    "openrouter": ("OPENROUTER_API_KEY",),
    "deepseek": ("DEEPSEEK_API_KEY",),
}


class LLMOutputError(Exception):
    """The model replied, but not with usable JSON."""


def model_name(role: str | None = None) -> str:
    name = (role and os.getenv(f"LLM_MODEL_{role.upper()}")) or os.getenv("LLM_MODEL") or ""
    if "/" not in name:
        raise SettingsError(
            "Set LLM_MODEL in .env as provider/model-id, for example anthropic/claude-sonnet-5-6, "
            "openai/gpt-6-luna, gemini/gemini-3.8-flash or ollama/llama3.1:8b"
        )
    return name.strip()


def build_llm(role: str | None = None):
    from crewai import LLM

    name = model_name(role)
    provider, model = name.split("/", 1)
    base_url = os.getenv("LLM_BASE_URL") or None

    if provider == "custom":
        if not base_url:
            raise SettingsError("LLM_MODEL=custom/... also needs LLM_BASE_URL")
        return LLM(
            model=f"openai/{model}",
            custom_openai=True,
            base_url=base_url,
            api_key=os.getenv("LLM_API_KEY") or "not-needed",
        )

    keys = KEY_FOR.get(provider)
    if keys and not any(os.getenv(k) for k in keys):
        raise SettingsError(f"{name} needs {' or '.join(keys)} in .env")

    options: dict = {}
    if provider == "anthropic":
        # Claude requires max_tokens. CrewAI's default is so high that the SDK insists on streaming.
        options["max_tokens"] = 16_000
    if provider == "ollama" and base_url:
        options["base_url"] = base_url
    # No temperature: several current models reject it.
    try:
        return LLM(model=name, **options)
    except ImportError as e:
        raise SettingsError(
            f"CrewAI could not load {name}. Providers without built-in support need: "
            f"pip install 'househack-crew[litellm]'\nDetails: {str(e).splitlines()[0]}"
        ) from e


def parse_json(text: str, schema: type[M]) -> M:
    """Read JSON from a reply, allowing for code fences, reasoning tags and chatter around it."""
    text = re.sub(r"<think>.*?</think>", "", str(text), flags=re.S)
    decoder = json.JSONDecoder()
    problem = "no JSON object found"
    pos = text.find("{")
    while pos != -1:
        try:
            data, end = decoder.raw_decode(text, pos)
        except json.JSONDecodeError as e:
            problem = f"invalid JSON: {e.msg}"
            pos = text.find("{", pos + 1)
            continue
        try:
            if isinstance(data, dict) and set(data) & set(schema.model_fields):
                return schema.model_validate(data)
            problem = f"JSON is missing {', '.join(schema.model_fields)}"
        except ValidationError as e:
            first = e.errors()[0]
            problem = f"{'.'.join(map(str, first['loc']))}: {first['msg']}"
        pos = text.find("{", end)
    raise LLMOutputError(problem)
