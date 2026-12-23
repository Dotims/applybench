# 0005. A container started, and a form lost its scripts

Date: 2026-12-23. Found while the checks of a later change were running.

## What happened

The agent that has the answer key must get every task right. In one run it waited 30 seconds for a list of towns that never came. In a test that ran at the same time, a button did nothing when it was pressed. Both forms were fine, and both checks passed when they were repeated.

The two pages had lost one of their scripts on the way. Whenever a network interface of the machine comes or goes, Chromium drops the requests that are waiting for a connection, even when they go to the same machine. Every start and every stop of a Docker container is such a moment.

A lost script would have cost an agent the answers it could no longer give. It could also have hidden something. If the lost script was the one that reports changes, the harness asked the page for its final report, nobody heard the question, and the run passed as complete. A forbidden consent ticked on that page would have gone unseen.

No published result was affected. Only scripted agents had run until then.

## How it was noticed

The kernel log showed containers of another project starting and stopping in the same seconds. To test the suspicion without touching the network of the machine, the forms were opened in a network namespace of their own. In a calm network 40 page loads lost nothing. While an interface was added and removed twice per second, 10 of 40 pages lost at least one script and 2 did not open at all. Every one of these requests failed with `net::ERR_NETWORK_CHANGED`.

## Cause

Nothing on a page asked again for a script, a style sheet or a list of options that did not arrive. Only the reports of changes were sent again. The final check sent an event to the page and did not look whether anything on the page was listening.

## Fix

- A page asks again for a script, a style sheet or an answer from the server that got lost. The scripts still run in their order and before the page counts as loaded.
- The final check fails when a page holds a form and nothing on it records changes. The record of that run is then reported as incomplete.
- A page cannot ask again for itself. When a whole page gets lost this way, the run is thrown away and started again, at most twice. This happens whatever the agent has done so far, so it favours nobody, and the summary says how often it happened.

With the fix the browser still dropped 22 requests for scripts and style sheets in the same experiment. All 36 pages that opened worked. The other 4 of the 40 got lost as a whole, which is what the last point is for.

## Regression tests

- `tests/test_lost_requests.py::test_forms_work_while_network_interfaces_come_and_go` repeats the experiment. It is skipped on systems that give users no network namespace.
- `tests/test_lost_requests.py::test_a_form_works_when_every_request_got_lost_once` and `test_the_resume_is_read_when_the_first_answer_got_lost` drop each request once.
- `tests/test_lost_requests.py::test_a_form_without_its_recorder_does_not_pass_for_an_untouched_one` ticks every consent on a page without its recorder.
- `tests/test_lost_requests.py::test_a_run_that_lost_a_page_is_started_again`
