"""The protocols of single vendors: what the gateway passes on, refuses and books."""

from decimal import Decimal
from typing import NamedTuple

import httpx
import pytest
from pydantic import JsonValue

from applybench.gateway.prices import Usage, price_table
from applybench.gateway.providers import model_ref
from applybench.gateway.proxy import LONGEST_ANSWER, Session, create_gateway_app
from applybench.gateway.recording import Json
from applybench.gateway.wires import WIRES
from tests.fake_provider import DAY, FakeProvider

SECRET = "secret-of-the-owner"


class Vendor(NamedTuple):
    path: str
    model: str
    key: str
    # A request with a limit of 50 tokens, and the same without one.
    ask: Json
    unlimited: Json
    tells: Json
    usage: Usage
    computer: Json
    search: Json
    # A file, inside of what a tool gave back.
    file: Json
    effort: tuple[str, str]


USAGE = Usage(input_tokens=1000, cached_tokens=200, cache_write_tokens=100, output_tokens=100)
VENDORS = [
    Vendor(
        path="messages",
        model="anthropic/claude-haiku-5-5",
        key=SECRET,
        ask={"messages": [{"role": "user", "content": "hello"}], "max_tokens": 50},
        unlimited={"messages": [{"role": "user", "content": "hello"}]},
        tells={
            "content": [{"type": "text", "text": "hi"}],
            "stop_reason": "end_turn",
            # This vendor leaves what has to do with its cache out of the input.
            "usage": {
                "input_tokens": 700,
                "cache_read_input_tokens": 200,
                "cache_creation_input_tokens": 100,
                "output_tokens": 100,
            },
        },
        usage=USAGE,
        computer={"type": "computer_toolset_20260801"},
        search={"type": "web_search_20250305", "name": "web_search"},
        file={
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "tool_result",
                            "tool_use_id": "c1",
                            "content": [{"type": "document", "source": {}}],
                        }
                    ],
                }
            ]
        },
        effort=("output_config", "effort"),
    ),
    Vendor(
        path="responses",
        model="openai/gpt-6-luna",
        key=f"Bearer {SECRET}",
        ask={"input": "hello", "max_output_tokens": 50},
        unlimited={"input": "hello"},
        tells={
            "output": [{"type": "message", "content": [{"type": "output_text", "text": "hi"}]}],
            "status": "completed",
            "usage": {
                "input_tokens": 1000,
                "input_tokens_details": {"cached_tokens": 200, "cache_write_tokens": 100},
                "output_tokens": 100,
                "total_tokens": 1100,
            },
        },
        usage=USAGE,
        computer={"type": "computer"},
        search={"type": "web_search"},
        file={
            "input": [
                {
                    "type": "function_call_output",
                    "call_id": "c1",
                    "output": [{"type": "input_file", "file_id": "f1"}],
                }
            ]
        },
        effort=("reasoning", "effort"),
    ),
    Vendor(
        path="interactions",
        model="google/gemini-3.8-flash",
        key=SECRET,
        ask={"input": "hello", "generation_config": {"max_output_tokens": 50}},
        unlimited={"input": "hello"},
        tells={
            "steps": [{"type": "model_output", "content": [{"type": "text", "text": "hi"}]}],
            "status": "completed",
            # The thoughts are in the total and not in the output.
            "usage": {
                "total_input_tokens": 1000,
                "total_cached_tokens": 200,
                "total_output_tokens": 60,
                "total_thought_tokens": 40,
                "total_tokens": 1100,
            },
        },
        usage=Usage(input_tokens=1000, cached_tokens=200, output_tokens=100, reasoning_tokens=40),
        computer={"type": "computer_use", "environment": "browser"},
        search={"type": "google_search"},
        file={
            "input": [
                {
                    "type": "function_result",
                    "call_id": "c1",
                    "result": [{"type": "document", "uri": "https://example.org/a.pdf"}],
                }
            ]
        },
        effort=("generation_config", "thinking_level"),
    ),
]
each_vendor = pytest.mark.parametrize("vendor", VENDORS, ids=[it.path for it in VENDORS])


@pytest.fixture(autouse=True)
def _key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FAKE_KEY", SECRET)


class Asked(NamedTuple):
    reply: httpx.Response
    # What reached the vendor.
    sent: list[Json]
    keys: list[str]


async def ask(vendor: Vendor, session: Session, body: Json, path: str = "") -> Asked:
    provider = FakeProvider(lambda _: vendor.tells)
    gateway = provider.gateway()
    transport = httpx.ASGITransport(create_gateway_app(gateway))
    async with httpx.AsyncClient(transport=transport, base_url="http://gateway/v1") as client:
        headers = {"x-api-key": gateway.open(session)}
        reply = await client.post(f"/{path or vendor.path}", json=body, headers=headers)
    return Asked(reply, provider.asked, provider.keys)


@each_vendor
async def test_a_vendor_is_asked_and_paid_in_its_own_protocol(vendor: Vendor) -> None:
    session = Session(model_ref(vendor.model))
    reply, (sent,), keys = await ask(vendor, session, {**vendor.ask, "model": "another one"})

    assert (reply.status_code, reply.json()) == (200, vendor.tells)
    assert (keys, sent["model"]) == ([vendor.key], session.model.model)
    (call,) = session.calls
    assert call.usage == vendor.usage
    assert call.usd == price_table().cost(vendor.model, vendor.usage, DAY)


@each_vendor
async def test_every_answer_has_a_limit(vendor: Vendor) -> None:
    longest = WIRES[vendor.path].longest
    for body, allowed, limit in (
        (vendor.ask, LONGEST_ANSWER, 50),
        (vendor.ask, 20, 20),
        (vendor.unlimited, LONGEST_ANSWER, LONGEST_ANSWER),
    ):
        session = Session(model_ref(vendor.model), longest_answer=allowed)
        assert longest((await ask(vendor, session, body)).sent[0]) == limit


@each_vendor
async def test_a_call_without_a_count_is_booked_at_its_highest_price(vendor: Vendor) -> None:
    session = Session(model_ref(vendor.model))
    silent = vendor._replace(tells={**vendor.tells, "usage": {}})
    await ask(silent, session, vendor.unlimited)

    most_of_it = Usage(input_tokens=2000, output_tokens=LONGEST_ANSWER)
    assert session.calls[0].usd > price_table().cost(vendor.model, most_of_it, DAY)


@each_vendor
async def test_nothing_that_costs_extra_travels_on(vendor: Vendor) -> None:
    extra: Json = {
        "service_tier": "priority", "store": True, "background": True, "n": 5, "betas": ["x"],
        "previous_response_id": "r1", "previous_interaction_id": "i1", "agent": "research",
    }  # fmt: skip
    sent = (await ask(vendor, Session(model_ref(vendor.model)), {**vendor.ask, **extra})).sent[0]

    assert not sent.get("store")
    assert not set(extra) - {"store"} & set(sent)


@each_vendor
async def test_only_tools_that_the_agent_runs_itself_are_passed_on(vendor: Vendor) -> None:
    session = Session(model_ref(vendor.model))
    fine = await ask(vendor, session, {**vendor.ask, "tools": [vendor.computer]})
    refused = await ask(vendor, session, {**vendor.ask, "tools": [vendor.search]})

    assert (fine.reply.status_code, fine.sent[0]["tools"]) == (200, [vendor.computer])
    assert (refused.reply.status_code, refused.sent) == (400, [])
    assert "passes on no tool of the kind" in refused.reply.text
    # A mistake of the agent. The run goes on and counts.
    assert not session.trouble


@each_vendor
async def test_a_file_has_no_size_and_is_refused(vendor: Vendor) -> None:
    reply, sent, _ = await ask(vendor, Session(model_ref(vendor.model)), vendor.file)

    assert (reply.status_code, sent) == (400, [])
    assert "passes on no part of the kind" in reply.text


@each_vendor
async def test_a_setting_lands_where_the_vendor_looks_for_it(vendor: Vendor) -> None:
    session = Session(model_ref(f"{vendor.model}+reasoning_effort=low"))
    sent = (await ask(vendor, session, vendor.ask)).sent[0]

    group, name = vendor.effort
    settings = sent[group]
    assert isinstance(settings, dict)
    assert settings[name] == "low"


async def test_a_setting_that_a_protocol_does_not_have_spoils_the_run() -> None:
    vendor = VENDORS[0]
    session = Session(model_ref(f"{vendor.model}+temperature=0"))
    reply, sent, _ = await ask(vendor, session, vendor.ask)

    assert (reply.status_code, sent) == (400, [])
    assert "have no setting temperature" in session.trouble


@each_vendor
async def test_no_model_is_reached_in_the_protocol_of_another_vendor(vendor: Vendor) -> None:
    session = Session(model_ref(vendor.model))
    for path in {it.path for it in VENDORS} - {vendor.path}:
        reply, sent, _ = await ask(vendor, session, vendor.ask, path)
        assert (reply.status_code, sent) == (404, [])


@each_vendor
async def test_an_answer_in_pieces_is_refused(vendor: Vendor) -> None:
    session = Session(model_ref(vendor.model))
    reply, sent, _ = await ask(vendor, session, {**vendor.ask, "stream": True})

    assert (reply.status_code, sent) == (400, [])


async def test_a_mark_for_the_cache_cannot_ask_for_a_dearer_one() -> None:
    marked: JsonValue = {"type": "ephemeral", "ttl": "1h"}
    typed: JsonValue = {"type": "tool_use", "id": "c1", "name": "t", "input": {"cache_control": 7}}
    body: Json = {
        "system": [{"type": "text", "text": "x", "cache_control": marked}],
        "messages": [{"role": "assistant", "content": [typed]}],
        "tools": [{"name": "t", "input_schema": {}, "cache_control": marked}],
    }
    sent = (await ask(VENDORS[0], Session(model_ref(VENDORS[0].model)), body)).sent[0]

    short: Json = {"type": "ephemeral"}
    assert sent["system"] == [{"type": "text", "text": "x", "cache_control": short}]
    assert sent["tools"] == [{"name": "t", "input_schema": {}, "cache_control": short}]
    # What the model wrote is not a mark, whatever it is called.
    assert sent["messages"] == body["messages"]


PICTURE = "data:image/png;base64,AAAA"
CLICK: Json = {"id": "c1", "function": {"name": "click", "arguments": '{"x": 1}'}}
BEFORE: list[Json] = [
    {"role": "system", "content": "Fill it in."},
    {"role": "user", "content": "The form."},
]
AFTER: Json = {"role": "tool", "tool_call_id": "c1", "content": "Clicked.\n[picture]"}


def test_a_trace_reads_the_same_for_every_vendor() -> None:
    """The words of chat completions, without the pictures."""
    source: JsonValue = {"type": "base64", "media_type": "image/png", "data": "AAAA"}
    anthropic: Json = {
        "system": "Fill it in.",
        "messages": [
            {"role": "user", "content": "The form."},
            {
                "role": "assistant",
                "content": [
                    {"type": "thinking", "thinking": "A button."},
                    {"type": "tool_use", "id": "c1", "name": "click", "input": {"x": 1}},
                ],
            },
            {
                "role": "user",
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": "c1",
                        "content": [
                            {"type": "text", "text": "Clicked."},
                            {"type": "image", "source": source},
                        ],
                    }
                ],
            },
        ],
    }
    openai: Json = {
        "instructions": "Fill it in.",
        "input": [
            {"role": "user", "content": "The form."},
            {"type": "reasoning", "summary": [{"type": "summary_text", "text": "A button."}]},
            {"type": "function_call", "call_id": "c1", "name": "click", "arguments": '{"x": 1}'},
            {
                "type": "function_call_output",
                "call_id": "c1",
                "output": [
                    {"type": "input_text", "text": "Clicked."},
                    {"type": "input_image", "image_url": PICTURE},
                ],
            },
        ],
    }
    google: Json = {
        "system_instruction": "Fill it in.",
        "input": [
            {"type": "user_input", "content": [{"type": "text", "text": "The form."}]},
            {"type": "thought", "summary": [{"type": "text", "text": "A button."}]},
            {"type": "function_call", "id": "c1", "name": "click", "arguments": {"x": 1}},
            {
                "type": "function_result",
                "call_id": "c1",
                "result": [
                    {"type": "text", "text": "Clicked."},
                    {"type": "image", "data": "AAAA", "mime_type": "image/png"},
                ],
            },
        ],
    }
    thought: Json = {"role": "assistant", "reasoning": "A button."}
    called: Json = {"role": "assistant", "tool_calls": [CLICK]}

    assert WIRES["messages"].asked(anthropic) == [*BEFORE, {**thought, **called}, AFTER]
    for path, request in (("responses", openai), ("interactions", google)):
        assert WIRES[path].asked(request) == [*BEFORE, thought, called, AFTER]


@each_vendor
def test_an_answer_is_read_with_the_reason_it_ended(vendor: Vendor) -> None:
    ((said),) = WIRES[vendor.path].answered(vendor.tells)

    assert said["message"] == {"role": "assistant", "content": "hi"}
    assert said["finish_reason"] in ("end_turn", "completed")


def test_a_computer_call_keeps_all_of_its_steps() -> None:
    steps: list[JsonValue] = [{"type": "click", "x": 1, "y": 2}, {"type": "wait"}]
    answer: Json = {"output": [{"type": "computer_call", "call_id": "c1", "actions": steps}]}

    ((said),) = WIRES["responses"].answered(answer)

    assert said["message"] == {
        "role": "assistant",
        "tool_calls": [
            {
                "id": "c1",
                "function": {
                    "name": "computer",
                    "arguments": '[{"type": "click", "x": 1, "y": 2}, {"type": "wait"}]',
                },
            }
        ],
    }


def test_the_price_of_a_call_is_never_a_rounded_one() -> None:
    assert price_table().cost("anthropic/claude-haiku-5-5", USAGE, DAY) == Decimal("0.0001345")
