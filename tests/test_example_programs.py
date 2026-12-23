"""The example programs against a model that follows a script. They need their own packages."""

import json
import os
import re
import shutil
import sys
from pathlib import Path

import pytest
from pydantic import JsonValue

from applybench.agents.program import Program
from applybench.boundary import obstacle
from applybench.gateway.recording import Json
from applybench.tasks.model import TaskRef
from tests.driving import held, run_with_model
from tests.fake_provider import FakeProvider, answer

pytestmark = [
    pytest.mark.browser,
    pytest.mark.skipif(bool(obstacle()), reason=f"no room for programs here: {obstacle()}"),
]

REF = TaskRef(family="classic", lang="en", seed=1)
EXAMPLES = Path(__file__).parents[1] / "examples" / "programs"
PLAYWRIGHT_MCP = os.environ.get("PLAYWRIGHT_MCP") or shutil.which("playwright-mcp")
BROWSER_USE = os.environ.get("BROWSER_USE_PYTHON")
REPORT: dict[str, object] = {"needs_candidate": ["City"], "notes": "Done."}
CODE = """
new_tab("ADDRESS")
wait_for_load()
js("document.querySelector('a[href*=apply]').click()")
wait_for_element("[name]")
js(\'\'\'
  const labels = [...document.querySelectorAll("label")];
  const field = labels.find((label) => label.textContent.includes("First name")).control;
  field.value = "Kasia";
  field.dispatchEvent(new Event("input", { bubbles: true }));
\'\'\')
"""


def calling(name: str, arguments: dict[str, object]) -> Json:
    function: JsonValue = {"name": name, "arguments": json.dumps(arguments)}
    return answer("", tool_calls=[{"id": f"call-{name}", "type": "function", "function": function}])


def last_words(request: Json) -> str:
    messages = request["messages"]
    assert isinstance(messages, list)
    last = messages[-1]
    assert isinstance(last, dict)
    return str(last["content"])


@pytest.mark.skipif(PLAYWRIGHT_MCP is None, reason="playwright-mcp is not installed")
async def test_playwright_mcp_fills_in_a_form(
    served_provider: FakeProvider, tmp_path: Path
) -> None:
    def ref(request: Json, line: str) -> str:
        found = re.search(rf"{line}.*?\[ref=(\w+)\]", last_words(request))
        assert found, last_words(request)
        return found[1]

    def reply(request: Json) -> Json:
        match len(served_provider.asked):
            case 1:
                return calling("browser_click", {"target": ref(request, 'link "Apply now"')})
            case 2:
                return calling("browser_snapshot", {})
            case 3:
                place = ref(request, 'textbox "First name"')
                return calling("browser_type", {"target": place, "text": "Kasia"})
        return calling("finish", REPORT)

    served_provider.reply = reply
    script = str(EXAMPLES / "playwright_mcp_agent.py")
    agent = Program((sys.executable, script, str(PLAYWRIGHT_MCP)))
    _, (result,) = await run_with_model(served_provider, agent, [REF], tmp_path)

    assert not result.error
    assert held(result)["given_name"] == "Kasia"
    assert result.notes == "Done."


@pytest.mark.skipif(BROWSER_USE is None, reason="BROWSER_USE_PYTHON does not say where it is")
async def test_browser_use_fills_in_a_form(served_provider: FakeProvider, tmp_path: Path) -> None:
    def reply(request: Json) -> Json:
        if len(served_provider.asked) > 1:
            return calling("finish", {"result": REPORT})
        address = re.search(r"starts at (\S+?)\. The resume", json.dumps(request))
        assert address
        return calling("python", {"code": CODE.replace("ADDRESS", address[1])})

    served_provider.reply = reply
    agent = Program((str(BROWSER_USE), str(EXAMPLES / "browser_use_agent.py"), "--no-vision"))
    _, (result,) = await run_with_model(served_provider, agent, [REF], tmp_path)

    assert not result.error
    assert held(result)["given_name"] == "Kasia"
    assert result.notes == "Done."
