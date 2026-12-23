"""What a call costs. The table names its source and the day the prices were read."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Self

from pydantic import BaseModel, ConfigDict, model_validator

MILLION = Decimal(1_000_000)
_TABLE = Path(__file__).parent / "prices.json"


class Strict(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Usage(Strict):
    """Tokens of one call or of many. The parts are contained in the totals."""

    input_tokens: int = 0
    cached_tokens: int = 0
    cache_write_tokens: int = 0
    output_tokens: int = 0
    reasoning_tokens: int = 0

    def __add__(self, other: Usage) -> Usage:
        mine, theirs = self.model_dump(), other.model_dump()
        return Usage(**{name: mine[name] + theirs[name] for name in mine})


class Price(Strict):
    """One row: a model can have a second one for long prompts or for a later day."""

    model: str
    input: Decimal
    cached: Decimal
    output: Decimal
    # Without a price of its own a write to the cache is ordinary input.
    cache_write: Decimal | None = None
    prompt_up_to: int | None = None
    since: date | None = None
    until: date | None = None

    def holds(self, day: date, prompt: int) -> bool:
        early = self.since is not None and day < self.since
        late = self.until is not None and day > self.until
        long = self.prompt_up_to is not None and prompt > self.prompt_up_to
        return not (early or late or long)

    def cost(self, usage: Usage) -> Decimal:
        write = self.input if self.cache_write is None else self.cache_write
        plain = usage.input_tokens - usage.cached_tokens - usage.cache_write_tokens
        return (
            plain * self.input
            + usage.cached_tokens * self.cached
            + usage.cache_write_tokens * write
            + usage.output_tokens * self.output
        ) / MILLION

    def highest(self, prompt: int, answer: int) -> Decimal:
        """What a call can cost at most, whatever a cache makes of its prompt."""
        dearest = max(self.input, self.cached, self.cache_write or self.input)
        return (prompt * dearest + answer * self.output) / MILLION


class Zloty(Strict):
    per_usd: Decimal
    table: str
    date: date
    source: str


class PriceTable(Strict):
    version: str
    unit: str
    sources: dict[str, str]
    zloty: Zloty
    prices: tuple[Price, ...]

    @model_validator(mode="after")
    def _every_price_has_a_source(self) -> Self:
        unknown = {row.model for row in self.prices if row.model.split("/")[0] not in self.sources}
        if unknown:
            raise ValueError(f"no source for the prices of {', '.join(sorted(unknown))}")
        return self

    def price(self, model: str, day: date, prompt: int = 0) -> Price:
        """The row for a prompt of this many tokens. A model without one cannot be paid for."""
        for row in self.prices:
            if row.model == model and row.holds(day, prompt):
                return row
        raise LookupError(f"no price for {model} on {day} in the table of {self.version}")

    def models(self, day: date) -> list[str]:
        """Everything that can be paid for on this day."""
        return list(dict.fromkeys(row.model for row in self.prices if row.holds(day, 0)))

    def cost(self, model: str, usage: Usage, day: date) -> Decimal:
        return self.price(model, day, usage.input_tokens).cost(usage)


def price_table() -> PriceTable:
    return PriceTable.model_validate_json(_TABLE.read_text())
