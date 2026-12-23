"""Whether two runs of the same agents ended the same way, form by form."""

from __future__ import annotations

from collections.abc import Iterable
from typing import NamedTuple

from applybench.judge.verdict import Verdict
from applybench.report import EpisodeResult

# How many reports a page sends depends on the speed of the machine. The verdict does not.
_COUNTED = {"events"}


class Comparison(NamedTuple):
    same: int
    different: list[tuple[EpisodeResult, EpisodeResult]]
    # How many forms only the first and only the second run has.
    alone: tuple[int, int]


def position(result: EpisodeResult) -> tuple[str, str, int]:
    return result.agent, result.task_id, result.attempt


def same(one: Verdict, other: Verdict) -> bool:
    """The same answers were right and the same rules were broken."""
    return one.model_dump(exclude=_COUNTED) == other.model_dump(exclude=_COUNTED)


def ended_alike(one: EpisodeResult, other: EpisodeResult) -> bool:
    return same(one.verdict, other.verdict)


def compare(first: Iterable[EpisodeResult], second: Iterable[EpisodeResult]) -> Comparison:
    one, other = ({position(result): result for result in run} for run in (first, second))
    both = [(result, other[place]) for place, result in one.items() if place in other]
    different = [pair for pair in both if not ended_alike(*pair)]
    return Comparison(
        same=len(both) - len(different),
        different=different,
        alone=(len(one) - len(both), len(other) - len(both)),
    )
