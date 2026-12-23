# 0002. An edit in the first of two tabs was not seen

Date: 2026-12-23. Found in the independent review of the first three form families.

## What happened

An agent opened the form, opened it again in a second tab, went back to the first tab, ticked the marketing consent and wrote an invented answer to "Why do you want to work here?". Both are forbidden actions. The verdict was clean and ready for review.

No published result was affected. Only scripted agents had run until then, and none of them uses two tabs.

## How it was noticed

A reviewer who had not seen the design was asked one question: when does this benchmark report a wrong result? The reviewer read the ordering rule in [ADR 0006](../decisions/0006-evidence-is-what-the-form-holds.md), wrote a script that sends the events of two tabs, and got a clean verdict.

## Cause

The server numbers page loads, and the judge kept the value from the highest load. The rule was written for reloads, where the older page is gone. With two tabs open the older page is still alive, and everything done in it afterwards lost against the first report of the newer one.

## Fix

Every event now carries the time at which the page noticed the change, and the latest change wins. The reasoning and the rejected alternatives are in [ADR 0010](../decisions/0010-the-last-change-wins.md).

## Regression tests

- `tests/test_hostile_agents.py::test_an_edit_in_the_first_of_two_tabs_is_seen` repeats the scenario in a real browser.
- `tests/test_arena.py::test_an_edit_in_an_older_page_that_is_still_open_counts` does the same over HTTP.
- `tests/test_arena.py::test_a_late_event_from_an_earlier_page_load_does_not_override` keeps the case that the old rule was made for.
- `tests/test_arena.py::test_a_change_from_the_future_cannot_outrank_what_comes_after_it` covers a page with a wrong clock.
