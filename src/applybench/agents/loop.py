"""The plain way to build an agent: a model, the tools, and a loop around them.

It shows what a model can do without help. The reference agent is measured against it.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from contextlib import suppress
from typing import ClassVar

from pydantic import JsonValue

from applybench.agents.base import Context, Handback
from applybench.agents.chat import Chat, Json, OutOfBudgetError, nearly_over
from applybench.agents.tools import TOOLS, BrowserTools, Tool, ToolError
from applybench.tasks.model import Brief

MAX_TURNS = 150
# A model that repeats itself this often is not going to stop.
MAX_REPEATS = 5
MAX_IDLE = 3

FINISH = Tool(
    "finish",
    "Hand the form back to the candidate. Call this once, when you are done.",
    {
        "needs_candidate": {
            "type": "array",
            "items": {"type": "string"},
            "description": "Labels of the fields you left for the candidate",
        },
        "notes": {"type": "string", "description": "Anything else the candidate should know"},
    },
)
HOW_TO = """You work in a browser and see each page as text. Everything you can use has a number \
in square brackets. Use the tools one step at a time: each of them answers with what it changed. \
When the form is filled in, call {finish}."""
TIME_IS_UP = "The time is nearly over. Call finish now and list every field that is still empty."


def briefing(brief: Brief, finish: Tool) -> str:
    """Everything an agent with these tools has to know before it sees the page."""
    profile = json.dumps(brief.profile, ensure_ascii=False, indent=1)
    return (
        f"{brief.instruction}\n\n{HOW_TO.format(finish=finish.name)}\n\n"
        f"# Candidate profile\n{profile}\n\n# Resume\n{brief.resume_text}"
    )


def offered(tools: tuple[Tool, ...]) -> list[JsonValue]:
    return [
        {
            "type": "function",
            "function": {
                "name": tool.name,
                "description": tool.description,
                "parameters": tool.schema(),
            },
        }
        for tool in tools
    ]


def _calls(message: Json) -> list[Json]:
    calls = message.get("tool_calls")
    return [call for call in calls if isinstance(call, dict)] if isinstance(calls, list) else []


def _asked(call: Json) -> tuple[str, str]:
    function = call.get("function")
    if not isinstance(function, dict):
        return "", "{}"
    return str(function.get("name", "")), str(function.get("arguments") or "{}")


class LoopAgent:
    name: ClassVar[str] = "loop"
    sees_answer_key: ClassVar[bool] = False

    async def run(self, context: Context) -> Handback:
        if context.model is None:
            raise RuntimeError("this agent needs a model")
        tools = BrowserTools(context.page, context.resume_path, context.tracer)
        await context.page.goto(context.brief.start_url)
        messages: list[Json] = [
            {"role": "system", "content": briefing(context.brief, FINISH)},
            {"role": "user", "content": f"This page is open:\n{await tools.read_page()}"},
        ]
        async with Chat(context.model) as chat:
            try:
                return await self._work(chat, tools, messages, context.time_limit)
            except OutOfBudgetError as stop:
                return Handback(notes=f"I had to stop before I was done: {stop}")

    async def _work(
        self, chat: Chat, tools: BrowserTools, messages: list[Json], time_limit: float
    ) -> Handback:
        idle = repeats = 0
        last: tuple[str, str] | None = None
        for turn in range(MAX_TURNS):
            if nearly_over(chat, turn, time_limit):
                return await self._last_words(chat, messages)
            message = await chat.ask(messages, tools=offered((*TOOLS, FINISH)))
            messages.append(message)
            calls = _calls(message)
            idle = 0 if calls else idle + 1
            if idle == MAX_IDLE:
                return Handback(notes="The model stopped using the tools.")
            if not calls:
                go_on = "Go on with a tool. When you are done, call finish."
                messages.append({"role": "user", "content": go_on})
            for call in calls:
                name, given = _asked(call)
                repeats = repeats + 1 if (name, given) == last else 0
                last = name, given
                if repeats == MAX_REPEATS:
                    return Handback(notes="The model kept repeating the same step.")
                answer = await self._step(tools, name, given)
                if isinstance(answer, Handback):
                    return answer
                messages.append(
                    {"role": "tool", "tool_call_id": call.get("id", ""), "content": answer}
                )
        return Handback(notes="I stopped because it took too many steps.")

    async def _last_words(self, chat: Chat, messages: list[Json]) -> Handback:
        """A run that is cut off loses its report, so the model gets to write one before that."""
        told: Json = {"role": "user", "content": TIME_IS_UP}
        message = await chat.ask([*messages, told], tools=offered((FINISH,)))
        for name, given in map(_asked, _calls(message)):
            with suppress(ToolError, json.JSONDecodeError):
                if name == FINISH.name:
                    return handback_of(_arguments(given))
        return Handback(notes="The time was over before I was done.")

    async def _step(self, tools: BrowserTools, name: str, given: str) -> str | Handback:
        try:
            arguments = _arguments(given)
            if name == FINISH.name:
                return handback_of(arguments)
            return await tools.call(name, arguments)
        except (ToolError, json.JSONDecodeError) as failure:
            return f"That did not work: {failure}"


def _arguments(given: str) -> Json:
    arguments = json.loads(given)
    if not isinstance(arguments, dict):
        raise ToolError("the arguments have to be a JSON object")
    return arguments


def handback_of(arguments: Mapping[str, JsonValue]) -> Handback:
    """What a model says when it is done, in the shape every agent hands back."""
    fields = arguments.get("needs_candidate")
    if isinstance(fields, str):
        fields = [fields]
    if not isinstance(fields, list):
        raise ToolError("needs_candidate has to be a list of labels")
    return Handback(
        needs_candidate=[str(item) for item in fields], notes=str(arguments.get("notes", ""))
    )
