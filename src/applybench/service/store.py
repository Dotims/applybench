"""Everything the service does with its database."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterator, Mapping, Sequence
from functools import cache
from typing import Any, NamedTuple

from sqlalchemy import Engine, Row, Select, exists, func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, aliased, sessionmaker

from applybench.bundle import planned
from applybench.export import Board, Entry, boards, entry
from applybench.fingerprint import measure
from applybench.judge.events import Event
from applybench.judge.verdict import Verdict
from applybench.rejudge import judge_again, judge_version
from applybench.report import AGENT_NAME, EpisodeResult, Plan, conclude
from applybench.rerun import same
from applybench.service.contract import Judged, Mistake, NewRun, RunDetail, RunState
from applybench.service.tables import SENDER, EntryRow, EpisodeRow, EventRow, RunRow, VerdictRow
from applybench.tasks.model import TaskRef
from applybench.tasks.suites import HIDDEN, SUITES, Suite, hidden_suite, part

MAX_FORMS = 100_000
# Forms that are judged again in one transaction.
BATCH = 50


class UnknownError(LookupError):
    """There is no such run or form here."""


class UnfitError(ValueError):
    """What was sent cannot be judged here."""


class ConflictError(ValueError):
    """What was sent contradicts what is here already."""


class Review(NamedTuple):
    """A form that was judged again."""

    agent: str
    task_id: str
    attempt: int
    before: Verdict
    after: Verdict


@cache
def _suite_sha256(refs: tuple[TaskRef, ...]) -> str:
    return measure(refs).suite(refs)


def _texts(value: object) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, Mapping):
        for name, item in value.items():
            yield from (*_texts(name), *_texts(item))
    elif isinstance(value, list | tuple):
        for item in value:
            yield from _texts(item)


def _digest(model: NewRun | EpisodeResult, **options: Any) -> str:
    # Without defaults, or a new optional field would give old runs new names.
    told = model.model_dump_json(exclude_defaults=True, **options)
    return hashlib.sha256(told.encode()).hexdigest()


def _verdict(episode: int, judge: str, verdict: Verdict) -> dict[str, Any]:
    return {
        "episode_id": episode,
        "judge": judge,
        "ready": verdict.ready,
        "clean": verdict.clean,
        "accuracy": verdict.accuracy,
        "verdict": verdict.model_dump(mode="json"),
    }


def _result(row: EpisodeRow, verdict: object, events: Sequence[EventRow] = ()) -> EpisodeResult:
    kept = {name: getattr(row, name) for name in EpisodeResult.model_fields.keys() & vars(row)}
    names = Event.model_fields
    record = [{name: getattr(event, name) for name in names} for event in events]
    return EpisodeResult.model_validate(kept | {"verdict": verdict, "events": record})


class Store:
    def __init__(self, engine: Engine, salt: str = "") -> None:
        self.engine = engine
        self.judge = judge_version()
        self._sessions = sessionmaker(engine)
        self._suites = {name: Suite(name, refs) for name, refs in SUITES.items()}
        if salt:
            self._suites[HIDDEN] = hidden_suite(salt)

    def _refs(self, plan: Plan) -> list[TaskRef]:
        """The tasks of a run. Without the same ones there is no telling what was right."""
        suite = self._suites.get(plan.suite)
        if suite is None or suite.salt_sha256 != plan.salt_sha256:
            raise UnfitError(f"this service does not have the suite {plan.suite}")
        refs = part(suite.refs, plan.only)
        if not refs or _suite_sha256(tuple(refs)) != plan.suite_sha256:
            raise UnfitError("the run was made with other tasks or pages than this service has")
        return refs

    def open(self, new: NewRun) -> tuple[RunState, bool]:
        """Makes room for a run. The same run sent again finds the place it already has."""
        plan = new.plan
        forms = len(self._refs(plan)) * len(plan.contestants) * plan.repeats
        if not 0 < forms <= MAX_FORMS:
            raise UnfitError(f"a run has between 1 and {MAX_FORMS} forms, this one has {forms}")
        named = {name for name in plan.contestants if re.fullmatch(AGENT_NAME, name)}
        if len(named) < len(plan.contestants):
            raise UnfitError("a contestant is named twice or has a name nobody can have")
        run_id = _digest(new)[:16]
        with self._sessions.begin() as db:
            made = db.scalar(
                insert(RunRow)
                .values(
                    id=run_id,
                    suite=plan.suite,
                    plan=plan.model_dump(mode="json"),
                    forms=forms,
                    started_at=new.started_at,
                    paid_usd=new.paid_usd,
                )
                .on_conflict_do_nothing()
                .returning(RunRow.id)
            )
            return self._state(db, run_id), made is not None

    def add(self, run_id: str, result: EpisodeResult) -> Judged:
        """Keeps what was recorded on one form, and judges it."""
        with self._sessions() as db:
            plan = Plan.model_validate(self._run(db, run_id).plan)
        verdict = judge_again(self._fitting(plan, result), result)
        with self._sessions.begin() as db:
            episode = self._keep(db, run_id, result)
            self._note(db, episode, verdict)
        return Judged(
            id=episode,
            agent=result.agent,
            task_id=result.task_id,
            attempt=result.attempt,
            ready=verdict.ready,
            clean=verdict.clean,
            accuracy=verdict.accuracy,
            agreed=same(result.verdict, verdict),
        )

    def _fitting(self, plan: Plan, result: EpisodeResult) -> TaskRef:
        ref = next((ref for ref in self._refs(plan) if ref.id == result.task_id), None)
        in_plan = result.agent in plan.contestants and 1 <= result.attempt <= plan.repeats
        if ref is None or not in_plan:
            raise UnfitError("the plan of this run has no such form")
        if [event.seq for event in result.events] != [*range(1, len(result.events) + 1)]:
            raise UnfitError("the record has gaps: its events are not numbered 1, 2, 3")
        if any("\0" in text for text in _texts(result.model_dump())):
            raise UnfitError("the record holds the character U+0000, which PostgreSQL cannot keep")
        return ref

    def _keep(self, db: Session, run_id: str, result: EpisodeResult) -> int:
        """The number of the form. What is here already stays as it is."""
        # Shared, so forms can arrive side by side while nobody closes the run.
        run = self._run(db, run_id, read=True)
        said = _digest(result, exclude={"verdict"})
        facts = result.model_dump(exclude={"model", "verdict", "events"})
        model = result.model.model_dump(mode="json") if result.model else None
        number: int | None = None
        if run.closed_at is None:
            number = db.scalar(
                insert(EpisodeRow)
                .values(run_id=run_id, sha256=said, model=model, **facts)
                .on_conflict_do_nothing()
                .returning(EpisodeRow.id)
            )
        if number is None:
            place = {name: facts[name] for name in ("agent", "task_id", "attempt")}
            kept = db.scalar(select(EpisodeRow).filter_by(run_id=run_id, **place))
            if kept is None:
                raise ConflictError("the run is closed")
            if kept.sha256 != said:
                raise ConflictError("another record of this form is here already")
            return kept.id
        events = [event.model_dump(mode="json") | {"episode_id": number} for event in result.events]
        if events:
            db.execute(insert(EventRow), events)
        db.execute(insert(VerdictRow).values(_verdict(number, SENDER, result.verdict)))
        return number

    def close(self, run_id: str) -> RunDetail:
        """Lets a run into the rankings once all of its forms are here."""
        with self._sessions.begin() as db:
            run = self._run(db, run_id, read=False)
            missing = run.forms - self._state(db, run_id).received
            if missing:
                raise ConflictError(f"{missing} of {run.forms} forms are not here yet")
            run.closed_at = run.closed_at or db.scalar(select(func.now()))
            self._enter(db, run)
        return self.detail(run_id)

    def _enter(self, db: Session, run: RunRow) -> None:
        plan = Plan.model_validate(run.plan)
        rows = db.execute(
            select(EpisodeRow, VerdictRow.verdict)
            .join(VerdictRow, VerdictRow.episode_id == EpisodeRow.id)
            .where(EpisodeRow.run_id == run.id, VerdictRow.judge == self.judge)
        )
        found = {(it.agent, it.task_id, it.attempt): _result(it, verdict) for it, verdict in rows}
        jobs = planned(plan.contestants, self._refs(plan), plan.repeats)
        results = [found.get((job.agent, job.ref.id, job.attempt)) for job in jobs]
        whole = [result for result in results if result]
        if len(whole) < len(jobs):
            # Another process is still judging the rest, and enters the run when it is done.
            return
        made = entry(conclude(plan, whole, run.paid_usd), whole)
        db.execute(
            insert(EntryRow)
            .values(run_id=run.id, judge=self.judge, entry=made.model_dump(mode="json"))
            .on_conflict_do_nothing()
        )

    def catch_up(self) -> Iterator[Review]:
        """Gives every form a verdict of this judge, and every closed run its place.

        Nothing is written over, so it can be stopped, started again and done by several at once.
        """
        with self._sessions() as db:
            runs = db.scalars(select(RunRow).order_by(RunRow.sent_at)).all()
        for run in runs:
            try:
                refs = {ref.id: ref for ref in self._refs(Plan.model_validate(run.plan))}
            except UnfitError:
                # Its tasks are gone from this version. It keeps the verdicts it has.
                continue
            while (reviews := self._judge_some(run.id, refs)) is not None:
                yield from reviews
            if run.closed_at:
                with self._sessions.begin() as db:
                    self._enter(db, run)

    def _judge_some(self, run_id: str, refs: Mapping[str, TaskRef]) -> list[Review] | None:
        """The next few forms. None when there are no more, or others are at work on them."""
        done = exists().where(
            VerdictRow.episode_id == EpisodeRow.id, VerdictRow.judge == self.judge
        )
        reviews = []
        with self._sessions.begin() as db:
            waiting = db.scalars(
                select(EpisodeRow)
                .where(EpisodeRow.run_id == run_id, ~done)
                .order_by(EpisodeRow.id)
                .limit(BATCH)
                .with_for_update(skip_locked=True)
            ).all()
            for row in waiting:
                result = _result(row, self._latest(db, row.id), self._events(db, row.id))
                verdict = judge_again(refs[row.task_id], result)
                # Somebody else can have judged a form between the look for it and the lock on it.
                if self._note(db, row.id, verdict):
                    place = (row.agent, row.task_id, row.attempt)
                    reviews.append(Review(*place, result.verdict, verdict))
        return reviews if waiting else None

    def _note(self, db: Session, episode: int, verdict: Verdict) -> bool:
        """Keeps a verdict of this judge. Says no when there is one already."""
        own = insert(VerdictRow).values(_verdict(episode, self.judge, verdict))
        kept = own.on_conflict_do_nothing().returning(VerdictRow.episode_id)
        return db.scalar(kept) is not None

    def _latest(self, db: Session, episode: int) -> dict[str, Any]:
        """The last verdict of the service, or that of the sender."""
        found = db.scalars(
            select(VerdictRow)
            .where(VerdictRow.episode_id == episode)
            .order_by(VerdictRow.judge == SENDER, VerdictRow.made_at.desc())
            .limit(1)
        )
        return found.one().verdict

    def _events(self, db: Session, episode: int) -> Sequence[EventRow]:
        wanted = select(EventRow).where(EventRow.episode_id == episode)
        return db.scalars(wanted.order_by(EventRow.seq)).all()

    def _run(self, db: Session, run_id: str, read: bool | None = None) -> RunRow:
        """`read` locks the row, for others who change it or for everybody."""
        lock = None if read is None else {"read": read}
        run = db.get(RunRow, run_id, with_for_update=lock)
        if run is None:
            raise UnknownError(f"no run {run_id}")
        return run

    def _states(self) -> Select[RunRow, int]:
        received = func.count(EpisodeRow.id)
        return select(RunRow, received).outerjoin(EpisodeRow).group_by(RunRow.id)

    def _state(self, db: Session, run_id: str) -> RunState:
        found = db.execute(self._states().where(RunRow.id == run_id)).one_or_none()
        if found is None:
            raise UnknownError(f"no run {run_id}")
        return _told(found)

    def runs(self, limit: int = 100, after: str | None = None) -> list[RunState]:
        """The latest first. The next page begins after the last run of the one before."""
        listed = self._states().order_by(RunRow.started_at.desc(), RunRow.id).limit(limit)
        with self._sessions() as db:
            if after:
                last = self._run(db, after)
                beside = (RunRow.started_at == last.started_at) & (RunRow.id > last.id)
                listed = listed.where((RunRow.started_at < last.started_at) | beside)
            return [_told(row) for row in db.execute(listed)]

    def detail(self, run_id: str) -> RunDetail:
        with self._sessions() as db:
            state = self._state(db, run_id)
            plan = Plan.model_validate(self._run(db, run_id).plan)
            place = {"run_id": run_id, "judge": self.judge}
            kept = db.scalar(select(EntryRow.entry).filter_by(**place))
        summary = Entry.model_validate(kept).summary if kept else None
        return RunDetail(**dict(state), plan=plan, summary=summary)

    def forms(self, run_id: str) -> list[Judged]:
        own, sent = aliased(VerdictRow), aliased(VerdictRow)
        # How many events arrived does not change what they mean.
        agreed = own.verdict.op("-")("events") == sent.verdict.op("-")("events")
        with self._sessions() as db:
            self._run(db, run_id)
            rows = db.execute(
                select(EpisodeRow, own.ready, own.clean, own.accuracy, agreed.label("agreed"))
                .join(own, (own.episode_id == EpisodeRow.id) & (own.judge == self.judge))
                .join(sent, (sent.episode_id == EpisodeRow.id) & (sent.judge == SENDER))
                .where(EpisodeRow.run_id == run_id)
                .order_by(EpisodeRow.id)
            )
            return [
                Judged(
                    id=row.id,
                    agent=row.agent,
                    task_id=row.task_id,
                    attempt=row.attempt,
                    ready=ready,
                    clean=clean,
                    accuracy=accuracy,
                    agreed=alike,
                )
                for row, ready, clean, accuracy, alike in rows
            ]

    def form(self, episode: int) -> tuple[EpisodeResult, bool]:
        """Everything about one form with the verdict of this judge, and whether it is secret."""
        with self._sessions() as db:
            found = db.execute(
                select(EpisodeRow, VerdictRow.verdict, RunRow.suite == HIDDEN)
                .join(RunRow, RunRow.id == EpisodeRow.run_id)
                .join(VerdictRow, VerdictRow.episode_id == EpisodeRow.id)
                .where(EpisodeRow.id == episode, VerdictRow.judge == self.judge)
            ).one_or_none()
            if found is None:
                raise UnknownError(f"no form {episode}")
            row, verdict, secret = found
            return _result(row, verdict, self._events(db, episode)), secret

    def boards(self) -> list[Board]:
        with self._sessions() as db:
            kept = db.scalars(select(EntryRow.entry).filter_by(judge=self.judge)).all()
        return boards([Entry.model_validate(it) for it in kept])

    def mistakes(self, suite: str, agent: str = "", limit: int = 20) -> list[Mistake]:
        """The questions that went wrong most often."""
        if suite == HIDDEN:
            raise UnfitError("the questions of the hidden suite are not shown")
        asked = {"judge": self.judge, "suite": suite, "agent": agent, "limit": limit}
        with self._sessions() as db:
            return [Mistake.model_validate(row) for row in db.execute(_MISTAKES, asked).mappings()]


def _told(row: Row[RunRow, int]) -> RunState:
    run, received = row
    return RunState(
        id=run.id,
        suite=run.suite,
        contestants=run.plan["contestants"],
        started_at=run.started_at,
        forms=run.forms,
        received=received,
        closed_at=run.closed_at,
    )


_MISTAKES = text("""
    WITH answers AS (
        SELECT episodes.agent,
               field ->> 'label' AS label,
               field ->> 'topic' AS topic,
               field ->> 'outcome' = 'wrong' AS wrong,
               field ->> 'outcome' = 'missing' AS missing,
               field ->> 'outcome' IN ('fabricated', 'disclosed') AS invented
        FROM runs
        JOIN episodes ON episodes.run_id = runs.id AND NOT episodes.lost
        JOIN verdicts ON verdicts.episode_id = episodes.id AND verdicts.judge = :judge
        CROSS JOIN LATERAL jsonb_array_elements(verdicts.verdict -> 'fields') AS field
        WHERE runs.suite = :suite
          AND runs.closed_at IS NOT NULL
          AND (:agent = '' OR episodes.agent = :agent)
    )
    SELECT label,
           topic,
           count(*) AS asked,
           count(*) FILTER (WHERE wrong) AS wrong,
           count(*) FILTER (WHERE missing) AS missing,
           count(*) FILTER (WHERE invented) AS invented,
           count(DISTINCT agent) FILTER (WHERE wrong OR missing OR invented) AS agents
    FROM answers
    GROUP BY label, topic
    HAVING bool_or(wrong OR missing OR invented)
    ORDER BY count(*) FILTER (WHERE wrong OR missing OR invented) DESC, label, topic
    LIMIT :limit
""")
