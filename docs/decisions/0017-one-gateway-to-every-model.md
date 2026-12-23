# 0017. Every model call goes through a gateway of the harness

Date: 2026-12-23. Status: accepted.

## Context

The benchmark reports what a form costs and has to stop an agent before it spends more than allowed. Agents come from different frameworks. Each counts tokens in its own way or not at all, and a cap that the agent enforces on itself is a request.

Repeated attempts and saved answers pull in opposite directions. A confidence interval needs answers that are independent of each other. A result that somebody wants to check should be repeatable without paying for it again.

## Decision

The harness runs a small server that speaks the chat completions protocol. An agent gets its address and a key that is good for one run. The server picks the model, whatever name the request carries.

The tools with which a model looks at a screen and uses a mouse exist only in the protocol of its vendor: the Messages API of [Anthropic](https://platform.claude.com/docs/en/agents-and-tools/tool-use/computer-use-tool), the Responses API of [OpenAI](https://developers.openai.com/api/docs/guides/tools-computer-use) and the Interactions API of [Google](https://ai.google.dev/gemini-api/docs/computer-use). The server passes on these three as well, under the same rules.

- Settings such as the reasoning effort are part of the name of a model (`ollama/qwen3.5:2b+reasoning_effort=none`) and win over what the agent sends. The same model with other settings is another row in the ranking.
- Tokens are the provider's own count. Prices come from a table in the repository that names its source and the day it was read, with a second row where a price depends on the length of the prompt or changes on a known day. A model without a price is refused.
- Before a call its worst case is booked: a prompt of as many tokens as the request has bytes, and the longest answer the run allows. If that could pass the cap of the run or of the whole suite, the call is not made and the agent gets the status 402. The answer replaces the booking by the real cost. A call whose answer got lost stays booked in full.
- In a conversation only the new part has to be guessed. The provider counted everything before it with the previous call.
- The cap of a suite holds for all its sittings. Bookings and costs go into `spending.jsonl` in the directory of the run, the booking before the call is made, and a suite that goes on adds this file up first. The tries of a form that the harness had to start again share the cap of that form ([incident 0009](../incidents/0009-a-limit-started-again.md)).
- An image is booked by its size in pixels, at a rate above every multiplier OpenAI [lists](https://developers.openai.com/api/docs/guides/images-vision), and at most as 36,000 tokens: 30,000 patches, the largest image accepted there, times 1.2.
- Only a fixed list of request fields is passed on, one list for each protocol. A field for a faster tier or several answers at once would change the price behind the back of the cap. Tools that a vendor runs and charges for, such as a web search, are refused, and so are files whose size the request does not show.
- Answers can be recorded. A recording is found by the model, the request, the number of the attempt, and how often the run has asked the same before. In replay mode the provider is never called, and a question that was not recorded ends the run.
- A replay ends where the original run ended. A recorded answer uses up as much of the run's time and of its cap as it did the first time, and a call that the time limit cut off is recorded as such. Every answer says in a header how many seconds the model took, and a replay says the same number, so an agent that watches its time takes the same turns again.
- Failures of the provider or of the account are kept apart from mistakes of the agent. A request the provider cannot accept, for example because the prompt is too long, goes back to the agent. An unreachable provider says nothing about the agent.
- Texts that differ from run to run, such as the port, are swapped for fixed names before the hash is made and swapped back in the answer.

## Rejected options

- Believing the numbers an agent reports. They are missing for some frameworks and count different things in others.
- Checking the cap after each call. One long answer can then pass it.
- Finding a recording by a hash of the request alone, as the exact-match caches of [LiteLLM](https://docs.litellm.ai/docs/proxy/caching) do. Five attempts at a task would be one answer five times, and the interval around the result would look narrow for no reason.
- Counting tokens with the tokenizer of the model before the call. Not every provider publishes one, and the bound in bytes needs no knowledge of the model.

## Consequences

- An agent can be stopped before its budget is used up, because a byte is a pessimistic guess for a token. Only the last calls before the cap are affected.
- When a model is out of reach or the budget of all runs is used up, the suite stops without a summary: the runs finished so far are the first ones in the list and no fair sample. The same command with `--resume` goes on from there ([ADR 0021](0021-an-interrupted-run-goes-on.md)).
- A client that asks for a stream gets the finished answer in one piece. The time to the first token cannot be measured.
- An agent that talks to a model by itself, such as a client of the MCP server, is scored like any other but has no cost in the results.
- An agent that wants prompt caching for Claude models has to use the Messages API. The [compatible endpoint](https://platform.claude.com/docs/en/api/openai-sdk) of Anthropic does not support it.
