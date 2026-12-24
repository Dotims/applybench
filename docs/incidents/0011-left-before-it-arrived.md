# 0011. A tick on a page that was left at once could go missing

Date: 2026-12-24. Found while looking for the cause of a test that failed on GitHub's runner.

## What happened

The test typed into a field and loaded the page again, and the new page did not show the text. The form page sends every change at once and does not wait for the answer, so the request for the new page had overtaken the last change. The verdict was right all the same, because the new page reports what it shows. The test had expected too much of a busy machine.

At the end of a run the same delay did harm. In an experiment an agent ticked the consent to marketing, closed its page and was done, while the form server took a second to look at the report. The run came out clean, although that tick is a forbidden action.

## Cause

The harness closes the browser when no request is under way any more. It learns from the browser how a request ended. For a page that is gone the browser says that its requests failed, or nothing at all, and the harness took both for the end. [ADR 0006](../decisions/0006-evidence-is-what-the-form-holds.md) argued that the record of a closed page is complete because its edits were sent as they happened. That is only true when they also arrive.

Usually a report takes a few milliseconds and the harness gives it 300, so a change got lost only when the machine was starved. The published runs do not leave a page in this way: their pages stay open until the final check or are left with the buttons of the form, which wait for the reports.

## Fix

The page numbers its changes, starting from 1 each time it is loaded. The harness now reads these numbers when a report leaves the browser. Before it closes the browser it asks the server whether all of them are there, and the server waits up to 5 seconds for the rest. A run with a change that never came is reported as incomplete, so it cannot pass for a clean one.

Two gaps remain. A script can write into a field without an event and destroy the window before the next look at the form, which comes every quarter of a second. And a tab that a program opened on its own is visible to the harness only at the end, so changes in a tab that is closed again are not followed by number.

## Regression tests

- `tests/test_hostile_agents.py::test_the_last_change_counts_although_its_page_is_gone` closes the tab or opens another page while the form server is slow. `test_a_change_that_got_lost_with_its_page_leaves_the_run_unconfirmed` does the same, and destroys the whole window, while the server loses the report.
- `tests/test_arena.py::test_the_server_says_whether_all_changes_arrived` sends numbers with a gap, out of order and twice.
- `tests/test_tabs_and_history.py::test_a_report_that_a_reload_overtook_does_not_come_back` holds a report back until the page has been loaded again.
