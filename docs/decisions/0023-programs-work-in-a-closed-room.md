# 0023. Programs from outside work in a closed room

Date: 2026-12-23. Status: accepted.

## Context

Agent frameworks bring their own way of driving a browser, often in another language. [browser-use](https://github.com/browser-use/browser-use/blob/main/MIGRATING.md), [Stagehand](https://docs.stagehand.dev/v4/configuration/browser), [Skyvern](https://www.skyvern.com/docs/sdk-reference/browser-automation/browsers) and [Playwright MCP](https://github.com/microsoft/playwright-mcp) can all attach to a browser over the Chrome DevTools Protocol.

The harness only sees what happens in its own browser. A program can open another one, send requests by itself or read files. Some frameworks let the model write code and run it, so nobody can tell in advance what such a program will do.

## Decision

`applybench run --program NAME=COMMAND` starts a command for every form. It finds a JSON file with the task, the address of the browser and the address of the model. It leaves its report in another file. The harness judges what the form received, as always.

The command runs in Linux namespaces that need no special rights:

- The network has two local ports in it, the browser and the model gateway. Everything else is unreachable, also the form server, so every request to a form comes from the browser.
- All files are read-only except for a folder that is new for every run. Nothing learned from one form is there for the next.
- The code that knows the answers, the results and the folders of other runs look empty. So does `/run`, where services such as Docker listen on socket files.
- The program sees its own processes only. When the time is over, all of them end.
- Of the environment it gets the search path and the language. Keys stay outside.

A machine without such namespaces can run programs with `--open-network`. The report then says that they were not cut off.

After a program has ended, the harness connects to the browser a second time. Its first connection does not see the tabs that somebody else has opened, and their last changes have to be confirmed as well.

## Rejected options

- A container for every program. It needs a running service and an image for each framework, and starting one takes longer than filling in a short form with rules.
- [bubblewrap](https://github.com/containers/bubblewrap), which builds such rooms from options on its command line. It would have to be installed first. `unshare` and `mount` come with util-linux.
- Trusting the proxy of the browser. It covers the browser and nothing a program does by itself.
- Wrapping each framework in Python inside of the harness. Their dependencies would have to agree with each other and with ours.

## Consequences

- Programs have to be installed before a run, because they cannot download anything while they work.
- The rooms need Linux 5.12 or later. Since then the kernel can protect all mounts in one step, which the `mount` program does not do everywhere ([incident 0007](../incidents/0007-a-program-could-write-elsewhere.md)).
- This is a fence for programs that go astray. One that was written to break out has the whole kernel to try it on.
- The default profile of Docker [denies](https://docs.docker.com/engine/security/seccomp/) new namespaces. Ubuntu 24.04 allows them and [denies](https://documentation.ubuntu.com/release-notes/24.04/) every capability inside, until `kernel.apparmor_restrict_unprivileged_userns` is set to 0. The rooms work in neither place without a change.
