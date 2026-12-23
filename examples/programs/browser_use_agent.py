# /// script
# requires-python = ">=3.12"
# dependencies = ["browser-use==1.0.12"]
# ///
"""browser-use as a contestant. Its model writes Python that drives the browser over CDP.

Add --no-vision for a model that cannot look at pictures.
"""

import json
import os
import sys
from pathlib import Path

os.environ["ANONYMIZED_TELEMETRY"] = "false"

from browser_use import Agent, Browser, ChatOpenAI
from pydantic import BaseModel, Field


class Report(BaseModel):
    needs_candidate: list[str] = Field(description="Labels of the fields left for the candidate")
    notes: str = Field(default="", description="Anything else the candidate should know")


task = json.loads(Path(os.environ["APPLYBENCH_TASK"]).read_text())
place, model = Path(task["result_path"]), task["model"]
if model is None:
    sys.exit("this agent needs --model")

agent = Agent(
    f"{task['instruction']}\n\n"
    f"The application starts at {task['start_url']}. The resume is the file {task['resume_path']}."
    f"\n\n# Candidate profile\n{json.dumps(task['profile'], ensure_ascii=False, indent=1)}"
    f"\n\n# Resume\n{task['resume_text']}",
    llm=ChatOpenAI(model["name"], base_url=model["base_url"], api_key=model["api_key"]),
    browser=Browser(cdp_url=task["cdp_url"], keep_alive=True),
    output_model_schema=Report,
    workspace=place.parent / "workspace",
    # The benchmark judges, and a second model run would add to the cost of the form.
    judge=False,
    use_vision="--no-vision" not in sys.argv,
)
result = agent.run_sync(timeout=task["time_limit"])
if result.structured_output is None:
    sys.exit(f"{result.status}: {result.error or result.text}")
place.write_text(result.structured_output.model_dump_json())
