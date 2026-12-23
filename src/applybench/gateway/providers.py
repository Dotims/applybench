"""Where models are reached. Every one of these speaks the chat completions protocol of OpenAI,
and three have a protocol of their own next to it."""

from __future__ import annotations

import json
import os
import re
from typing import NamedTuple

from pydantic import JsonValue

from applybench.gateway.prices import Strict

# What may follow the name of a model, as in `ollama/qwen3.5:2b+reasoning_effort=none`.
SETTINGS = frozenset({"reasoning_effort", "temperature", "top_p", "seed"})
_SETTING = re.compile(r"\+([a-z_]+)=([\w.-]+)$")


class Provider(Strict):
    base_url: str
    # Name of the environment variable with the key. The key itself is never stored or logged.
    key_env: str = ""
    # What the longest answer is called. A provider that ignores the name would break the cap.
    limit: str = "max_tokens"
    # The protocol of the vendor itself, by its path, and its address where that is another one.
    native: str = ""
    native_url: str = ""

    @property
    def paid(self) -> bool:
        return bool(self.key_env)

    def address(self, path: str) -> str:
        """Where requests in the protocol with this path go. Nothing if it is not spoken there."""
        if path == "chat/completions":
            return f"{self.base_url}/{path}"
        return f"{self.native_url or self.base_url}/{path}" if path == self.native else ""


PROVIDERS = {
    "ollama": Provider(
        base_url=os.environ.get("APPLYBENCH_OLLAMA_URL", "http://127.0.0.1:11434/v1")
    ),
    "anthropic": Provider(
        base_url="https://api.anthropic.com/v1", key_env="ANTHROPIC_API_KEY", native="messages"
    ),
    "openai": Provider(
        base_url="https://api.openai.com/v1",
        key_env="OPENAI_API_KEY",
        limit="max_completion_tokens",
        native="responses",
    ),
    "google": Provider(
        base_url="https://generativelanguage.googleapis.com/v1beta/openai",
        key_env="GEMINI_API_KEY",
        native="interactions",
        native_url="https://generativelanguage.googleapis.com/v1beta",
    ),
    "together": Provider(base_url="https://api.together.xyz/v1", key_env="TOGETHER_API_KEY"),
}


class ModelRef(NamedTuple):
    """A model as it is named on the command line, such as `ollama/llama3.2:3b`.

    Its settings are part of the name, because the same model with others is another contestant.
    """

    provider: str
    model: str
    settings: tuple[tuple[str, str], ...] = ()

    @property
    def priced(self) -> str:
        """The name in the price table."""
        return f"{self.provider}/{self.model}"

    def __str__(self) -> str:
        return self.priced + "".join(f"+{name}={value}" for name, value in self.settings)

    def asks(self) -> dict[str, JsonValue]:
        """The settings as they go into a request."""
        return {name: _value(text) for name, text in self.settings}


def _value(text: str) -> JsonValue:
    try:
        number: JsonValue = json.loads(text)
    except ValueError:
        return text
    return number


def model_ref(text: str) -> ModelRef:
    settings: list[tuple[str, str]] = []
    name = text
    while found := _SETTING.search(name):
        settings.insert(0, (found[1], found[2]))
        name = name[: found.start()]
    for setting, _ in settings:
        if setting not in SETTINGS:
            known = ", ".join(sorted(SETTINGS))
            raise ValueError(f"unknown setting {setting!r}, choose from: {known}")
    provider, _, model = name.partition("/")
    if provider not in PROVIDERS or not model:
        known = ", ".join(PROVIDERS)
        raise ValueError(f"{text!r} is not provider/model with a provider out of: {known}")
    return ModelRef(provider, model, tuple(settings))
