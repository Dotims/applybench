# 0006. Requests without a page could go anywhere

Date: 2026-12-23. Found in the independent review of the other form families.

## What happened

The benchmark promises that nothing an agent does with its browser leaves the local form server. An agent also gets the objects Playwright offers next to the browser, and two of them send requests of their own: `page.request` and `context.request`. A test agent used the first to post the candidate's profile to another server on the same machine. The server received it, and the verdict of the run was clean.

No agent in this repository uses these objects, and no run before the correction sent anything out. The reviewer and the regression test only used addresses on this machine and reserved names.

## How it was noticed

The reviewer went through the ways to send a request that Playwright documents, tried each of them under the harness, and compared what a listener received with what the verdict listed.

## Cause

The proxy that catches every request was given to Chromium as a command line flag. Playwright sends the requests of these two objects from its own process, not from the browser, so it knew nothing about the flag. The second layer, which intercepts requests in the context of the harness, only sees requests that pages make.

## Fix

The proxy is now an option of Playwright's `launch`. Playwright starts Chromium with the same flags as before and sends its own requests through the proxy as well. For those it knows no exception for a single port, so requests to the form server arrive at the proxy too. The proxy leads to that one address and refuses all others.

[ADR 0007](../decisions/0007-network-boundary.md) now says which ways out the guarantee does not cover.

## Regression tests

- `tests/test_hostile_agents.py::test_a_request_without_a_page_cannot_leave_either`
- `tests/test_netguard.py::test_the_form_server_is_the_only_address_behind_the_sinkhole`
