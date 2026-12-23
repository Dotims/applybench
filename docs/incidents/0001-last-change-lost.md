# 0001. The first end-to-end run lost the required consent

Date: 2026-12-23. Found during the first end-to-end run of the vertical slice.

## What happened

The oracle agent, which enters the answer key through the real form, scored 98.9% field accuracy on the smoke suite. It must score 100%. In one of its six runs the required consent was judged as not given. The rule-based agent lost the same consent in four of six runs.

## How it was noticed

The specification says the oracle has to be perfect on every task. The first run printed 98.9% for it, so the benchmark was wrong somewhere before any agent result could be trusted.

## Causes

Two separate bugs produced the same symptom, and the first fix removed only one of them.

1. The harness closed the browser too early. The form page sends each change to the server with an asynchronous request, and the harness closed the browser context as soon as the agent returned. When ticking a box was the agent's last action, the request carrying that change was still in flight and was cancelled with the context. The grace period on the server (wait for a short silence before judging) could not help, because the request had already been destroyed on the client side. This explained the oracle's lost consent and one of the rule-based agent's.

2. The consent checkboxes had a dangling label reference. In forms that label their controls with `aria-labelledby`, the checkbox template pointed at an element id that was never rendered. The oracle addresses fields by name and was not affected. The rule-based agent reads labels the way assistive technology does, got an empty label for all three consents, and left the required one unticked. After the first fix it still failed on every form of this labelling variant, which is how the second cause was found.

## Fixes

1. The harness tracks requests in flight for the whole browser context and closes it only after 200 ms with none pending (5 s limit). The harness does this itself, so it holds for every adapter that uses the harness browser, whatever the agent does last.
2. The checkbox label element now carries the referenced id. The label reader used by the model-free agents also falls back to the wrapping label when an ARIA reference resolves to nothing.

## Regression tests

- `tests/test_end_to_end.py::test_the_last_change_before_the_browser_closes_is_not_lost` runs the rule-based agent on the smoke suite and checks that the required consent, its last action, is on in every run.
- `tests/test_end_to_end.py::test_the_oracle_is_perfect_on_every_task` covers the same path for the oracle.
- `tests/test_arena.py::test_every_label_reference_in_the_form_resolves` renders 60 forms and checks that every `for`, `aria-labelledby` and `aria-describedby` points at an element that exists.

## What it changed in the design

A perfect oracle stays a gate for every task family. It is not enough on its own: the oracle bypasses labels, so a form can be broken for every label-reading agent while the oracle stays perfect. Each family therefore also gets a markup check, and the rule-based agent's results are read as a second signal about the forms themselves.
