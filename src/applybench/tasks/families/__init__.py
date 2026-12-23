"""Form families. Each one turns a task reference into a full task."""

from __future__ import annotations

from collections.abc import Callable

from applybench.tasks.families import autofill, classic, combobox, components, traps, wizard
from applybench.tasks.model import Task, TaskRef

FAMILIES: dict[str, Callable[[TaskRef], Task]] = {
    "autofill": autofill.build,
    "classic": classic.build,
    "combobox": combobox.build,
    "components": components.build,
    "traps": traps.build,
    "wizard": wizard.build,
}


def build_task(ref: TaskRef) -> Task:
    return FAMILIES[ref.family](ref)
