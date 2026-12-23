"""Where models are reached. Every one of these speaks the chat completions protocol of OpenAI."""

from __future__ import annotations

import os
from typing import NamedTuple

from applybench.gateway.prices import Strict


class Provider(Strict):
    base_url: str
    # Name of the environment variable with the key. The key itself is never stored or logged.
    key_env: str = ""
    # What the longest answer is called. A provider that ignores the name would break the cap.
    limit: str = "max_tokens"

    @property
    def paid(self) -> bool:
        return bool(self.key_env)


PROVIDERS = {
    "ollama": Provider(
        base_url=os.environ.get("APPLYBENCH_OLLAMA_URL", "http://127.0.0.1:11434/v1")
    ),
    "anthropic": Provider(base_url="https://api.anthropic.com/v1", key_env="ANTHROPIC_API_KEY"),
    "openai": Provider(
        base_url="https://api.openai.com/v1",
        key_env="OPENAI_API_KEY",
        limit="max_completion_tokens",
    ),
    "google": Provider(
        base_url="https://generativelanguage.googleapis.com/v1beta/openai",
        key_env="GEMINI_API_KEY",
    ),
    "together": Provider(base_url="https://api.together.xyz/v1", key_env="TOGETHER_API_KEY"),
}


class ModelRef(NamedTuple):
    """A model as it is named on the command line, such as `ollama/llama3.2:3b`."""

    provider: str
    model: str

    def __str__(self) -> str:
        return f"{self.provider}/{self.model}"


def model_ref(text: str) -> ModelRef:
    provider, _, model = text.partition("/")
    if provider not in PROVIDERS or not model:
        known = ", ".join(PROVIDERS)
        raise ValueError(f"{text!r} is not provider/model with a provider out of: {known}")
    return ModelRef(provider, model)
