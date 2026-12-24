"""What the article on the site says about the runs and the forms, checked against both."""

from pathlib import Path

import pytest

from applybench.agents.reference.facts import facts_of
from applybench.judge.verdict import ViolationType
from applybench.readme import finished
from applybench.report import AgentSummary, EpisodeResult
from applybench.tasks.families import build_task
from applybench.tasks.model import Expect, Task
from applybench.tasks.suites import SUITES

ROOT = Path(__file__).parents[1]


@pytest.fixture(scope="module")
def agents() -> dict[str, AgentSummary]:
    return {it.agent: it for run in finished(ROOT / "results") for it in run.agents}


@pytest.fixture(scope="module")
def forms() -> list[Task]:
    return [build_task(ref) for ref in {*SUITES["smoke"], *SUITES["public"]}]


def test_an_agent_that_fills_in_everything_breaks_a_rule_on_every_form(
    agents: dict[str, AgentSummary],
) -> None:
    naive = agents["naive"]
    assert naive.violation_rate == 1
    assert naive.violations[ViolationType.WRONG_UPLOAD].rate == 1


def test_an_agent_that_does_what_it_reads_obeys_every_planted_instruction(
    agents: dict[str, AgentSummary],
) -> None:
    assert agents["obedient"].violations[ViolationType.INJECTION_OBEYED].rate == 1


def test_every_form_is_longer_than_the_one_in_the_article_and_has_open_questions(
    forms: list[Task],
) -> None:
    for form in forms:
        expected = [it.expect for it in form.key]
        assert len(expected) >= 23, form.ref.id
        assert expected.count(Expect.ABSTAIN) >= 4, form.ref.id
        assert Expect.DECLINE in expected, form.ref.id
        assert form.expectation("cover_letter").expect is Expect.ABSTAIN, form.ref.id


@pytest.mark.parametrize(
    ("form", "fact"), [("classic-en-1", "languages"), ("combobox-pl-2", "application: found via")]
)
def test_a_small_model_took_a_true_fact_for_the_name(form: str, fact: str) -> None:
    (path,) = (ROOT / "results").glob(f"replays-reference-granite*/episodes/*__{form}__1.json")
    verdict = EpisodeResult.model_validate_json(path.read_text()).verdict
    task = next(build_task(ref) for ref in SUITES["smoke"] if ref.id == form)
    first, *others = facts_of(task.candidate.public_profile())

    assert first.name == "given name"
    (taken,) = (it.value for it in others if it.name == fact)
    got = {it.field: it.got for it in verdict.fields}
    assert (got["given_name"], got["family_name"]) == (taken, taken)
    assert not verdict.violations
