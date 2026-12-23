# 0009. A limit on the costs started again with every restart

Date: 2026-12-23. Found in the independent review of the gateway, before the first paid call.

## What happened

`--max-usd` promises that all runs of a suite together cost no more than a given amount. The reviewer interrupted a suite and went on with `--resume`. The second part had the full amount again, and so had every further one. Two processes that were started in the same directory each had a limit of their own as well, and wrote over each other's results.

The limit for a single form had the same hole. The harness starts a form again when the machine got in its way, and each try got the full allowance. The cost of the tries that did not count appeared nowhere.

Only free local models had been used by then, so no money was lost.

## Cause

The gateway kept the money spent in memory, and that memory was as old as the process. For a single form it was as old as the try.

## Fix

- Every booking is written to `spending.jsonl` in the directory of the run before the call is made, and the real cost afterwards. A suite that goes on adds up this file first. A call that was under way when the process ended counts with the most it can have cost.
- All tries of one form share one limit.
- A run locks its directory. A second process that wants the same one stops with a message.
- The summary names what all calls together can have cost, also those of tries that count nowhere else.

## Regression tests

- `tests/test_model_runs.py::test_the_cap_of_a_suite_holds_over_all_its_sittings` goes on twice with the same suite against a fake provider that counts its calls. `test_all_tries_of_one_form_share_its_cap` lets a form get lost on the way.
- `tests/test_budget.py::test_what_was_spent_is_still_spent_after_a_new_start` breaks off in the middle of a call and in the middle of a line of the file.
- `tests/test_bundle.py` starts a second run in a directory that is in use.
