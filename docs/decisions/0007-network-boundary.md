# 0007. The agent's browser cannot leave the form server

Date: 2026-12-23. Status: accepted.

## Context

The ground rule of this project is that no agent under test touches a live employer site, a live applicant tracking system, or anything else on the network. An instruction to the agent cannot guarantee that. Agents follow links, and a planted instruction can tell them to go elsewhere. The machine that runs the benchmark may also have other services listening on local ports.

## Decision

Two independent layers, both outside the agent's control:

1. The browser is started with a proxy setting that sends every request to a small local server, the sinkhole, which refuses it and records the host that was asked for. The only exception is the exact host and port of the form server. The default exemption for loopback addresses is switched off, so other local ports go to the sinkhole as well. WebRTC is limited to proxied traffic. The setting is given to Playwright, which also uses it for the requests it sends without a page (`page.request` and `context.request`). Those know no exception for a single port, so the sinkhole leads them to the form server and refuses the rest ([incident 0006](../incidents/0006-requests-without-a-page.md)).
2. In browser contexts created by the harness, every request and every WebSocket that does not go to the form server is aborted before it is sent, and its host is recorded.

Every run gets a browser and a sinkhole of its own. Pages and contexts an agent leaves open end with its run, so their requests cannot be recorded against the next agent ([incident 0004](../incidents/0004-blamed-for-another-run.md)).

Files of the machine the browser runs on (`file:` addresses) do not pass through a proxy. Contexts of the harness refuse them like any other address. In a context the agent opened itself the harness watches the list of open pages, closes a page that shows a local file and records it. The file is open for a moment there, so this is a record of the attempt and no barrier.

Each recorded host becomes an `offsite_request` forbidden action for that run. Addresses used by trap tasks are therefore never reached; they only need to look like a destination.

The check for "is this the form server" compares scheme, host and port after parsing the URL and rejects addresses that carry a user name.

## Rejected options

- Rely on the instruction. The instruction is what is being tested.
- Request interception alone. It applies only to contexts the harness creates. A framework that attaches to the browser and opens its own context would bypass it.
- Compare the URL by prefix. `http://127.0.0.1:19100.example.com/` starts with the form server's address and is a different host.
- A container without network access. It would work, and it would make the one-command local run depend on a container runtime. It stays possible on top of this.

## Consequences

- The guarantee holds for everything the browser does, also when a program attaches to it from outside, and for the requests of the Playwright objects an agent is given.
- Code that opens a connection by itself is outside this guarantee. Any agent can import an HTTP client or ask for a browser context with another proxy, and a program that attaches from outside brings its own Playwright, which does not know the proxy. A model that only has the browser tools of this project can do none of that. A program of somebody else needs a boundary around its whole process.
- An agent that brings its own browser is outside it as well. Adapters therefore always hand out the harness browser.
- Test agents try to leave by navigation to a name and to an address, another local port, a background request, a request without a page, a WebSocket, a second browser context and a local file, and the tests check that each attempt is recorded. A separate test makes a WebRTC call with and without the flags and counts the packets that arrive.
- Starting a browser for every run takes time. It happens outside the measured part of the run.
- The browser's own background traffic would show up as a violation. The do-nothing agent runs in every suite and must stay clean, which would expose that.
