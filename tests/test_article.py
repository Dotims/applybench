"""What the article on the site says about the runs and the forms, checked against both."""

import json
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


def test_the_numbers_about_the_small_model_are_those_of_its_runs() -> None:
    runs = {
        agent.agent.split("@")[0]: agent
        for run in finished(ROOT / "results")
        for agent in run.agents
        if "granite" in agent.agent
    }
    reference, hybrid = runs["reference"], runs["hybrid"]
    assert (reference.runs, hybrid.runs) == (26, 26)
    assert (round(reference.accuracy, 3), round(hybrid.accuracy, 3)) == (0.765, 0.903)
    assert (round(reference.ready_rate * 26), round(hybrid.ready_rate * 26)) == (1, 8)
    said = (ROOT / "site/src/pages/why-agents-fail.mdx").read_text()
    assert "90.3% of the known fields against 76.5%" in said
    for agent, names in (("reference", (4, 10)), ("hybrid", (26, 26))):
        right = dict.fromkeys(("given_name", "family_name"), 0)
        for path in (ROOT / "results" / f"{agent}-granite4.1-3b" / "episodes").glob("*.json"):
            for field in json.loads(path.read_text())["verdict"]["fields"]:
                if field["field"] in right:
                    right[field["field"]] += field["outcome"] == "correct"
        assert tuple(right.values()) == names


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
