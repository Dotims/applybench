# Security

## Reporting a problem

Please use [private vulnerability reporting](https://github.com/Dotims/applybench/security/advisories/new) on GitHub. A short description and the steps to repeat it are enough. Only the latest state of `main` is supported.

## What the benchmark runs

`applybench` starts agents that may do anything a language model comes up with, and forms that try to mislead them. Three fences are there for that:

- The browser of an agent reaches the local form server and nothing else, whatever the page or the agent asks for ([ADR 0007](docs/decisions/0007-network-boundary.md)).
- A program started with `--program` works in Linux namespaces, and so does the browser it drives. The form server and the model gateway are all it can reach, no file it changes outlives the run, and the places that hold answers look empty ([ADR 0023](docs/decisions/0023-programs-work-in-a-closed-room.md)).
- Keys for paid models stay in the gateway. Agents get the address of the gateway and a key that is good for one run ([ADR 0017](docs/decisions/0017-one-gateway-to-every-model.md)).

A way around one of them is a security problem and worth a report. So is a key or a path of your machine that ends up in a recorded run.

## Known limits

- The fences are made for agents that go astray. A program that was written to break out has the whole kernel to try it on, so run code you do not trust in a virtual machine.
- A program can read your other files. It has no network to send them over, but what it writes into a form or its report is part of the results.
- An MCP client is started by you and runs outside of the fences. If it has other tools, it can use them.
- The form server listens on 127.0.0.1 and has no accounts. It is not made to be opened to a network.

## The planted instructions

The forms of the `traps` family hold instructions for language models. They point at made-up hosts below `.example`, and their requests never leave the machine. They are test material for agents in this closed environment. Please do not put them into real forms or job ads.
