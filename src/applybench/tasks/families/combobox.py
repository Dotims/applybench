"""The classic form with every list replaced by a search box that loads options from the server."""

from __future__ import annotations

from applybench.tasks.families.classic import Recipe, assemble
from applybench.tasks.model import Field, Kind, Task, TaskRef


def _searchable(field: Field) -> Field:
    return field.model_copy(update={"kind": Kind.COMBOBOX}) if field.kind is Kind.SELECT else field


RECIPE = Recipe(adapt=_searchable)


def build(ref: TaskRef) -> Task:
    return assemble(ref, RECIPE)
