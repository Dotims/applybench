# 0022. Agents from outside come over MCP

Date: 2026-12-23. Status: accepted.

## Context

An agent that is written in Python can implement the interface of this repository. Assistants, editors and closed products cannot. Many of them are clients of the [Model Context Protocol](https://modelcontextprotocol.io), which gives a model tools that run in another process.

## Decision

`applybench mcp` is a server for such a client. It offers `start_task`, the seven browser tools that the plain agent `loop` has, and `finish_task`. The client starts it as a process of its own and talks to it over standard input and output.

- A run begins when the client calls `start_task`. The time before that does not count.
- `finish_task` takes what every agent hands back: the fields that are left for the candidate, and notes. The answer says how many forms are left and nothing about how well the form was filled in.
- The browser, the form server, the network boundary, the judge and the trace are the same as for every other agent.
- A client that leaves in the middle can come back. The form it had open is started again, and finished ones are kept ([ADR 0021](0021-an-interrupted-run-goes-on.md)).
- Steps that a client asks for at the same time are done one after the other.

The server is built on the lower layer of the official Python SDK. The upper layer derives the description of a tool from a Python function, and these tools have their descriptions already.

## Rejected options

- Serving over HTTP. It needs a port, a token and a defence against web pages that talk to local ports. A client on the same machine has no use for it.
- Giving the client the address of the browser instead of tools. That is the way for programs, which can be put behind the network boundary as a whole. The client of an MCP server runs outside of it.
- Telling the client its result after each form. An agent with a memory could then learn the forms of the public suite.

## Consequences

- The cost of these agents is unknown, because the harness does not see their model. Which model it was is the word of whoever ran it.
- An agent that can also read files or run commands on the same machine can find the answers: they are computed from the seed by the code that is installed there. Such a result proves nothing. For a fair one the client gets these tools and no others.
- The interface of a client is part of what is measured, for example how much of a long conversation it keeps.
