"""What a suite would cost with other models, going by the tokens of runs that were made."""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from datetime import date
from decimal import Decimal

from pydantic import BaseModel

from applybench.gateway.prices import PriceTable, Usage
from applybench.report import EpisodeResult


class Basis(BaseModel):
    """What one contestant used for a form of each kind, on average."""

    contestant: str
    runs: int
    # Runs that ended early. They used less than a whole form takes.
    left_out: int
    calls: dict[str, float]
    input_tokens: dict[str, float]
    output_tokens: dict[str, float]


class Offer(BaseModel):
    """One agent with one model on the whole suite, without a prompt cache."""

    contestant: str
    model: str
    runs: int
    calls: int
    usage: Usage
    usd: Decimal
    zloty: Decimal


def _mean(values: Iterable[int]) -> float:
    counted = list(values)
    return sum(counted) / len(counted)


def bases(results: Iterable[EpisodeResult]) -> list[Basis]:
    """What to go by, for every contestant in a run directory that used a model."""
    grouped: dict[str, list[EpisodeResult]] = defaultdict(list)
    for result in results:
        if result.model:
            grouped[result.agent].append(result)
    found: list[Basis] = []
    for contestant, runs in grouped.items():
        whole = [run for run in runs if not (run.error or run.lost)]
        used: dict[str, list[tuple[int, Usage]]] = defaultdict(list)
        for run in whole:
            if run.model and not run.model.refused:
                used[run.task_id.split("-")[0]].append((run.model.calls, run.model.usage))
        counted = sum(map(len, used.values()))
        if counted:
            found.append(
                Basis(
                    contestant=contestant,
                    runs=counted,
                    left_out=len(runs) - counted,
                    calls={kind: _mean(calls for calls, _ in uses) for kind, uses in used.items()},
                    input_tokens={
                        kind: _mean(usage.input_tokens for _, usage in uses)
                        for kind, uses in used.items()
                    },
                    output_tokens={
                        kind: _mean(usage.output_tokens for _, usage in uses)
                        for kind, uses in used.items()
                    },
                )
            )
    return found


def _whole(means: dict[str, float], forms: Counter[str]) -> float:
    """All forms of a suite. A kind that was never measured counts as the average of the others."""
    rest = sum(means.values()) / len(means)
    return sum(count * means.get(kind, rest) for kind, count in forms.items())


def offer(
    basis: Basis,
    families: Sequence[str],
    model: str,
    prices: PriceTable,
    day: date,
    reasoning_tokens: int = 0,
) -> Offer:
    """`families` names the kind of every form to be filled in, once per attempt."""
    forms = Counter(families)
    calls = _whole(basis.calls, forms)
    usage = Usage(
        input_tokens=round(_whole(basis.input_tokens, forms)),
        output_tokens=round(_whole(basis.output_tokens, forms) + calls * reasoning_tokens),
        reasoning_tokens=round(calls * reasoning_tokens),
    )
    prompt = round(usage.input_tokens / calls) if calls else 0
    usd = prices.price(model, day, prompt).cost(usage)
    return Offer(
        contestant=basis.contestant,
        model=model,
        runs=len(families),
        calls=round(calls),
        usage=usage,
        usd=usd,
        zloty=usd * prices.zloty.per_usd,
    )
