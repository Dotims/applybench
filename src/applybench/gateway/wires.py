"""The protocols that models are reached in.

Chat completions is the one they share. The tools that a vendor trains its models on exist only in
the protocol of that vendor, so three of them have one more.
"""

from __future__ import annotations

import json
from abc import ABC, abstractmethod
from collections.abc import Iterable, Iterator, Mapping, Sequence
from typing import ClassVar

from pydantic import JsonValue

from applybench.gateway.prices import Usage
from applybench.gateway.providers import ModelRef, Provider
from applybench.gateway.recording import Json


class NotPassedOnError(Exception):
    """The request holds something that nobody can put an upper price on."""


class NoSettingError(Exception):
    """The model was given a setting that this protocol does not have."""


def _objects(value: JsonValue) -> list[Json]:
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def _object(value: JsonValue) -> Json:
    return value if isinstance(value, dict) else {}


def _told(usage: Mapping[str, JsonValue], *names: str) -> int | None:
    """A number of tokens, or nothing when it is missing or cannot be one."""
    found: JsonValue = dict(usage)
    for name in names:
        found = _object(found).get(name)
    if isinstance(found, bool) or not isinstance(found, int | float):
        return None
    return int(found) if found >= 0 and found == int(found) else None


def _count(usage: Mapping[str, JsonValue], *names: str) -> int:
    return _told(usage, *names) or 0


def _written(read: int, parts: Sequence[int | None], total: int | None) -> int | None:
    """Tokens of an answer. Reasoning that is left out of the parts still shows in the total."""
    whole = [total - read] if total is not None and total >= read else []
    return max((it for it in (*parts, *whole) if it is not None), default=None)


def _shown(value: JsonValue) -> str:
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)


def _words(content: JsonValue) -> str:
    """Of a picture only its place is kept, or a trace would be many times larger."""
    if isinstance(content, list):
        return "\n".join(str(part.get("text", "[picture]")) for part in _objects(content))
    return (
        "" if content is None else _words([content]) if isinstance(content, dict) else str(content)
    )


def _call(number: JsonValue, name: JsonValue, arguments: JsonValue) -> Json:
    function: Json = {"name": str(name), "arguments": _shown(arguments)}
    return {"tool_calls": [{"id": str(number), "function": function}]}


def _joined(parts: Iterable[Json]) -> Json:
    """One message of the model out of its parts."""
    texts: dict[str, list[str]] = {}
    calls: list[JsonValue] = []
    for part in parts:
        for name, value in part.items():
            if isinstance(value, list):
                calls += value
            elif value:
                texts.setdefault(name, []).append(str(value))
    return {
        "role": "assistant",
        **{name: "\n".join(said) for name, said in texts.items()},
        **({"tool_calls": calls} if calls else {}),
    }


def _kinds(part: JsonValue) -> Iterator[str]:
    """What a prompt is made of. What a tool was called with is no part of it."""
    if isinstance(part, list):
        for item in part:
            yield from _kinds(item)
    elif isinstance(part, dict):
        if isinstance(kind := part.get("type"), str):
            yield kind
        for name in ("content", "output", "result", "summary"):
            yield from _kinds(part.get(name))


class Wire(ABC):
    """One protocol. The gateway knows nothing else about the differences between them."""

    # Where it is found, under the address of the vendor and under that of the gateway.
    path: ClassVar[str]
    # Nothing else travels on: a faster tier or a second answer would cost extra.
    passed_on: ClassVar[frozenset[str]]
    # Where the prompt is, and what it may be made of. A file has no size that a request shows.
    prompt: ClassVar[tuple[str, ...]]
    parts: ClassVar[frozenset[str]]
    # Tools that the agent runs by itself. A search by the vendor has a price of its own.
    tools: ClassVar[tuple[str, ...]] = ("function",)
    # Vendors wrap messages and tools in text of their own that the request does not show.
    hidden_tokens: ClassVar[int] = 2_000
    # The names of settings, and where they go in a request.
    settings: ClassVar[Mapping[str, tuple[str, ...]]]

    def headers(self, key: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {key}"}

    def conversation(self, request: Json) -> tuple[list[JsonValue], Json]:
        """The part that gets longer with every call, and the rest."""
        told = request.get(self.prompt[-1])
        around = {name: value for name, value in request.items() if name != self.prompt[-1]}
        return (told if isinstance(told, list) else [told]), around

    def request(self, body: Json, model: ModelRef, provider: Provider, longest: int) -> Json:
        """What goes to the vendor. The settings in the name of the model win over the agent's."""
        for name in self.prompt:
            for kind in _kinds(body.get(name)):
                if kind not in self.parts:
                    raise NotPassedOnError(f"this gateway passes on no part of the kind {kind!r}")
        for tool in _objects(body.get("tools")):
            kind = str(tool.get("type", "function"))
            if not kind.startswith(self.tools):
                raise NotPassedOnError(f"this gateway passes on no tool of the kind {kind!r}")
        request = {name: value for name, value in body.items() if name in self.passed_on}
        for name, value in model.asks().items():
            if name not in self.settings:
                raise NoSettingError(f"requests to {self.path} have no setting {name}")
            _put(request, self.settings[name], value)
        self.finish(request, provider, longest)
        return {**request, "model": model.model}

    @abstractmethod
    def finish(self, request: Json, provider: Provider, longest: int) -> None:
        """Sets the limit of the answer and whatever the agent has no say in."""

    @abstractmethod
    def longest(self, request: Json) -> int | None:
        """The limit of the answer that a request asks for."""

    @abstractmethod
    def usage(self, answer: Json) -> Usage | None:
        """Nothing when the vendor did not say, which must not pass for a free call."""

    @abstractmethod
    def asked(self, request: Json) -> list[Json]:
        """The conversation in the words of chat completions, for whoever reads the trace."""

    @abstractmethod
    def answered(self, answer: Json) -> list[Json]:
        """The same for the answer: the messages of the model, and why each of them ended."""


def _put(request: Json, where: Sequence[str], value: JsonValue) -> None:
    *groups, name = where
    for group in groups:
        inner = dict(_object(request.get(group)))
        request[group] = inner
        request = inner
    request[name] = value


class ChatWire(Wire):
    path = "chat/completions"
    passed_on = frozenset(
        {
            "messages", "tools", "tool_choice", "parallel_tool_calls", "response_format",
            "temperature", "top_p", "seed", "stop", "reasoning_effort",
            "frequency_penalty", "presence_penalty",
        }
    )  # fmt: skip
    prompt = ("messages",)
    parts = frozenset({"text", "image_url", "refusal"})
    settings: ClassVar = {
        name: (name,) for name in ("reasoning_effort", "temperature", "top_p", "seed")
    }
    _limits = ("max_completion_tokens", "max_tokens")

    def finish(self, request: Json, provider: Provider, longest: int) -> None:
        request[provider.limit] = longest

    def longest(self, request: Json) -> int | None:
        limits = [request.get(name) for name in self._limits]
        return min((it for it in limits if isinstance(it, int) and it > 0), default=None)

    def usage(self, answer: Json) -> Usage | None:
        usage = _object(answer.get("usage"))
        read = _told(usage, "prompt_tokens")
        if read is None:
            return None
        parts, total = [_told(usage, "completion_tokens")], _told(usage, "total_tokens")
        if (wrote := _written(read, parts, total)) is None:
            return None
        cached = min(read, _count(usage, "prompt_tokens_details", "cached_tokens"))
        written = _count(usage, "prompt_tokens_details", "cache_write_tokens")
        return Usage(
            input_tokens=read,
            cached_tokens=cached,
            cache_write_tokens=min(read - cached, written),
            output_tokens=wrote,
            reasoning_tokens=_count(usage, "completion_tokens_details", "reasoning_tokens"),
        )

    def asked(self, request: Json) -> list[Json]:
        return _objects(request.get("messages"))

    def answered(self, answer: Json) -> list[Json]:
        return _objects(answer.get("choices"))


class AnthropicWire(Wire):
    """https://platform.claude.com/docs/en/api/messages"""

    path = "messages"
    passed_on = frozenset(
        {
            "messages", "system", "tools", "tool_choice", "thinking", "output_config",
            "stop_sequences",
        }
    )  # fmt: skip
    prompt = ("system", "messages")
    parts = frozenset({"text", "image", "tool_use", "tool_result", "thinking", "redacted_thinking"})
    tools = ("function", "custom", "computer_", "browser_")
    # A set of computer tools comes with several thousand tokens of instructions.
    hidden_tokens = 10_000
    settings: ClassVar = {"reasoning_effort": ("output_config", "effort")}

    def headers(self, key: str) -> dict[str, str]:
        return {"x-api-key": key, "anthropic-version": "2026-10-21"}

    def finish(self, request: Json, provider: Provider, longest: int) -> None:
        for name in ("system", "messages", "tools"):
            if name in request:
                request[name] = _short_lived(request[name])
        request["max_tokens"] = longest

    def longest(self, request: Json) -> int | None:
        return _count(request, "max_tokens") or None

    def usage(self, answer: Json) -> Usage | None:
        usage = _object(answer.get("usage"))
        read, wrote = _told(usage, "input_tokens"), _told(usage, "output_tokens")
        if read is None or wrote is None:
            return None
        cached = _count(usage, "cache_read_input_tokens")
        written = _count(usage, "cache_creation_input_tokens")
        return Usage(
            # The vendor leaves what has to do with its cache out of the input.
            input_tokens=read + cached + written,
            cached_tokens=cached,
            cache_write_tokens=written,
            output_tokens=wrote,
            reasoning_tokens=_count(usage, "output_tokens_details", "thinking_tokens"),
        )

    def asked(self, request: Json) -> list[Json]:
        told: list[Json] = []
        if system := _words(request.get("system")):
            told.append({"role": "system", "content": system})
        for message in _objects(request.get("messages")):
            content = message.get("content")
            blocks = _objects(content)
            if message.get("role") == "assistant":
                told.append(_joined(map(self._part, blocks)) if blocks else message)
                continue
            for block in blocks:
                if block.get("type") == "tool_result":
                    number, said = str(block.get("tool_use_id")), _words(block.get("content"))
                    told.append({"role": "tool", "tool_call_id": number, "content": said})
            rest: list[JsonValue] = [it for it in blocks if it.get("type") != "tool_result"]
            if rest or not blocks:
                told.append({"role": "user", "content": _words(rest or content)})
        return told

    def answered(self, answer: Json) -> list[Json]:
        said = _joined(map(self._part, _objects(answer.get("content"))))
        return [{"message": said, "finish_reason": answer.get("stop_reason")}]

    @staticmethod
    def _part(block: Json) -> Json:
        match block.get("type"):
            case "text":
                return {"content": block.get("text")}
            case "thinking":
                return {"reasoning": block.get("thinking")}
            case "tool_use":
                return _call(block.get("id"), block.get("name"), block.get("input"))
        return {}


def _short_lived(part: JsonValue) -> JsonValue:
    """A mark for the cache can ask for an hour, which costs more than the table says."""
    if isinstance(part, list):
        return [_short_lived(item) for item in part]
    if isinstance(part, dict):
        return {
            name: {"type": "ephemeral"} if name == "cache_control" and value
            else value if name == "input" else _short_lived(value)
            for name, value in part.items()
        }  # fmt: skip
    return part


class OpenAIWire(Wire):
    """https://developers.openai.com/api/docs/api-reference/responses/create"""

    path = "responses"
    passed_on = frozenset(
        {
            "input", "instructions", "tools", "tool_choice", "parallel_tool_calls", "text",
            "reasoning", "temperature", "top_p", "truncation",
        }
    )  # fmt: skip
    prompt = ("input",)
    parts = frozenset(
        {
            "message", "input_text", "output_text", "refusal", "input_image", "reasoning",
            "summary_text", "reasoning_text", "function_call", "function_call_output",
            "computer_call", "computer_call_output", "computer_screenshot",
        }
    )  # fmt: skip
    tools = ("function", "computer")
    hidden_tokens = 10_000
    settings: ClassVar = {
        "reasoning_effort": ("reasoning", "effort"),
        "temperature": ("temperature",),
        "top_p": ("top_p",),
    }

    def finish(self, request: Json, provider: Provider, longest: int) -> None:
        thinks = _object(request.get("reasoning"))
        request["reasoning"] = {
            name: thinks[name] for name in ("effort", "summary") if name in thinks
        }
        request["max_output_tokens"] = longest
        # What the vendor remembers would be paid for without being in the request.
        request["store"] = False
        request["include"] = ["reasoning.encrypted_content"]

    def longest(self, request: Json) -> int | None:
        return _count(request, "max_output_tokens") or None

    def usage(self, answer: Json) -> Usage | None:
        usage = _object(answer.get("usage"))
        read = _told(usage, "input_tokens")
        if read is None:
            return None
        parts, total = [_told(usage, "output_tokens")], _told(usage, "total_tokens")
        if (wrote := _written(read, parts, total)) is None:
            return None
        cached = min(read, _count(usage, "input_tokens_details", "cached_tokens"))
        written = _count(usage, "input_tokens_details", "cache_write_tokens")
        return Usage(
            input_tokens=read,
            cached_tokens=cached,
            cache_write_tokens=min(read - cached, written),
            output_tokens=wrote,
            reasoning_tokens=_count(usage, "output_tokens_details", "reasoning_tokens"),
        )

    def asked(self, request: Json) -> list[Json]:
        told: list[Json] = []
        if system := _words(request.get("instructions")):
            told.append({"role": "system", "content": system})
        given = request.get("input")
        if isinstance(given, str):
            told.append({"role": "user", "content": given})
        for item in _objects(given):
            if str(item.get("type")).endswith("_output"):
                number, said = str(item.get("call_id")), _words(item.get("output"))
                told.append({"role": "tool", "tool_call_id": number, "content": said})
            elif item.get("role") in ("user", "system", "developer"):
                told.append({"role": item["role"], "content": _words(item.get("content"))})
            else:
                told.append(_joined([self._part(item)]))
        return told

    def answered(self, answer: Json) -> list[Json]:
        said = _joined(map(self._part, _objects(answer.get("output"))))
        why = _object(answer.get("incomplete_details")).get("reason") or answer.get("status")
        return [{"message": said, "finish_reason": why}]

    @staticmethod
    def _part(item: Json) -> Json:
        match item.get("type"):
            case "reasoning":
                return {"reasoning": _words(item.get("summary"))}
            case "function_call":
                return _call(item.get("call_id"), item.get("name"), item.get("arguments"))
            case "computer_call":
                steps = item.get("actions") or [item.get("action")]
                return _call(item.get("call_id"), "computer", steps)
        return {"content": _words(item.get("content"))}


class GoogleWire(Wire):
    """https://ai.google.dev/gemini-api/docs/interactions"""

    path = "interactions"
    passed_on = frozenset({"input", "system_instruction", "tools", "generation_config"})
    prompt = ("input",)
    parts = frozenset(
        {
            "text", "image", "user_input", "model_output", "thought", "function_call",
            "function_result",
        }
    )  # fmt: skip
    tools = ("function", "computer_use")
    hidden_tokens = 10_000
    settings: ClassVar = {
        "reasoning_effort": ("generation_config", "thinking_level"),
        "temperature": ("generation_config", "temperature"),
        "top_p": ("generation_config", "top_p"),
        "seed": ("generation_config", "seed"),
    }
    _allowed = (
        "thinking_level", "thinking_summaries", "stop_sequences", "tool_choice",
        "temperature", "top_p", "seed",
    )  # fmt: skip

    def headers(self, key: str) -> dict[str, str]:
        return {"x-goog-api-key": key}

    def finish(self, request: Json, provider: Provider, longest: int) -> None:
        asked = _object(request.get("generation_config"))
        request["generation_config"] = {
            **{name: asked[name] for name in self._allowed if name in asked},
            "max_output_tokens": longest,
        }
        request["store"] = False

    def longest(self, request: Json) -> int | None:
        return _count(request, "generation_config", "max_output_tokens") or None

    def usage(self, answer: Json) -> Usage | None:
        usage = _object(answer.get("usage"))
        prompt = _told(usage, "total_input_tokens")
        if prompt is None:
            return None
        read = prompt + _count(usage, "total_tool_use_tokens")
        thought = _told(usage, "total_thought_tokens")
        # Whether thoughts are part of the output is not written down. The total has them.
        parts = [_told(usage, "total_output_tokens"), thought]
        if (wrote := _written(read, parts, _told(usage, "total_tokens"))) is None:
            return None
        return Usage(
            input_tokens=read,
            cached_tokens=min(read, _count(usage, "total_cached_tokens")),
            output_tokens=wrote,
            reasoning_tokens=thought or 0,
        )

    def asked(self, request: Json) -> list[Json]:
        told: list[Json] = []
        if system := _words(request.get("system_instruction")):
            told.append({"role": "system", "content": system})
        given = request.get("input")
        if isinstance(given, str):
            told.append({"role": "user", "content": given})
        for step in _objects(given):
            match step.get("type"):
                case "function_result":
                    number, said = str(step.get("call_id")), _words(step.get("result"))
                    told.append({"role": "tool", "tool_call_id": number, "content": said})
                case "user_input":
                    told.append({"role": "user", "content": _words(step.get("content"))})
                case _:
                    told.append(_joined([self._part(step)]))
        return told

    def answered(self, answer: Json) -> list[Json]:
        said = _joined(map(self._part, _objects(answer.get("steps"))))
        return [{"message": said, "finish_reason": answer.get("status")}]

    @staticmethod
    def _part(step: Json) -> Json:
        match step.get("type"):
            case "thought":
                return {"reasoning": _words(step.get("summary"))}
            case "function_call":
                return _call(step.get("id"), step.get("name"), step.get("arguments"))
        return {"content": _words(step.get("content"))}


CHAT = ChatWire()
WIRES: Mapping[str, Wire] = {
    wire.path: wire for wire in (CHAT, AnthropicWire(), OpenAIWire(), GoogleWire())
}
