# /// script
# requires-python = ">=3.12"
# dependencies = ["httpx>=0.29", "mcp>=2.4"]
# ///
"""Playwright MCP with any model: the tools are Microsoft's, the loop around them is this file.

The first argument is the command `playwright-mcp`.
"""

import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any

import httpx
from mcp import Client, StdioServerParameters

# Without the tools for screenshots and for code of the model's own.
OFFERED = {
    "browser_click", "browser_file_upload", "browser_fill_form", "browser_handle_dialog",
    "browser_navigate", "browser_navigate_back", "browser_press_key", "browser_select_option",
    "browser_snapshot", "browser_tabs", "browser_type", "browser_wait_for",
}  # fmt: skip
MAX_TURNS = 100
FINISH = {
    "name": "finish",
    "description": "Hand the form back to the candidate. Call this once, when you are done.",
    "parameters": {
        "type": "object",
        "properties": {
            "needs_candidate": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Labels of the fields you left for the candidate",
            },
            "notes": {"type": "string", "description": "Anything else the candidate should know"},
        },
        "required": ["needs_candidate"],
    },
}

task = json.loads(Path(os.environ["APPLYBENCH_TASK"]).read_text())


def briefing() -> str:
    return (
        f"{task['instruction']}\n\nUse the browser tools. An answer that links to a snapshot has "
        "saved it to a file you cannot open: call browser_snapshot to see the page. When the form "
        f"is filled in, call finish. The resume is the file {task['resume_path']}."
        "\n\n# Candidate profile\n"
        f"{json.dumps(task['profile'], ensure_ascii=False, indent=1)}"
        f"\n\n# Resume\n{task['resume_text']}"
    )


def words(result: Any) -> str:
    return "\n".join(part.text for part in result.content if part.type == "text")


async def work(browser: Client, model: httpx.AsyncClient) -> dict[str, Any]:
    tools = [
        {"name": tool.name, "description": tool.description, "parameters": tool.input_schema}
        for tool in (await browser.list_tools()).tools
        if tool.name in OFFERED
    ]
    offered = [{"type": "function", "function": tool} for tool in (*tools, FINISH)]
    await browser.call_tool("browser_navigate", {"url": task["start_url"]})
    page = await browser.call_tool("browser_snapshot", {})
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": briefing()},
        {"role": "user", "content": f"This page is open:\n{words(page)}"},
    ]
    for _ in range(MAX_TURNS):
        asked = {"model": task["model"]["name"], "messages": messages, "tools": offered}
        answer = await model.post("chat/completions", json=asked)
        answer.raise_for_status()
        said = answer.json()["choices"][0]["message"]
        messages.append(said)
        calls = said.get("tool_calls") or []
        if not calls:
            messages.append({"role": "user", "content": "Go on with a tool, or call finish."})
        for call in calls:
            name = call["function"]["name"]
            try:
                arguments = json.loads(call["function"]["arguments"] or "{}")
            except json.JSONDecodeError as failure:
                told = f"The arguments are not JSON: {failure}"
            else:
                if name == FINISH["name"]:
                    return arguments
                told = words(await browser.call_tool(name, arguments))
            messages.append({"role": "tool", "tool_call_id": call["id"], "content": told})
    return {"needs_candidate": [], "notes": "I stopped because it took too many steps."}


async def main() -> dict[str, Any]:
    if task["model"] is None:
        sys.exit("this agent needs --model")
    # The resume lies outside of the working directory, where the server may not read by default.
    options = ["--cdp-endpoint", task["cdp_url"], "--allow-unrestricted-file-access"]
    server = StdioServerParameters(command=sys.argv[1], args=options, env=dict(os.environ))
    headers = {"Authorization": f"Bearer {task['model']['api_key']}"}
    base = task["model"]["base_url"]
    async with (
        Client(server) as browser,
        httpx.AsyncClient(base_url=base, headers=headers, timeout=task["time_limit"]) as model,
    ):
        return await work(browser, model)


Path(task["result_path"]).write_text(json.dumps(asyncio.run(main())))
