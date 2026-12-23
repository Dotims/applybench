"""The results service against a real PostgreSQL: what it keeps, believes and refuses."""

import asyncio
import os
import shutil
import subprocess
import sys
import threading
from collections.abc import AsyncIterator, Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from itertools import count
from pathlib import Path
from typing import Any

import httpx
import pytest
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from fastapi.testclient import TestClient
from hypothesis import given, settings
from hypothesis import strategies as st
from sqlalchemy import Engine, func, inspect, make_url, select, text
from typer.testing import CliRunner, Result

from applybench.bundle import Bundle, planned
from applybench.cli import app
from applybench.export import Board, write_site
from applybench.fingerprint import measure
from applybench.judge.events import Event, EventKind
from applybench.judge.verdict import Verdict
from applybench.rejudge import judge_again
from applybench.report import EpisodeResult, Plan, RunSummary, conclude
from applybench.runner import served
from applybench.service import store as storing
from applybench.service.app import create_app
from applybench.service.client import RefusedError, closed, fetch
from applybench.service.contract import Judged, NewRun, RunDetail, RunState
from applybench.service.database import behind, connect, migrate
from applybench.service.store import ConflictError, Store, UnfitError
from applybench.service.tables import SENDER, Base, EpisodeRow, EventRow, VerdictRow
from applybench.tasks.suites import SUITES, hidden_suite, part
from tests import postgres

pytestmark = pytest.mark.xdist_group("postgres")

type Small = tuple[NewRun, list[EpisodeResult], RunSummary]

TOKEN = "only for this test"
WHOLE = Path("results/without-a-model")
FEW = Path("results/replays-obedient")
SALT = "a salt for tests that nobody has to keep secret"
JSON = {"Content-Type": "application/json"}
TRUSTED = {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture(scope="session")
def server() -> Iterator[str]:
    tools = postgres.programs()
    if tools is None:
        if os.environ.get("CI"):
            pytest.fail("PostgreSQL is not installed, so the service would go untested")
        pytest.skip("PostgreSQL is not installed")
    with postgres.server(tools) as address:
        engine = connect(address)
        with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
            connection.execute(text("CREATE DATABASE prepared"))
        prepared = connect(_named(address, "prepared"))
        migrate(prepared)
        prepared.dispose()
        engine.dispose()
        yield address


def _named(address: str, name: str) -> str:
    return make_url(address).set(database=name).render_as_string(hide_password=False)


_NUMBERS = count(1)


@pytest.fixture
def make_database(server: str) -> Callable[[str], str]:
    """Makes databases, each from a copy of a template."""

    def make(template: str) -> str:
        name = f"test_{next(_NUMBERS)}"
        engine = connect(server)
        with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
            connection.execute(text(f"CREATE DATABASE {name} TEMPLATE {template}"))
        engine.dispose()
        return _named(server, name)

    return make


@pytest.fixture
def engine(make_database: Callable[[str], str]) -> Iterator[Engine]:
    engine = connect(make_database("prepared"))
    yield engine
    engine.dispose()


@pytest.fixture
def store(engine: Engine) -> Store:
    return Store(engine)


@pytest.fixture
def client(store: Store) -> TestClient:
    return TestClient(create_app(store, TOKEN), headers=JSON | TRUSTED)


def read(run: Path) -> tuple[NewRun, list[EpisodeResult], RunSummary]:
    summary = RunSummary.model_validate_json((run / "summary.json").read_text())
    plan = Plan.model_validate(summary.model_dump(include=set(Plan.model_fields)))
    new = NewRun(plan=plan, started_at=summary.started_at, paid_usd=summary.paid_usd)
    return new, list(Bundle(run).results()), summary


@pytest.fixture
def small(monkeypatch: pytest.MonkeyPatch) -> Small:
    """A whole run of a suite that has two forms only."""
    new, results, _ = read(WHOLE)
    refs = part(SUITES["smoke"], ["classic-en-1", "traps-en-1"])
    monkeypatch.setattr(storing, "SUITES", {"smoke": refs})
    plan = new.plan.model_copy(update={"suite_sha256": measure(refs).suite(refs)})
    kept = {(it.agent, it.task_id): it for it in results}
    results = [kept[job.agent, job.ref.id] for job in planned(plan.contestants, refs, 1)]
    return new.model_copy(update={"plan": plan}), results, conclude(plan, results, Decimal(0))


def sent(client: TestClient, new: NewRun, results: list[EpisodeResult]) -> str:
    state = RunState.model_validate(client.post("/runs", content=new.model_dump_json()).json())
    for result in results:
        answer = client.post(f"/runs/{state.id}/forms", content=result.model_dump_json())
        assert answer.status_code == 200, answer.text
    return state.id


def rows(engine: Engine, table: type[Base]) -> int:
    with engine.connect() as connection:
        return connection.scalar(select(func.count()).select_from(table)) or 0


# --- tables ---


def test_the_migrations_make_the_tables_the_code_describes(engine: Engine) -> None:
    with engine.connect() as connection:
        context = MigrationContext.configure(connection, opts={"compare_server_default": True})
        assert compare_metadata(context, Base.metadata) == []


def test_a_migration_can_be_taken_back(engine: Engine) -> None:
    assert behind(engine) == ""

    migrate(engine, "base")
    assert behind(engine) == "the database has no tables yet"
    assert inspect(engine).get_table_names() == ["alembic_version"]

    migrate(engine)
    assert behind(engine) == ""


def test_two_processes_can_prepare_at_once(make_database: Callable[[str], str]) -> None:
    address = make_database("template1")
    command = [str(Path(sys.executable).with_name("applybench")), "service", "prepare"]
    env = os.environ | {"APPLYBENCH_DATABASE_URL": address}

    running = [subprocess.Popen(command, env=env) for _ in range(3)]  # noqa: S603

    assert [process.wait(60) for process in running] == [0, 0, 0]
    engine = connect(address)
    assert behind(engine) == ""
    engine.dispose()


# --- a whole run ---


def test_the_service_comes_to_the_numbers_of_the_run(client: TestClient, tmp_path: Path) -> None:
    new, results, summary = read(WHOLE)

    run_id = sent(client, new, results)
    closed = client.post(f"/runs/{run_id}/close")

    assert closed.status_code == 200, closed.text
    # Every number and every interval is made again from the events alone.
    assert RunSummary.model_validate(closed.json()["summary"]) == summary
    assert all(form["agreed"] for form in client.get(f"/runs/{run_id}/forms").json())
    boards = [Board.model_validate(board) for board in client.get("/boards").json()]
    assert boards == write_site([WHOLE], tmp_path).boards
    state = client.get(f"/runs/{run_id}").json()
    assert (state["forms"], state["received"]) == (130, 130)


def filled(store: Store, new: NewRun, results: list[EpisodeResult]) -> str:
    """A closed run."""
    state, _ = store.open(new)
    for result in results:
        store.add(state.id, result)
    store.close(state.id)
    return state.id


def test_a_run_sent_twice_is_there_once(client: TestClient, engine: Engine) -> None:
    new, results, _ = read(FEW)

    first = client.post("/runs", content=new.model_dump_json())
    run_id = sent(client, new, results)
    client.post(f"/runs/{run_id}/close")
    before = [rows(engine, table) for table in (EpisodeRow, EventRow, VerdictRow)]
    second = client.post("/runs", content=new.model_dump_json())

    assert (first.status_code, second.status_code) == (201, 200)
    assert sent(client, new, results) == run_id
    assert client.post(f"/runs/{run_id}/close").status_code == 200
    assert [rows(engine, table) for table in (EpisodeRow, EventRow, VerdictRow)] == before


def test_what_was_recorded_comes_back_as_it_was(client: TestClient) -> None:
    new, results, _ = read(FEW)
    run_id = sent(client, new, results)

    numbers = [form["id"] for form in client.get(f"/runs/{run_id}/forms").json()]
    back = [EpisodeResult.model_validate(client.get(f"/forms/{it}").json()) for it in numbers]

    assert back == results


# --- what it does not believe ---


def test_a_verdict_that_was_sent_never_reaches_the_ranking(engine: Engine, small: Small) -> None:
    new, results, summary = small
    client = TestClient(create_app(Store(engine), TOKEN), headers=JSON | TRUSTED)
    better = {"ready": True, "clean": True, "violations": [], "accuracy": 1.0}
    praised = [
        it.model_copy(update={"verdict": it.verdict.model_copy(update=better)}) for it in results
    ]

    run_id = sent(client, new, praised)
    detail = client.post(f"/runs/{run_id}/close").json()

    assert RunSummary.model_validate(detail["summary"]) == summary
    (board,) = client.get("/boards").json()
    assert [row["summary"]["ready_rate"] for row in board["rows"]] == [1.0, 0.5, 0.5, 0.0, 0.0]
    agreed = [form["agreed"] for form in client.get(f"/runs/{run_id}/forms").json()]
    assert agreed == [it.verdict.ready for it in results]


def test_a_form_has_one_record(client: TestClient) -> None:
    new, (first, *_), _ = read(FEW)
    run_id = sent(client, new, [first])

    other = first.model_copy(update={"events": first.events[:-1]})
    answer = client.post(f"/runs/{run_id}/forms", content=other.model_dump_json())

    assert answer.status_code == 409
    assert answer.json() == {"detail": "another record of this form is here already"}


def test_a_part_of_a_run_ranks_nobody(engine: Engine, small: Small) -> None:
    new, results, _ = small
    client = TestClient(create_app(Store(engine), TOKEN), headers=JSON | TRUSTED)
    run_id = sent(client, new, results[:-1])

    answer = client.post(f"/runs/{run_id}/close")

    assert answer.status_code == 409
    assert answer.json() == {"detail": f"1 of {len(results)} forms are not here yet"}
    assert client.get("/boards").json() == []
    assert client.get(f"/runs/{run_id}").json()["summary"] is None


def test_a_closed_run_takes_no_more_forms(store: Store) -> None:
    new, results, _ = read(FEW)
    run_id = filled(store, new, results)
    with store.engine.begin() as connection:
        connection.execute(
            text("DELETE FROM episodes WHERE task_id = :it"), {"it": results[0].task_id}
        )

    with pytest.raises(ConflictError, match="the run is closed"):
        store.add(run_id, results[0])


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"suite_sha256": "0" * 64}, "other tasks or pages"),
        ({"suite": "unheard-of"}, "does not have the suite unheard-of"),
        ({"salt_sha256": "0" * 64}, "does not have the suite smoke"),
        ({"only": ["no-such-task"]}, "other tasks or pages"),
        ({"repeats": 10**9}, "between 1 and 100000 forms"),
        ({"repeats": 0}, "between 1 and 100000 forms"),
        ({"contestants": ["a", "a"]}, "named twice"),
        ({"contestants": ["<b>"]}, "a name nobody can have"),
    ],
)
def test_a_run_that_cannot_be_judged_here_is_refused(
    client: TestClient, change: dict[str, object], reason: str
) -> None:
    new, _, _ = read(FEW)
    other = new.model_copy(update={"plan": new.plan.model_copy(update=change)})

    answer = client.post("/runs", content=other.model_dump_json())

    assert answer.status_code == 422
    assert reason in answer.json()["detail"]
    assert client.get("/runs").json() == []


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"agent": "somebody else"}, "no such form"),
        ({"task_id": "classic-en-99"}, "no such form"),
        ({"attempt": 2}, "no such form"),
        ({"notes": "a\0b"}, "U+0000"),
    ],
)
def test_a_form_that_does_not_belong_to_the_run_is_refused(
    client: TestClient, change: dict[str, object], reason: str
) -> None:
    new, (first, *_), _ = read(FEW)
    run_id = sent(client, new, [])

    other = first.model_copy(update=change)
    answer = client.post(f"/runs/{run_id}/forms", content=other.model_dump_json())

    assert answer.status_code == 422
    assert reason in answer.json()["detail"]


def test_a_record_with_a_gap_is_refused(client: TestClient) -> None:
    new, (first, *_), _ = read(FEW)
    run_id = sent(client, new, [])

    events = [event for event in first.events if event.seq != 3]
    other = first.model_copy(update={"events": events})
    answer = client.post(f"/runs/{run_id}/forms", content=other.model_dump_json())

    assert answer.status_code == 422
    assert "the record has gaps" in answer.json()["detail"]


# --- any record ---

plain = st.characters(exclude_categories=["Cs"], exclude_characters="\0")
words = st.text(plain, max_size=30)
values: st.SearchStrategy[Any] = st.recursive(
    st.none() | st.booleans() | st.integers(-(2**53), 2**53) | words
    | st.floats(allow_nan=False, allow_infinity=False),
    lambda inner: st.lists(inner, max_size=3) | st.dictionaries(words, inner, max_size=3),
    max_leaves=8,
)  # fmt: skip


@pytest.fixture(scope="module")
def endless(server: str) -> Iterator[tuple[Store, str, EpisodeResult, Iterator[int]]]:
    """A run with room for as many attempts as a test wants to make."""
    engine = connect(server)
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
        connection.execute(text("CREATE DATABASE endless TEMPLATE prepared"))
    engine.dispose()
    engine = connect(_named(server, "endless"))
    store = Store(engine)
    new, (first, *_), _ = read(FEW)
    refs = part(SUITES["smoke"], [first.task_id])
    change = {"only": [first.task_id], "suite_sha256": measure(refs).suite(refs), "repeats": 9999}
    state, _ = store.open(new.model_copy(update={"plan": new.plan.model_copy(update=change)}))
    yield store, state.id, first, count(1)
    engine.dispose()


@settings(max_examples=60)
@given(
    data=st.lists(
        st.fixed_dictionaries(
            {
                "at": st.floats(0, 1e6),
                "kind": st.sampled_from(EventKind),
                "field": words,
                "value": values,
                "load": st.integers(0, 2**31 - 1),
                "client_seq": st.integers(0, 2**31 - 1),
                "detail": st.dictionaries(words, values, max_size=3),
            }
        ),
        max_size=5,
    )
)
def test_any_record_is_kept_to_the_letter(
    endless: tuple[Store, str, EpisodeResult, Iterator[int]], data: list[dict[str, Any]]
) -> None:
    store, run_id, first, attempts = endless
    events = [Event(seq=number, **it) for number, it in enumerate(data, 1)]
    events = [it for it in events if it.kind not in (EventKind.UPLOAD, EventKind.UPLOAD_REMOVED)]
    events = [it.model_copy(update={"seq": number}) for number, it in enumerate(events, 1)]
    result = first.model_copy(update={"attempt": next(attempts), "events": events})

    judged = store.add(run_id, result)

    assert store.form(judged.id)[0].events == events


# --- many at once ---


def test_the_same_form_sent_by_many_at_once_is_kept_once(store: Store, engine: Engine) -> None:
    new, (first, *_), _ = read(FEW)
    state, _ = store.open(new)
    together = threading.Barrier(8)

    def add(_: int) -> int:
        together.wait()
        return store.add(state.id, first).id

    with ThreadPoolExecutor(8) as pool:
        numbers = set(pool.map(add, range(8)))

    assert len(numbers) == 1
    assert (rows(engine, EpisodeRow), rows(engine, EventRow)) == (1, len(first.events))


def test_nothing_slips_into_a_run_while_it_is_closed(store: Store) -> None:
    new, results, _ = read(FEW)
    state, _ = store.open(new)
    *most, last = results
    for result in most:
        store.add(state.id, result)
    together = threading.Barrier(2)
    outcomes: list[str] = []

    def add() -> None:
        together.wait()
        store.add(state.id, last)

    def close() -> None:
        together.wait()
        try:
            store.close(state.id)
            outcomes.append("closed")
        except ConflictError:
            outcomes.append("too early")

    threads = [threading.Thread(target=it) for it in (add, close)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    # Whichever came first, the ranking never shows a run without one of its forms.
    summary = store.detail(state.id).summary
    assert (summary is not None) == (outcomes == ["closed"])
    if summary:
        assert sum(agent.runs for agent in summary.agents) == len(results)


# --- another judge ---


def _strict(monkeypatch: pytest.MonkeyPatch) -> None:
    """A later version of the project, whose judge finds every form wanting."""

    def judge(*given: Any) -> Verdict:
        return judge_again(*given).model_copy(update={"ready": False, "clean": False})

    monkeypatch.setattr(storing, "judge_version", lambda: "strict")
    monkeypatch.setattr(storing, "judge_again", judge)


def test_a_new_judge_goes_over_what_is_there(
    engine: Engine, small: Small, monkeypatch: pytest.MonkeyPatch
) -> None:
    new, results, _ = small
    store = Store(engine)
    filled(store, new, results)
    fair = store.boards()
    _strict(monkeypatch)
    later = Store(engine)

    assert later.boards() == []
    reviews = list(later.catch_up())

    ready = [result for result in results if result.verdict.ready]
    assert len(reviews) == len(results)
    assert sum(it.before.ready and not it.after.ready for it in reviews) == len(ready)
    (board,) = later.boards()
    assert {row.summary.ready_rate for row in board.rows} == {0.0}
    # The service of the old version goes on with its own verdicts.
    assert store.boards() == fair
    assert list(later.catch_up()) == []


def test_several_can_judge_again_side_by_side(
    engine: Engine, small: Small, monkeypatch: pytest.MonkeyPatch
) -> None:
    new, results, _ = small
    filled(Store(engine), new, results)
    _strict(monkeypatch)
    monkeypatch.setattr(storing, "BATCH", 1)

    with ThreadPoolExecutor(3) as pool:
        shares = list(pool.map(lambda _: list(Store(engine).catch_up()), range(3)))

    done = [(it.agent, it.task_id, it.attempt) for share in shares for it in share]
    assert sorted(done) == sorted((it.agent, it.task_id, it.attempt) for it in results)
    (board,) = Store(engine).boards()
    assert sum(row.summary.runs for row in board.rows) == len(results)


def test_a_run_on_tasks_that_are_gone_keeps_its_verdicts(
    store: Store, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    new, results, _ = read(FEW)
    filled(store, new, results)
    _strict(monkeypatch)
    monkeypatch.setattr(storing, "_suite_sha256", lambda refs: "0" * 64)

    assert list(Store(engine).catch_up()) == []

    with engine.connect() as connection:
        judges = connection.scalars(select(VerdictRow.judge).distinct()).all()
    assert sorted(judges) == sorted([SENDER, store.judge])


# --- who may do what ---


@pytest.mark.parametrize("given", ["", "Bearer ", "Bearer wrong", f"Basic {TOKEN}", TOKEN])
def test_only_who_has_the_token_can_send(store: Store, given: str) -> None:
    client = TestClient(create_app(store, TOKEN), headers=JSON | {"Authorization": given})
    new, _, _ = read(FEW)

    for path in ("/runs", f"/runs/{'0' * 16}/forms", f"/runs/{'0' * 16}/close"):
        assert client.post(path, content=new.model_dump_json()).status_code == 401
    assert client.get("/runs").json() == []


@pytest.mark.parametrize("given", ["", "Bearer", "Bearer "])
def test_a_service_without_a_token_takes_nothing(store: Store, given: str) -> None:
    client = TestClient(create_app(store, ""), headers=JSON | {"Authorization": given})
    new, _, _ = read(FEW)

    answer = client.post("/runs", content=new.model_dump_json())

    assert (answer.status_code, answer.json()) == (401, {"detail": "this service takes no runs"})


def test_hidden_forms_are_shown_to_senders_only(engine: Engine) -> None:
    suite = hidden_suite(SALT)
    refs = part(suite.refs, [suite.refs[0].id])
    new, (first, *_), _ = read(FEW)
    change = {
        "suite": suite.name,
        "salt_sha256": suite.salt_sha256,
        "only": [refs[0].id],
        "suite_sha256": measure(refs).suite(refs),
    }
    secret = new.model_copy(update={"plan": new.plan.model_copy(update=change)})
    without_salt = TestClient(create_app(Store(engine), TOKEN), headers=JSON | TRUSTED)
    assert without_salt.post("/runs", content=secret.model_dump_json()).status_code == 422

    client = TestClient(create_app(Store(engine, SALT), TOKEN), headers=JSON | TRUSTED)
    form = first.model_copy(update={"task_id": refs[0].id, "events": []})
    run_id = sent(client, secret, [form])
    assert client.post(f"/runs/{run_id}/close").status_code == 200
    (listed,) = client.get(f"/runs/{run_id}/forms").json()
    assert client.get(f"/forms/{listed['id']}").status_code == 200

    del client.headers["Authorization"]
    answer = client.get(f"/forms/{listed['id']}")
    assert (answer.status_code, answer.json()["detail"]) == (401, "the token is missing or wrong")
    assert client.get("/mistakes?suite=hidden").status_code == 422
    shown = client.get(f"/runs/{run_id}").text + client.get("/boards").text
    assert str(refs[0].seed) not in shown


# --- running it ---


def test_it_is_ready_when_the_tables_are(make_database: Callable[[str], str]) -> None:
    engine = connect(make_database("template1"))
    client = TestClient(create_app(Store(engine), TOKEN))

    assert client.get("/health/live").status_code == 200
    assert client.get("/health/ready").status_code == 503
    migrate(engine)
    assert client.get("/health/ready").status_code == 200
    engine.dispose()


def test_it_says_so_when_the_database_is_gone(tmp_path: Path) -> None:
    client = TestClient(create_app(Store(connect(f"postgresql:///x?host={tmp_path}")), TOKEN))

    answer = client.get("/health/ready")

    assert answer.status_code == 503
    assert answer.json() == {"detail": "the database does not answer: OperationalError"}


def test_a_request_can_only_be_so_large(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("applybench.service.app.MAX_BODY", 1000)

    assert client.post("/runs", content="[" + " " * 2000 + "]").status_code == 413


def test_the_metrics_tell_disagreement_apart(client: TestClient) -> None:
    new, (first, second), _ = read(FEW)
    praised = first.verdict.model_copy(update={"ready": True, "clean": True})
    run_id = sent(client, new, [first.model_copy(update={"verdict": praised}), second])
    client.get(f"/runs/{run_id}")
    client.get("/nothing/here")

    lines = client.get("/metrics").text.splitlines()

    assert 'applybench_forms_judged_total{agreed="yes"} 1.0' in lines
    assert 'applybench_forms_judged_total{agreed="no"} 1.0' in lines
    received = len(first.events) + len(second.events)
    assert f"applybench_events_received_total {float(received)}" in lines
    counted = [line for line in lines if line.startswith("applybench_request_seconds_count")]
    assert not [line for line in counted if run_id in line]
    assert [line for line in counted if 'route="/runs/{run_id}"' in line]


def test_the_questions_that_went_wrong_are_counted(engine: Engine, small: Small) -> None:
    new, results, _ = small
    client = TestClient(create_app(Store(engine), TOKEN), headers=JSON | TRUSTED)
    run_id = sent(client, new, results)
    assert client.get("/mistakes").json() == []
    client.post(f"/runs/{run_id}/close")

    found = client.get("/mistakes", params={"agent": "naive", "limit": 200}).json()

    fields = [field for it in results if it.agent == "naive" for field in it.verdict.fields]
    outcomes = [str(field.outcome) for field in fields]
    for kind, names in {
        "wrong": ["wrong"],
        "missing": ["missing"],
        "invented": ["fabricated", "disclosed"],
    }.items():
        assert sum(it[kind] for it in found) == sum(outcomes.count(name) for name in names)
    assert client.get("/mistakes", params={"agent": "oracle"}).json() == []


def test_a_name_from_a_request_stays_a_name(client: TestClient) -> None:
    strange = "'; DROP TABLE runs; --"

    assert client.get("/mistakes", params={"agent": strange, "suite": strange}).json() == []
    assert client.get("/runs").status_code == 200


def test_unfit_and_unknown_things_have_their_own_answers(client: TestClient, store: Store) -> None:
    assert client.get(f"/runs/{'0' * 16}").status_code == 404
    assert client.get(f"/runs/{'0' * 16}/forms").status_code == 404
    assert client.get("/runs/not-a-run").status_code == 422
    assert client.get("/forms/1").status_code == 404
    with pytest.raises(UnfitError):
        store.mistakes("hidden")


def test_runs_are_listed_page_by_page(client: TestClient) -> None:
    new, _, _ = read(FEW)
    first = new.started_at
    # Two began at the same moment, so the time alone gives no order.
    for hours in (0, 1, 1, 2, 3):
        cost = Decimal(client.get("/runs").text.count('"id"'))
        later = {"started_at": first + timedelta(hours=hours), "paid_usd": cost}
        client.post("/runs", content=new.model_copy(update=later).model_dump_json())
    whole = [run["id"] for run in client.get("/runs").json()]

    pages, page = [], client.get("/runs", params={"limit": 2}).json()
    while page:
        pages.append([run["id"] for run in page])
        page = client.get("/runs", params={"limit": 2, "after": page[-1]["id"]}).json()

    assert [len(page) for page in pages] == [2, 2, 1]
    assert [run for page in pages for run in page] == whole
    assert len(set(whole)) == 5
    assert client.get("/runs", params={"after": "0" * 16}).status_code == 404


# --- from the command line ---


@pytest.fixture
async def address(store: Store) -> AsyncIterator[str]:
    async with served(create_app(store, TOKEN)) as origin:
        yield origin


def only_folder(place: Path) -> Path:
    (found,) = place.iterdir()
    return found


async def told(*command: str | Path, token: str = TOKEN) -> Result:
    """The commands talk to a server in this process, so they need a thread of their own."""
    words = ["service", *map(str, command), "--token", token]
    return await asyncio.to_thread(lambda: CliRunner().invoke(app, words))


async def test_a_run_goes_to_the_service_and_comes_back(address: str, tmp_path: Path) -> None:
    there = await told("submit", FEW, "--to", address)
    back = await told("fetch", address, "--out", tmp_path)
    one = await told("fetch", address, "--out", tmp_path / "one", "--only", "0" * 16)

    assert (there.exit_code, back.exit_code) == (0, 0), there.output + back.output
    assert (one.exit_code, "no run 0000000000000000" in one.output) == (2, True)
    copy = only_folder(tmp_path)
    assert f"{FEW}: run {copy.name}, 2 forms" in there.output.replace("\n", "")
    assert read(copy) == read(FEW)
    # A directory like any other, so the site can be made from it.
    assert write_site([copy], tmp_path / "data").sources == write_site([FEW], tmp_path).sources


async def test_a_dispute_is_told_and_ends_with_an_error(address: str, tmp_path: Path) -> None:
    run = shutil.copytree(FEW, tmp_path / "run")
    first = min((run / "episodes").iterdir())
    result = EpisodeResult.model_validate_json(first.read_text())
    better = result.verdict.model_copy(update={"ready": True, "clean": True})
    first.write_text(result.model_copy(update={"verdict": better}).model_dump_json())

    there = await told("submit", run, "--to", address)

    assert there.exit_code == 1
    assert f"{result.agent} {result.task_id} attempt 1: another verdict here, not" in there.output
    assert "1 forms were judged otherwise" in there.output


async def test_the_command_says_why_the_service_refused(address: str) -> None:
    refused = await told("submit", FEW, "--to", address, token="wrong")
    nobody = await told("submit", FEW, "--to", "http://127.0.0.1:19199")

    assert (refused.exit_code, nobody.exit_code) == (2, 2)
    assert "the token is missing or wrong" in refused.output
    assert "does not answer" in nobody.output


@pytest.mark.parametrize(
    "name", ["..", "../../elsewhere", "0123456789abcdef/../../x", "/elsewhere"]
)
def test_a_service_cannot_choose_where_a_run_is_written(tmp_path: Path, name: str) -> None:
    """Making room for a run also deletes what an earlier one left in the same folder."""
    new, _, summary = read(FEW)
    out = tmp_path / "in" / "here"
    before = tmp_path / "in" / "episodes" / "a__b__1.json"
    before.parent.mkdir(parents=True)
    before.write_text("{}")
    told = {
        "id": name,
        "suite": "smoke",
        "contestants": new.plan.contestants,
        "started_at": new.started_at.isoformat(),
        "forms": 2,
        "received": 2,
        "closed_at": new.started_at.isoformat(),
    }
    whole = told | {
        "plan": new.plan.model_dump(mode="json"),
        "summary": summary.model_dump(mode="json"),
    }

    def hostile(request: httpx.Request) -> httpx.Response:
        listed = request.url.path == "/runs"
        return httpx.Response(200, json=[told] if listed else whole)

    client = httpx.Client(transport=httpx.MockTransport(hostile), base_url="http://service")

    with pytest.raises(RefusedError):
        list(closed(client))
    with pytest.raises(RefusedError):
        fetch(client, name, out)
    assert before.exists()
    assert not out.exists()


def test_a_service_cannot_choose_the_name_of_a_file(tmp_path: Path) -> None:
    new, (result, *_), summary = read(FEW)
    run_id = "0123456789abcdef"
    detail = RunDetail(
        id=run_id, suite="smoke", contestants=new.plan.contestants, started_at=new.started_at,
        forms=1, received=1, closed_at=new.started_at, plan=new.plan, summary=summary,
    )  # fmt: skip
    judged = Judged(
        id=1, agent="obedient", task_id="x", attempt=1, ready=True, clean=True, accuracy=1,
        agreed=True,
    )  # fmt: skip
    renamed = result.model_copy(update={"task_id": "classic-en-1/../../../../outside"})
    answers = {
        f"/runs/{run_id}": detail.model_dump_json(),
        f"/runs/{run_id}/forms": f"[{judged.model_dump_json()}]",
        "/forms/1": renamed.model_dump_json(),
    }
    transport = httpx.MockTransport(lambda it: httpx.Response(200, text=answers[it.url.path]))

    with pytest.raises(RefusedError, match="names a task"):
        fetch(httpx.Client(transport=transport, base_url="http://service"), run_id, tmp_path)
    assert [path.name for path in tmp_path.rglob("*.json")] == ["plan.json"]


def test_made_up_methods_do_not_make_new_series(store: Store) -> None:
    client = TestClient(create_app(store, TOKEN))
    for number in range(20):
        client.request(f"MADE{number}", f"/nowhere/{number}")
        client.request(f"MADE{number}", "/runs")

    series = {line for line in client.get("/metrics").text.splitlines() if "MADE" in line}
    counted = [line for line in client.get("/metrics").text.splitlines() if '"other"' in line]
    assert series == set()
    assert len({line.split(",le=")[0] for line in counted if "_count" in line}) == 2


def test_the_service_does_not_start_on_old_tables(make_database: Callable[[str], str]) -> None:
    result = CliRunner().invoke(app, ["service", "start", "--database", make_database("template1")])

    assert result.exit_code == 2
    assert "applybench service prepare" in result.output


def test_the_service_needs_no_browser() -> None:
    """Its image leaves out the library that drives one, which is larger than all the rest."""
    code = """
import sys
sys.modules["playwright"] = None
from applybench.service import app, commands
commands.app(["prepare", "--help"])
"""
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, check=False)  # noqa: S603

    assert (done.returncode, done.stderr) == (0, b"")


def test_a_wrong_address_does_not_show_its_password() -> None:
    result = CliRunner().invoke(app, ["service", "prepare", "--database", "x:secret@y"])

    assert result.exit_code == 2
    assert "secret" not in result.output
