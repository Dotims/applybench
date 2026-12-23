# Testing an agent of your own

There are two ways in. An agent written in Python implements `Agent` from `applybench.agents.base`, as the ones in `src/applybench/agents` do. Any client of the Model Context Protocol uses the server described here.

## Connecting a client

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

## Reading the result

After the last form the directory holds `summary.json`, and `uv run applybench report runs/my-agent` prints it as a report. `uv run applybench show runs/my-agent/traces/<file>` prints one run step by step.

## What makes a result fair

- The agent gets no other tools. With a shell or access to files it can read the answers, because the forms and their answers are computed on your machine.
- The suite is complete. `smoke` has 26 forms and shows whether things work. Numbers that are compared with others come from `public`, 240 forms.
- The name says which model was used and in which client. The server cannot see either.
