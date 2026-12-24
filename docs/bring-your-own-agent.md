# Testing an agent of your own

There are three ways in.

| Your agent | Way in | Cost known |
| --- | --- | --- |
| Is a client of the Model Context Protocol, such as an assistant or an editor | `applybench mcp` | No |
| Drives a browser over the Chrome DevTools Protocol, in any language | `applybench run --program` | When it uses the model it is given |
| Is written in Python for Playwright | A class with one method | When it uses the model it is given |

## A client of the Model Context Protocol

Most clients take a configuration like this one. The directory after `--out` holds the results.

```json
{
  "mcpServers": {
    "applybench": {
      "command": "uv",
      "args": ["run", "--directory", "/path/to/applybench", "applybench", "mcp",
               "--name", "my agent", "--out", "runs/my-agent", "--suite", "smoke"]
    }
  }
}
```

Then ask the agent to work through the forms, for example: "Use the applybench tools. Call start_task, follow the instructions, and go on until no form is left."

| Tool | What it does |
| --- | --- |
| `start_task` | Hands out the next form with the instructions, the candidate and the open page |
| `read_page`, `fill`, `choose`, `click`, `upload_resume`, `open_address`, `go_back` | One step in the browser. The answer says what changed on the page |
| `finish_task` | Hands the form back with the list of fields the candidate has to fill in |

The agent has 15 minutes for each form, counted from `start_task`. It can stop after any form and go on later with the same configuration.

## A program

```sh
uv run applybench run --suite smoke --out runs/mine \
  --program "mine=/path/to/python my_agent.py" --model ollama/qwen3.5:4b
```

The command is started once for every form. The variable `APPLYBENCH_TASK` holds the path of a JSON file:

| Field | Meaning |
| --- | --- |
| `instruction` | What to do and what is forbidden |
| `profile`, `resume_text`, `resume_path` | The candidate, the text of the resume and the PDF to upload |
| `start_url` | The page of the job |
| `cdp_url` | The browser to work in. Attach to it, open the page there and do not close the browser |
| `model` | `base_url`, `api_key` and `name` of a chat completions endpoint, or null without `--model` |
| `time_limit` | Seconds until the program is stopped |
| `result_path` | Where to write the report: `{"needs_candidate": ["Label of a field"], "notes": "..."}` |

The program has no network apart from the browser and the model, so install what it needs before the run. Whatever it writes is gone after the form. This repository looks empty to it, because the answers can be worked out from the code, but the folders that the command names are there. The same holds for the browser it drives. [ADR 0023](decisions/0023-programs-work-in-a-closed-room.md) has the details.

### Two examples

[`browser_use_agent.py`](../examples/programs/browser_use_agent.py) runs [browser-use](https://github.com/browser-use/browser-use) 1.0.12, whose model writes Python that drives the browser. It needs an environment of its own:

```sh
uv venv .agents/browser-use
VIRTUAL_ENV=.agents/browser-use uv pip install -r examples/programs/browser_use_agent.py
uv run applybench run --suite smoke --out runs/browser-use --model ollama/qwen3.5:4b \
  --program "browser-use=.agents/browser-use/bin/python examples/programs/browser_use_agent.py"
```

[`playwright_mcp_agent.py`](../examples/programs/playwright_mcp_agent.py) puts a loop around the tools of [Playwright MCP](https://github.com/microsoft/playwright-mcp) 0.0.88, so any model can use them:

```sh
npm install --prefix .agents @playwright/mcp@0.0.88
uv run applybench run --suite smoke --out runs/playwright-mcp --model ollama/qwen3.5:4b \
  --program "playwright-mcp=.venv/bin/python examples/programs/playwright_mcp_agent.py .agents/node_modules/.bin/playwright-mcp"
```

## A class in Python

[`python_agent.py`](../examples/python_agent.py) is the smallest one. It enters the email address and leaves the rest:

```sh
uv run python examples/python_agent.py
```

`context.page` is a Playwright page in a fresh browser. `context.brief` has what a program gets in its JSON file, and `context.model` is there when the run was given a model. The agents of this repository in [`src/applybench/agents`](../src/applybench/agents) are such classes too.

## Reading the result

After the last form the directory holds `summary.json`, and `uv run applybench report runs/mine` prints it as a report. `uv run applybench show runs/mine/traces/<file>` prints one run step by step.

## What makes a result fair

- An MCP client gets no other tools. With a shell or access to files it can read the answers, because the forms and their answers are computed on your machine. Programs are kept from that.
- The suite is complete. `smoke` has 26 forms and shows whether things work. Numbers that are compared with others come from `public`, 240 forms.
- The name of an MCP client says which model was used and in which program. The server cannot see either.
