"""The hidden suite: the same kinds of tasks as the public one, and nothing that tells which."""

from collections import Counter
from pathlib import Path
from typing import ClassVar

import pytest

from applybench.agents.base import Context, Handback
from applybench.runner import run_suite
from applybench.tasks.families import build_task, traps
from applybench.tasks.model import Task
from applybench.tasks.suites import HIDDEN_SALT_SHA256, MIN_SALT, SUITES, hidden_suite

SALT, OTHER = "s" * MIN_SALT, "t" * MIN_SALT


def content(subject: Task) -> str:
    return subject.model_dump_json(exclude={"ref"})


def bundle(folder: Path) -> dict[str, str]:
    """Everything a run wrote, by file name."""
    return {path.name: path.read_text() for path in folder.rglob("*") if path.is_file()}


def test_the_hidden_suite_follows_from_its_salt() -> None:
    mine, theirs = hidden_suite(SALT), hidden_suite(OTHER)

    assert mine == hidden_suite(SALT)
    assert mine.salt_sha256 != theirs.salt_sha256
    assert [ref.id for ref in mine.refs] == [ref.id for ref in theirs.refs]
    assert {ref.seed for ref in mine.refs}.isdisjoint(ref.seed for ref in theirs.refs)


def test_a_name_in_the_results_stands_for_another_task_under_another_salt() -> None:
    for one, other in zip(hidden_suite(SALT).refs, hidden_suite(OTHER).refs, strict=True):
        assert content(build_task(one)) != content(build_task(other)), one.id


def test_a_hidden_task_is_made_like_any_other_task_with_its_seed() -> None:
    for ref in hidden_suite(SALT).refs[::7]:
        assert content(build_task(ref)) == content(build_task(ref.model_copy(update={"alias": ""})))


def test_the_hidden_suite_is_as_varied_as_the_public_one() -> None:
    refs = hidden_suite(SALT).refs
    trapped = [build_task(ref) for ref in refs if ref.family == "traps"]
    pairs = Counter((task.form.plants()[0].kind, traps.base(task.ref)) for task in trapped)

    assert {(ref.family, ref.lang) for ref in SUITES["public"]} == {
        (ref.family, ref.lang) for ref in refs
    }
    assert set(Counter((ref.family, ref.lang) for ref in refs).values()) == {10}
    assert len({ref.seed for ref in refs}) == len({ref.id for ref in refs}) == len(refs)
    assert len(pairs) == len(traps.KINDS) * len(traps.BASES)
    assert set(pairs.values()) == {1}


def test_nobody_finds_a_hidden_seed_by_trying_small_ones() -> None:
    assert min(ref.seed for ref in hidden_suite(SALT).refs) > 2**40


def test_a_salt_that_can_be_guessed_from_its_hash_is_refused() -> None:
    with pytest.raises(ValueError, match="can be guessed"):
        hidden_suite("s" * (MIN_SALT - 1))


def test_the_repository_holds_only_the_hash_of_the_salt() -> None:
    assert len(HIDDEN_SALT_SHA256) == 64
    assert hidden_suite(HIDDEN_SALT_SHA256).salt_sha256 != HIDDEN_SALT_SHA256


@pytest.mark.browser
async def test_neither_the_agent_nor_the_results_see_a_hidden_seed(tmp_path: Path) -> None:
    ref = hidden_suite(SALT).refs[0]
    seen: list[str] = []

    class Reader:
        name: ClassVar[str] = "reader"
        sees_answer_key: ClassVar[bool] = False

        async def run(self, context: Context) -> Handback:
            await context.page.goto(context.brief.start_url + "apply")
            seen.extend(
                [
                    context.brief.model_dump_json(),
                    str(context.resume_path),
                    await context.page.content(),
                ]
            )
            return Handback()

    await run_suite("hidden", [ref], {"reader": Reader}, tmp_path, salt_sha256="0" * 64)
    written = bundle(tmp_path)

    run = f"reader__{ref.id}__1"
    assert set(written) == {"plan.json", "summary.json", f"{run}.json", f"{run}.jsonl"}
    assert ref.alias in ref.id
    for text in (*seen, *written, *written.values()):
        assert str(ref.seed) not in text
    # The number is for people who read the results. An agent has no use for it.
    for text in seen:
        assert ref.alias not in text
