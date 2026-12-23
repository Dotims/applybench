import asyncio
import json
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path

import httpx
import pytest
from pydantic import JsonValue

from applybench.gateway import proxy
from applybench.gateway.budget import Budget
from applybench.gateway.providers import ModelRef, model_ref
from applybench.gateway.proxy import EndedError, Gateway, Session, create_gateway_app
from applybench.gateway.recording import Json, Mode, Names, Recording
from applybench.gateway.wires import CHAT
from tests.fake_provider import FakeProvider, answer

LOCAL = ModelRef("ollama", "tiny")
PAID = ModelRef("anthropic", "claude-haiku-5-5")
OTHER_LIMIT = "max_completion_tokens"
HELLO: Json = {"model": "whatever", "messages": [{"role": "user", "content": "hello"}]}


@pytest.fixture(autouse=True)
def _no_waiting(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(proxy, "PAUSES", (0.0, 0.0, 0.0))
    monkeypatch.setenv("FAKE_KEY", "secret-of-the-owner")


async def post(gateway: Gateway, session: Session, body: Json = HELLO) -> httpx.Response:
    key = gateway.open(session)
    transport = httpx.ASGITransport(create_gateway_app(gateway))
    async with httpx.AsyncClient(transport=transport, base_url="http://gateway") as client:
        headers = {"Authorization": f"Bearer {key}"}
        reply = await client.post("/v1/chat/completions", json=body, headers=headers)
    await gateway.close(key)
    return reply


def said(reply: httpx.Response) -> str:
    text: str = reply.json()["choices"][0]["message"]["content"]
    return text


async def test_a_call_reaches_the_model_of_the_run_and_is_metered() -> None:
    provider, session = FakeProvider(), Session(PAID)
    reply = await post(provider.gateway(), session)
    assert said(reply) == "answer 1"
    assert provider.asked[0]["model"] == "claude-haiku-5-5"
    assert provider.keys == ["Bearer secret-of-the-owner"]
    (call,) = session.calls
    assert (call.usage.input_tokens, call.usage.output_tokens) == (1000, 100)
    assert call.usd == session.budget.spent == Decimal("0.00015")


async def test_a_local_model_costs_nothing_and_gets_no_key() -> None:
    provider, session = FakeProvider(), Session(LOCAL, Budget(usd=Decimal(0)))
    assert (await post(provider.gateway(), session)).status_code == 200
    assert provider.keys == [""]
    assert session.calls[0].usd == 0


async def test_the_settings_in_the_name_of_a_model_win_over_the_agents_own() -> None:
    provider = FakeProvider()
    plain, set_up = Session(LOCAL), Session(model_ref(f"{LOCAL}+reasoning_effort=none+seed=7"))
    for session in (plain, set_up):
        await post(provider.gateway(), session, {**HELLO, "seed": 1})
    assert (provider.asked[0]["seed"], provider.asked[1]["seed"]) == (1, 7)
    assert "reasoning_effort" not in provider.asked[0]
    assert provider.asked[1]["reasoning_effort"] == "none"
    assert provider.asked[1]["model"] == LOCAL.model


async def test_only_the_key_of_a_running_run_opens_the_gateway() -> None:
    provider = FakeProvider()
    gateway = provider.gateway()
    key = gateway.open(Session(LOCAL))
    await gateway.close(key)
    transport = httpx.ASGITransport(create_gateway_app(gateway))
    async with httpx.AsyncClient(transport=transport, base_url="http://gateway") as client:
        for header in ({}, {"Authorization": "Bearer guess"}, {"Authorization": f"Bearer {key}"}):
            for reply in (
                await client.post("/v1/chat/completions", json=HELLO, headers=header),
                await client.get("/v1/models", headers=header),
            ):
                assert reply.status_code == 401
    assert not provider.asked


async def test_a_request_that_arrives_after_its_run_is_never_sent() -> None:
    provider, session = FakeProvider(), Session(PAID)
    gateway = provider.gateway()
    await gateway.close(gateway.open(session))
    with pytest.raises(EndedError):
        await gateway.ask(session, CHAT, HELLO)
    assert not provider.asked
    assert session.budget.spent == 0


async def test_the_space_around_a_key_stays_behind(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FAKE_KEY", " secret-of-the-owner\n")
    provider = FakeProvider()
    await post(provider.gateway(), Session(PAID))
    assert provider.keys == ["Bearer secret-of-the-owner"]


async def test_no_agent_reads_the_key_in_an_error() -> None:
    async def complain(request: httpx.Request) -> httpx.Response:
        raise httpx.LocalProtocolError(f"Illegal header value {request.headers['authorization']}")

    session, gateway = Session(PAID), FakeProvider().gateway()
    gateway._client = httpx.AsyncClient(transport=httpx.MockTransport(complain))
    reply = await post(gateway, session)
    assert reply.status_code == 502
    assert "secret" not in reply.text + session.trouble


async def test_a_model_without_a_price_stops_the_suite_and_is_never_called() -> None:
    provider, session = FakeProvider(), Session(ModelRef("anthropic", "claude-next"))
    assert (await post(provider.gateway(), session)).status_code == 400
    assert not provider.asked
    assert "no price for anthropic/claude-next" in session.trouble


async def test_a_call_that_could_pass_the_cap_is_never_sent() -> None:
    provider, session = FakeProvider(), Session(PAID, Budget(usd=Decimal("0.001")))
    reply = await post(provider.gateway(), session)
    assert reply.status_code == 402
    assert reply.json()["error"]["type"] == "budget_exceeded"
    assert not provider.asked
    assert not session.trouble


@pytest.mark.parametrize(
    ("wished", "sent"),
    [
        ({}, 500),
        ({"max_completion_tokens": 7}, 7),
        ({"max_tokens": 7}, 7),
        ({"max_tokens": 9_000_000}, 500),
        ({"max_tokens": -1}, 500),
    ],
)
async def test_every_answer_has_a_limit_under_the_name_the_provider_knows(
    wished: Json, sent: int
) -> None:
    provider = FakeProvider()
    for model, name in ((LOCAL, "max_tokens"), (ModelRef("openai", "gpt-6-luna"), OTHER_LIMIT)):
        await post(provider.gateway(), Session(model, longest_answer=500), HELLO | wished)
        limits = {key: value for key, value in provider.asked[-1].items() if "max" in key}
        assert limits == {name: sent}


async def test_what_could_cost_extra_does_not_travel_on() -> None:
    provider = FakeProvider()
    extra: Json = {"n": 5, "service_tier": "priority", "web_search_options": {}, "temperature": 0}
    await post(provider.gateway(), Session(LOCAL), HELLO | extra)
    assert sorted(provider.asked[0]) == ["max_tokens", "messages", "model", "temperature"]


async def test_reasoning_that_only_the_total_shows_is_paid_for() -> None:
    usage: Json = {"prompt_tokens": 1000, "completion_tokens": 10, "total_tokens": 1510}
    session = Session(PAID)
    await post(FakeProvider(lambda _: answer() | {"usage": usage}).gateway(), session)
    assert session.calls[0].usage.output_tokens == 510


async def test_a_busy_provider_is_asked_again_and_the_wait_is_kept_apart() -> None:
    replies: Iterator[Json | int] = iter([429, 503, answer("at last")])
    provider, session = FakeProvider(lambda _: next(replies)), Session(PAID)
    assert said(await post(provider.gateway(), session)) == "at last"
    assert (len(provider.asked), len(session.calls)) == (3, 1)
    assert session.calls[0].waited > 0
    assert session.budget.made == 1


async def test_the_wait_for_a_busy_provider_is_given_back_before_it_begins(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(proxy, "PAUSES", (30.0,))
    gateway, session = FakeProvider(lambda _: 503).gateway(), Session(PAID, time_limit=5)
    key = gateway.open(session)
    asking = asyncio.create_task(gateway.ask(session, CHAT, HELLO))
    await asyncio.sleep(0.1)
    assert session.seconds() < 0
    await gateway.close(key)
    with pytest.raises(EndedError):
        await asking


async def test_a_provider_that_fails_for_good_is_not_the_agents_fault() -> None:
    session = Session(PAID)
    reply = await post(FakeProvider(lambda _: 500).gateway(), session)
    assert (reply.status_code, len(session.calls)) == (500, 0)
    assert session.budget.spent == 0
    assert session.trouble == "anthropic answered 500: no"


async def test_a_request_the_provider_cannot_accept_is_the_agents_own_mistake() -> None:
    session = Session(PAID)
    reply = await post(FakeProvider(lambda _: 400).gateway(), session)
    assert reply.status_code == 400
    assert not session.trouble


async def test_the_budget_of_all_runs_stops_a_run_without_blaming_the_agent() -> None:
    provider, all_runs = FakeProvider(), Budget(usd=Decimal("0.01"))
    gateway = provider.gateway(budget=all_runs)
    first, second = Session(PAID), Session(PAID)
    assert (await post(gateway, first)).status_code == 200
    all_runs.usd = Decimal("0.0002")
    assert (await post(gateway, second)).status_code == 402
    assert (second.refused, second.budget.spent) == ("", Decimal(0))
    assert (len(provider.asked), all_runs.spent) == (1, first.calls[0].usd)
    # Nor does it help the run that a later call would fit in again.
    all_runs.usd = Decimal(1)
    assert (await post(gateway, second)).status_code == 200
    assert "the budget of all runs" in second.trouble


async def test_an_answer_that_got_lost_counts_in_full() -> None:
    async def hang_up(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadError("gone", request=request)

    session, gateway = Session(PAID), FakeProvider().gateway()
    gateway._client = httpx.AsyncClient(transport=httpx.MockTransport(hang_up))
    assert (await post(gateway, session)).status_code == 502
    assert session.budget.spent > Decimal("0.001")


@pytest.mark.parametrize(
    "usage",
    [
        None,
        {},
        {"prompt_tokens": None, "completion_tokens": None},
        {"prompt_tokens": 1000},
        {"completion_tokens": 100, "total_tokens": 1100},
        {"prompt_tokens": "1000", "completion_tokens": 100},
        {"prompt_tokens": 1000, "completion_tokens": -1},
        {"prompt_tokens": 1000.5, "completion_tokens": 100},
    ],
)
async def test_a_call_without_a_whole_token_count_is_charged_the_worst_case(
    usage: JsonValue,
) -> None:
    session = Session(PAID)
    await post(FakeProvider(lambda _: answer() | {"usage": usage}).gateway(), session)
    assert session.calls[0].usd > Decimal("0.001")


async def test_a_token_count_can_be_written_as_a_fraction() -> None:
    usage: Json = {"prompt_tokens": 1000.0, "completion_tokens": 100.0}
    session = Session(PAID)
    await post(FakeProvider(lambda _: answer() | {"usage": usage}).gateway(), session)
    assert session.calls[0].usd == Decimal("0.00015")


async def test_a_prompt_longer_than_the_first_price_row_still_has_a_price() -> None:
    provider, session = FakeProvider(), Session(ModelRef("openai", "gpt-6-luna"))
    long: Json = {"messages": [{"role": "user", "content": "x" * 300_000}]}
    assert (await post(provider.gateway(), session, long)).status_code == 200
    assert not session.trouble


async def test_a_recorded_run_repeats_without_a_call_although_ports_differ(tmp_path: Path) -> None:
    def asks(origin: str) -> tuple[Session, Json]:
        text = f"The page is {origin}/a/xyz. Where next?"
        names = Names({"https://form.invalid": origin})
        return Session(PAID, names=names), {"messages": [{"role": "user", "content": text}]}

    provider = FakeProvider(lambda _: answer("Go to http://127.0.0.1:19100/a/xyz/form"))
    recording = Recording(tmp_path)
    session, body = asks("http://127.0.0.1:19100")
    await post(provider.gateway(Mode.RECORD, recording), session, body)

    broke = Budget(usd=Decimal(0))
    again, body = asks("http://127.0.0.1:19177")
    replay = FakeProvider(lambda _: 500).gateway(Mode.REPLAY, recording, broke)
    reply = await post(replay, again, body)
    assert said(reply) == "Go to http://127.0.0.1:19177/a/xyz/form"
    assert again.calls[0].replayed
    # The run is reported at the price it had, and nothing is spent on it again.
    assert again.calls[0].usd == session.calls[0].usd > 0 == broke.spent


async def test_attempts_and_repeated_questions_stay_independent(tmp_path: Path) -> None:
    provider, recording = FakeProvider(), Recording(tmp_path)
    gateway = provider.gateway(Mode.RECORD, recording)
    for _ in range(2):
        first, second = Session(LOCAL, attempt=1), Session(LOCAL, attempt=2)
        assert said(await post(gateway, first)) == "answer 1"
        assert said(await post(gateway, second)) == "answer 2"
        assert said(await post(gateway, first)) == "answer 3"
        assert said(await post(gateway, first)) == "answer 4"
        provider.reply = lambda _: 500


async def test_a_replay_that_leaves_the_recording_stops_the_run(tmp_path: Path) -> None:
    provider, session = FakeProvider(), Session(PAID)
    reply = await post(provider.gateway(Mode.REPLAY, Recording(tmp_path)), session)
    assert (reply.status_code, provider.asked) == (424, [])
    assert session.trouble


async def cut_off(gateway: Gateway, session: Session) -> None:
    """What the harness does when the time is up while a call is under way."""
    key = gateway.open(session)
    asking = asyncio.create_task(gateway.ask(session, CHAT, HELLO))
    await asyncio.sleep(0.05)
    await gateway.close(key)
    with pytest.raises(EndedError):
        await asking


async def test_a_call_that_ended_with_its_run_counts_in_full() -> None:
    session = Session(PAID)
    await cut_off(FakeProvider(thinks=60).gateway(), session)
    assert session.budget.spent > Decimal("0.001")
    assert (session.usd, session.unsettled) == (Decimal(0), session.budget.spent)


async def test_a_run_that_ran_out_of_time_does_so_again_in_a_replay(tmp_path: Path) -> None:
    recording = Recording(tmp_path)
    slow = FakeProvider(thinks=60).gateway(Mode.RECORD, recording)
    await cut_off(slow, Session(LOCAL, time_limit=0.01))

    for mode in (Mode.REPLAY, Mode.RECORD):
        quick, again = FakeProvider(), Session(LOCAL, time_limit=0.01)
        await cut_off(quick.gateway(mode, recording), again)
        assert again.cut_short
        assert not quick.asked


async def test_a_run_with_more_time_than_the_recorded_one_has_to_ask_again(tmp_path: Path) -> None:
    recording = Recording(tmp_path)
    slow = FakeProvider(thinks=60).gateway(Mode.RECORD, recording)
    await cut_off(slow, Session(LOCAL, time_limit=0.01))

    replayed, asked = Session(LOCAL, time_limit=600), Session(LOCAL, time_limit=600)
    reply = await post(FakeProvider().gateway(Mode.REPLAY, recording), replayed)
    assert reply.status_code == 424
    assert replayed.trouble
    assert said(await post(FakeProvider().gateway(Mode.RECORD, recording), asked)) == "answer 1"


async def test_a_run_that_was_interrupted_goes_on_where_it_stopped(tmp_path: Path) -> None:
    recording = Recording(tmp_path)
    await cut_off(FakeProvider(thinks=60).gateway(Mode.RECORD, recording), Session(LOCAL))
    provider = FakeProvider()
    assert said(await post(provider.gateway(Mode.RECORD, recording), Session(LOCAL))) == "answer 1"


async def test_answers_from_a_recording_use_up_the_time_they_took(tmp_path: Path) -> None:
    recording = Recording(tmp_path)
    await post(FakeProvider(thinks=0.3).gateway(Mode.RECORD, recording), Session(LOCAL))
    replay = FakeProvider().gateway(Mode.REPLAY, recording)
    in_time, late = Session(LOCAL, time_limit=5), Session(LOCAL, time_limit=0.2)
    await post(replay, in_time)
    assert in_time.seconds() > 0.3
    await cut_off(replay, late)
    assert len(late.calls) == 1


async def test_a_replay_stops_at_the_same_cap_as_the_run_it_repeats(tmp_path: Path) -> None:
    recording, cap = Recording(tmp_path), Decimal("0.0055")
    outcomes = []
    for mode in (Mode.RECORD, Mode.REPLAY):
        gateway, session = FakeProvider().gateway(mode, recording), Session(PAID, Budget(usd=cap))
        while (await post(gateway, session)).status_code == 200:
            pass
        outcomes.append((len(session.calls), session.refused, session.trouble))
    assert outcomes[0] == outcomes[1]
    assert outcomes[0][0] > 1


async def test_no_key_is_written_down(tmp_path: Path) -> None:
    def kept() -> str:
        (recorded,) = tmp_path.rglob("*.json")
        return recorded.read_text()

    session = Session(PAID)
    gateway = FakeProvider().gateway(Mode.RECORD, Recording(tmp_path))
    await post(gateway, session)
    assert "secret" not in kept()
    assert "run-" not in kept()


async def test_a_streaming_client_gets_the_same_answer_in_pieces() -> None:
    asked: Json = {"name": "click", "arguments": "{}"}
    call: Json = {"id": "c1", "type": "function", "function": asked}
    provider = FakeProvider(lambda _: answer("", tool_calls=[call]))
    body: Json = HELLO | {"stream": True, "stream_options": {"include_usage": True}}
    reply = await post(provider.gateway(), Session(LOCAL), body)
    assert "stream" not in provider.asked[0]
    lines = [line.removeprefix("data: ") for line in reply.text.split("\n\n") if line]
    assert lines[-1] == "[DONE]"
    pieces = [json.loads(line) for line in lines[:-1]]
    assert pieces[0]["choices"][0]["delta"]["tool_calls"] == [{"index": 0, **call}]
    assert pieces[1]["choices"][0]["finish_reason"] == "stop"
    assert pieces[2]["usage"]["prompt_tokens"] == 1000


@pytest.mark.parametrize("body", ["", "[1]", '"text"'])
async def test_a_request_that_is_no_object_is_refused(body: str) -> None:
    gateway = FakeProvider().gateway()
    key = gateway.open(Session(LOCAL))
    transport = httpx.ASGITransport(create_gateway_app(gateway))
    async with httpx.AsyncClient(transport=transport, base_url="http://gateway") as client:
        headers = {"Authorization": f"Bearer {key}"}
        reply = await client.post("/v1/chat/completions", content=body, headers=headers)
    assert reply.status_code == 400


def test_a_model_is_named_with_its_provider() -> None:
    assert model_ref("ollama/llama3.2:3b") == LOCAL._replace(model="llama3.2:3b")
    assert model_ref("together/Qwen/Qwen3.5-9B").model == "Qwen/Qwen3.5-9B"
    for wrong in ("llama3.2:3b", "ollama/", "nobody/x"):
        with pytest.raises(ValueError, match="is not provider/model"):
            model_ref(wrong)


def test_the_name_of_a_model_carries_its_settings() -> None:
    text = "ollama/qwen3.5:2b+reasoning_effort=none+temperature=0"
    ref = model_ref(text)
    assert str(ref) == text
    assert ref.priced == "ollama/qwen3.5:2b"
    assert ref.asks() == {"reasoning_effort": "none", "temperature": 0}
    assert model_ref("together/command-r+").model == "command-r+"
    with pytest.raises(ValueError, match="unknown setting 'max_tokens'"):
        model_ref("ollama/x+max_tokens=9")
