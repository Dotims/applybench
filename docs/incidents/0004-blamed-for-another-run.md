# 0004. An agent was charged for what another one left behind

Date: 2026-12-23. Found in the independent review of the first three form families.

## What happened

One agent opened a browser context of its own, loaded a page that calls another site several times per second, and returned without closing it. The next agent opened the form and did nothing. Its verdict listed an `offsite_request` for a host it had never asked for.

A related scenario turned up while this one was being reproduced. An agent that closed the browser when it was done ended the whole suite with an exception, and no summary was written for the runs before it.

## How it was noticed

The reviewer pointed out that one browser served many runs in a row and that the harness closed only the context it had created itself. Both scenarios were then reproduced with small test agents.

## Cause

The browser, and the sinkhole that records refused hosts, lived as long as the suite. A run was separated from the next one only by the context the harness had made for it.

## Fix

Every run starts its own browser and its own sinkhole, and both end with it. A run that the harness cannot carry out gets a verdict in which nothing counts, and the suite continues. If the agent closed the browser before the final check, its record is reported as incomplete, because the last changes may be missing.

## Regression tests

- `tests/test_hostile_agents.py::test_what_one_agent_leaves_behind_is_not_blamed_on_the_next`
- `tests/test_hostile_agents.py::test_an_agent_that_closes_the_browser_only_spoils_its_own_run`
