"""The agent in `examples/python_agent.py` does what the guide says about it."""

from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import pytest

from applybench.report import EpisodeResult
from applybench.runner import run_suite
from applybench.tasks.model import TaskRef

pytestmark = pytest.mark.browser

EXAMPLE = Path(__file__).parents[1] / "examples" / "python_agent.py"


async def test_the_smallest_agent_gets_the_email_right_and_breaks_no_rule(tmp_path: Path) -> None:
    spec = spec_from_file_location("python_agent", EXAMPLE)
    assert spec
    assert spec.loader
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    seen: list[EpisodeResult] = []
    ref = TaskRef(family="classic", lang="en", seed=1)

    await run_suite("probe", [ref], {"mine": module.MyAgent}, tmp_path, on_result=seen.append)

    (result,) = seen
    assert not result.error
    assert result.verdict.clean
    right = [field.field for field in result.verdict.fields if field.outcome == "correct"]
    assert "email" in right
