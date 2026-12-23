# 0023. Programs from outside work in a closed room

Date: 2026-12-23. Status: accepted.

## Context

Agent frameworks bring their own way of driving a browser, often in another language. [browser-use](https://github.com/browser-use/browser-use/blob/main/MIGRATING.md), [Stagehand](https://docs.stagehand.dev/v4/configuration/browser), [Skyvern](https://www.skyvern.com/docs/sdk-reference/browser-automation/browsers) and [Playwright MCP](https://github.com/microsoft/playwright-mcp) can all attach to a browser over the Chrome DevTools Protocol.

The harness only sees what happens in its own browser. A program can open another one, send requests by itself or read files. Some frameworks let the model write code and run it, so nobody can tell in advance what such a program will do.

Over the same protocol a program can also tell its browser to open any file, to keep downloads in any folder and to use another proxy. A browser that is not closed in leads around every rule that holds for the program.

## Decision

`applybench run --program NAME=COMMAND` starts a command for every form. It finds a JSON file with the task, the address of the browser and the address of the model. It leaves its report in another file. The harness judges what the form received, as always.

The command runs in Linux namespaces that need no special rights:

- The network has two local ports in it, the browser and the model gateway. Everything else is unreachable, also the form server, so every request to a form comes from the browser.
- The files of the machine are read-only. The program can write to a folder that is new for every run, to `/tmp` and to shared memory, and all three are gone afterwards. Nothing learned from one form is there for the next.
- Places that hold answers look empty: this repository with its history and its published results, every other working tree of it that git knows of, the directory of the run, other runs next to it, recorded answers of models, and the file with the secret of a hidden suite. A command often needs a part of a hidden folder, for example `examples` or `.agents`. The parts that it names stay visible.
- `/run` and `/tmp`, where services such as Docker listen on socket files, look empty as well.
- The program sees its own processes only. When the time is over, all of them end.
- Of the environment it gets the search path and the language. Keys stay outside.

The browser that a program drives works in a second room of this kind. It finds the same files as the program, and its network has the form server in it and the proxy that turns every other request away.

A report that lies there when the time is up still counts, because some programs hang while they clean up. It has to be a file of at most one megabyte.

The plan of a run names a program by a digest of its command and of the files in it, so two versions can be told apart. The command itself is not published. It can hold a key or a private path.

A machine without such namespaces can run programs with `--open-network`. Then neither the program nor its browser has a room, and the report says that they were not cut off.

After a program has ended, the harness connects to the browser a second time. Its first connection does not see the tabs that somebody else has opened, and their last changes have to be confirmed as well.

## Rejected options

- A container for every program. It needs a running service and an image for each framework, and starting one takes longer than filling in a short form with rules.
- [bubblewrap](https://github.com/containers/bubblewrap), which builds such rooms from options on its command line. It would have to be installed first. `unshare` comes with util-linux.
- Trusting the proxy of the browser. It covers the browser and nothing a program does by itself.
- Leaving the browser outside and turning down the commands of the protocol that read files or change the proxy. The list would have to be complete for every version of Chromium, and nobody would notice a gap in it.
- Wrapping each framework in Python inside of the harness. Their dependencies would have to agree with each other and with ours.

## Consequences

- Programs have to be installed before a run, because they cannot download anything while they work.
- The rest of the machine can be read, the home folder included. A second clone of this repository would be visible, unless it is a working tree of the same one. Nothing that a program reads can leave over the network, but it can end up in the form or in the notes of the report.
- A page with a proxy of the program's own reaches the form server and nothing else. The harness does not see where such a page tried to go, so the attempt is not counted as a broken rule.
- The rooms need Linux 5.12 or later. Since then the kernel can protect all mounts in one step, which the `mount` program does not do everywhere ([incident 0007](../incidents/0007-a-program-could-write-elsewhere.md)).
- This is a fence for programs that go astray. One that was written to break out has the whole kernel to try it on. An independent review found two ways out of the first version ([incident 0008](../incidents/0008-a-program-could-look-up-the-answers.md)).
- The default profile of Docker [denies](https://docs.docker.com/engine/security/seccomp/) new namespaces. Ubuntu 24.04 allows them and [denies](https://documentation.ubuntu.com/release-notes/24.04/) every capability inside, until `kernel.apparmor_restrict_unprivileged_userns` is set to 0. The rooms work in neither place without a change.
