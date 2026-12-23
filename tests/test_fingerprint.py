"""A task or a page cannot change without anybody noticing."""

import pytest

from applybench import fingerprint
from applybench.fingerprint import everything, measure, published
from applybench.tasks import brief
from applybench.tasks.families import build_task
from applybench.tasks.model import SUITE_VERSION
from applybench.tasks.suites import SUITES

FIRST, SECOND = SUITES["smoke"][:2]


def test_nothing_the_suites_consist_of_changed_since_the_lock_file() -> None:
    now, locked = everything(), published()
    before, after = locked.pages | locked.tasks, now.pages | now.tasks
    changed = sorted(name for name in before | after if before.get(name) != after.get(name))

    assert not changed, (
        f"Changed: {', '.join(changed)}. Every result measured so far describes other tasks. If "
        f"that is intended, run `make lock`, and once results of version {SUITE_VERSION} are "
        "published, raise SUITE_VERSION as well."
    )
    assert now.version == locked.version


def test_a_suite_hash_covers_its_tasks_and_every_page() -> None:
    lock = measure([FIRST, SECOND])
    page = next(iter(lock.pages))
    other_page = lock.model_copy(update={"pages": lock.pages | {page: "0"}})
    without_second = lock.model_copy(update={"tasks": {FIRST.id: lock.tasks[FIRST.id]}})
    before = lock.suite([FIRST])

    assert lock.suite([SECOND]) != before
    assert other_page.suite([FIRST]) != before
    assert without_second.suite([FIRST]) == before


def test_a_task_hash_covers_the_answer_key(monkeypatch: pytest.MonkeyPatch) -> None:
    before = measure([FIRST]).tasks
    task = build_task(FIRST)
    shorter = task.model_copy(update={"key": task.key[:-1]})
    monkeypatch.setattr(fingerprint, "build_task", lambda ref: shorter)

    assert measure([FIRST]).tasks != before


def test_a_task_hash_covers_the_instruction(monkeypatch: pytest.MonkeyPatch) -> None:
    before = measure([FIRST]).tasks
    monkeypatch.setattr(brief, "RULES", (*brief.RULES, "One more rule."))

    assert measure([FIRST]).tasks != before
