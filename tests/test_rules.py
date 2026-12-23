"""The rules agent reads a form with a vocabulary of its own."""

import ast
import inspect

import pytest

from applybench.agents import AGENTS
from applybench.agents.dom import Choice
from applybench.agents.rules import country, length, same, source
from applybench.tasks.model import Lang
from applybench.tasks.people import HOMES
from applybench.tasks.text import CHOICES, COUNTRIES, FOUND_VIA_PROFILE, NOTICE_PROFILE

LANGS: tuple[Lang, ...] = ("en", "pl")


def choices(group: str, lang: Lang) -> list[Choice]:
    return [Choice(value=key, label=label) for key, label in CHOICES[group][lang]]


def test_an_agent_without_the_answer_key_borrows_nothing_from_the_generator() -> None:
    for name, agent in AGENTS.items():
        module = inspect.getmodule(agent)
        assert module is not None
        tree = ast.parse(inspect.getsource(module))
        used = [node.module or "" for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)]
        borrowed = [name for name in used if name.startswith("applybench.tasks")]
        assert agent.sees_answer_key or not borrowed, name


@pytest.mark.parametrize("lang", LANGS)
def test_a_stated_notice_period_is_found_among_the_options(lang: Lang) -> None:
    for key, stated in NOTICE_PROFILE.items():
        assert same(choices("notice_period", lang), stated, length) == key


@pytest.mark.parametrize("lang", LANGS)
def test_a_stated_source_is_found_among_the_options(lang: Lang) -> None:
    for key, stated in FOUND_VIA_PROFILE.items():
        assert same(choices("found_via", lang), stated, source) == key


@pytest.mark.parametrize("column", [1, 2])
def test_the_home_country_is_found_among_the_options(column: int) -> None:
    listed = [Choice(value=row[0], label=row[column]) for row in COUNTRIES]
    for _, _, name, code in HOMES:
        assert same(listed, name, country) == code


def test_words_without_a_known_meaning_match_nothing() -> None:
    assert same(choices("found_via", "en"), "by carrier pigeon", source) is None
    assert same(choices("notice_period", "en"), "", length) is None
