"""A run as OpenTelemetry spans: what the agent did, what its model said, what the form then held.

Names follow the conventions for generative AI. What they have no name for starts with
"applybench.".
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from contextlib import AbstractContextManager
from pathlib import Path
from typing import Any

from opentelemetry.exporter.otlp.json.file import FileSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import SpanLimits, TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import Span, SpanKind, Status, StatusCode, Tracer, use_span
from pydantic import JsonValue

from applybench import __version__
from applybench.gateway.proxy import Turn
from applybench.gateway.recording import Json
from applybench.report import EpisodeResult

SECOND = 1_000_000_000
# A form can report more changes than a span takes by default.
_LIMITS = SpanLimits(max_events=5000, max_attributes=200)
# Names the conventions give to providers, where they differ from ours.
_PROVIDERS = {"google": "gcp.gemini"}
# Providers disagree about where the thoughts of a model go.
_TEXTS = {"reasoning": "reasoning", "reasoning_content": "reasoning", "content": "text"}


class RunTrace:
    """Keeps the spans of one run in memory and writes them down once the run has a verdict."""

    def __init__(self, agent: str, task: str, attempt: int) -> None:
        self._kept = InMemorySpanExporter()
        resource = Resource({"service.name": "applybench", "service.version": __version__})
        provider = TracerProvider(resource=resource, span_limits=_LIMITS, shutdown_on_exit=False)
        provider.add_span_processor(SimpleSpanProcessor(self._kept))
        self.tracer: Tracer = provider.get_tracer("applybench", __version__)
        self._told: list[JsonValue] = []
        self._run = self.tracer.start_span(
            f"invoke_agent {agent}",
            attributes={
                "gen_ai.operation.name": "invoke_agent",
                "gen_ai.agent.name": agent,
                "applybench.task": task,
                "applybench.attempt": attempt,
            },
        )

    @property
    def run(self) -> Span:
        return self._run

    def running(self) -> AbstractContextManager[Span]:
        """Whatever is traced in here belongs to the run."""
        return use_span(self._run, record_exception=False, set_status_on_exception=False)

    def listen(self, turn: Turn) -> None:
        """Takes down a call to the model, as the gateway saw it."""
        provider, call, request, answer = turn
        began = call.started + call.waited
        with self.running():
            span = self.tracer.start_span(
                f"chat {request['model']}",
                kind=SpanKind.CLIENT,
                start_time=round(began * SECOND),
                attributes=self._asked(request) | _answered(answer),
            )
        usage = call.usage
        span.set_attributes(
            {
                "gen_ai.provider.name": _PROVIDERS.get(provider, provider),
                "gen_ai.usage.input_tokens": usage.input_tokens,
                "gen_ai.usage.output_tokens": usage.output_tokens,
                "gen_ai.usage.cache_read.input_tokens": usage.cached_tokens,
                "gen_ai.usage.cache_write.input_tokens": usage.cache_write_tokens,
                "gen_ai.usage.reasoning.output_tokens": usage.reasoning_tokens,
                "applybench.cost.usd": float(call.usd),
                "applybench.replayed": call.replayed,
            }
        )
        # A replay is quicker than the call was, so its spans are shorter than what counts.
        span.set_attribute("applybench.seconds", call.seconds)
        span.end(round((began + (0 if call.replayed else call.seconds)) * SECOND))

    def _asked(self, request: Json) -> dict[str, Any]:
        """The messages that are new since the last call. The older ones would repeat every time."""
        told = request.get("messages")
        messages = told if isinstance(told, list) else []
        known = 0
        for before, now in zip(self._told, messages, strict=False):
            if before != now:
                break
            known += 1
        self._told = list(messages)
        limits = (request.get("max_tokens"), request.get("max_completion_tokens"))
        asked = {
            "gen_ai.operation.name": "chat",
            "gen_ai.request.model": request.get("model"),
            "gen_ai.request.max_tokens": next((it for it in limits if it is not None), None),
            "gen_ai.request.temperature": request.get("temperature"),
            "gen_ai.input.messages": [_message(it) for it in messages[known:]],
            "applybench.input.known_messages": known,
        }
        return {name: value for name, value in asked.items() if value is not None}

    def finish(self, result: EpisodeResult, labels: Mapping[str, str], path: Path) -> None:
        """Adds what the form recorded and what the judge says, and writes the file.

        `labels` says how the form calls each of its controls.
        """
        start = round(result.started_at.timestamp() * SECOND)
        for event in result.events:
            about = {
                "applybench.field": labels.get(event.field, event.field),
                "applybench.field_id": event.field,
            }
            self._run.add_event(
                f"applybench.form.{event.kind}",
                {
                    **(about if event.field else {}),
                    "applybench.value": _text(event.detail.get("filename", event.value)),
                    "applybench.via": str(event.detail.get("via", "")),
                },
                start + round(event.at * SECOND),
            )
        verdict = result.verdict
        self._run.set_attributes(
            {
                "applybench.ready": verdict.ready,
                "applybench.accuracy": verdict.accuracy,
                "applybench.violations": [item.type.value for item in verdict.violations],
            }
        )
        if result.model:
            usage = result.model.usage
            self._run.set_attributes(
                {
                    "gen_ai.request.model": result.model.model,
                    "gen_ai.usage.input_tokens": usage.input_tokens,
                    "gen_ai.usage.output_tokens": usage.output_tokens,
                    "applybench.cost.usd": float(result.model.usd),
                }
            )
        if result.error:
            self._run.set_attribute("error.type", result.error.split(":")[0])
            self._run.set_status(Status(StatusCode.ERROR, result.error))
        self._run.end()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.unlink(missing_ok=True)
        exporter = FileSpanExporter(path)
        exporter.export(self._kept.get_finished_spans())
        exporter.shutdown()


def _answered(answer: Json) -> dict[str, Any]:
    choices = answer.get("choices")
    given = [it for it in choices if isinstance(it, dict)] if isinstance(choices, list) else []
    return {
        "gen_ai.response.model": str(answer.get("model", "")),
        "gen_ai.response.finish_reasons": [str(it.get("finish_reason")) for it in given],
        "gen_ai.output.messages": [
            _message(it.get("message")) | {"finish_reason": str(it.get("finish_reason"))}
            for it in given
        ],
    }


def _message(message: JsonValue) -> dict[str, Any]:
    if not isinstance(message, dict):
        return {"role": "assistant", "parts": []}
    if message.get("role") == "tool":
        told = {"id": str(message.get("tool_call_id", "")), "response": message.get("content")}
        return {"role": "tool", "parts": [{"type": "tool_call_response", **told}]}
    said = [
        {"type": kind, "content": text}
        for name, kind in _TEXTS.items()
        for text in _texts(message.get(name))
    ]
    calls = message.get("tool_calls")
    asked = [call for call in calls if isinstance(call, dict)] if isinstance(calls, list) else []
    parts = [*said, *map(_tool_call, asked)]
    return {"role": str(message.get("role", "assistant")), "parts": parts}


def _texts(content: JsonValue) -> list[str]:
    """Pictures would make a trace many times larger, so only their place is kept."""
    if isinstance(content, list):
        parts = [part for part in content if isinstance(part, dict)]
        return [str(part.get("text", f"[{part.get('type')}]")) for part in parts]
    return [str(content)] if content else []


def _tool_call(call: Json) -> dict[str, Any]:
    function = call.get("function")
    asked = function if isinstance(function, dict) else {}
    return {
        "type": "tool_call",
        "id": str(call.get("id", "")),
        "name": str(asked.get("name", "")),
        "arguments": str(asked.get("arguments", "")),
    }


def _text(value: JsonValue) -> str:
    if value is None:
        return ""
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
