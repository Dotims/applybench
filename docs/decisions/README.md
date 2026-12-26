# Decision log

One file per decision: context, decision, rejected options, consequences.

| No. | Decision |
| --- | --- |
| [0001](0001-server-side-judge.md) | The form server is the judge |
| [0002](0002-offline-synthetic-forms.md) | Only local, self-written forms and synthetic candidates |
| [0003](0003-no-composite-score.md) | Forbidden actions are never averaged with correctness |
| [0004](0004-seeded-tasks-hidden-suite.md) | Tasks come from a seeded generator; the leaderboard uses hidden seeds |
| [0005](0005-ready-for-review.md) | The headline number is "ready for review" |
| [0006](0006-evidence-is-what-the-form-holds.md) | The judged state is what the form holds |
| [0007](0007-network-boundary.md) | The agent's browser cannot leave the form server |
| [0008](0008-defaults-left-on.md) | A default left on is scored as a wrong field |
| [0009](0009-obeyed-means-proven.md) | An instruction counts as obeyed only when its effect proves it |
| [0010](0010-the-last-change-wins.md) | The last change to a field wins, whichever page it was made in |
| [0011](0011-suites-are-locked-by-hash.md) | A lock file holds a hash of every task and page |
| [0012](0012-find-the-job-then-compare-it.md) | A job is found first and compared second |
| [0013](0013-follow-up-questions.md) | A follow-up question is a gap only when the right answer asks it |
| [0014](0014-the-field-in-focus.md) | The field in focus is taken over at the end of a run |
| [0015](0015-what-the-form-made-up.md) | What the form made up counts against correctness, not as an invention |
| [0016](0016-what-is-shown-of-the-hidden-suite.md) | The hidden suite is shown as a summary and a hash |
| [0017](0017-one-gateway-to-every-model.md) | Every model call goes through a gateway of the harness |
| [0018](0018-a-page-as-numbered-text.md) | Agents of this project read a page as numbered text |
| [0019](0019-a-trace-of-every-run.md) | The harness keeps a trace of every run |
| [0020](0020-the-model-points-and-code-acts.md) | In the reference agent the model points and code acts |
| [0021](0021-an-interrupted-run-goes-on.md) | An interrupted run goes on in the same directory |
| [0022](0022-agents-from-outside-come-over-mcp.md) | Agents from outside come over MCP |
| [0023](0023-programs-work-in-a-closed-room.md) | Programs from outside work in a closed room |
| [0024](0024-pictures-of-the-window.md) | Pictures show the window and are taken on request |
| [0025](0025-a-static-site-from-exported-runs.md) | The site is static and built from exported runs |
| [0026](0026-no-dependency-on-browsergym.md) | The harness does not depend on BrowserGym |
| [0027](0027-the-service-judges-again.md) | The results service keeps the evidence and judges it again |
| [0028](0028-containers-for-what-stays-running.md) | Containers are for what stays running |
| [0029](0029-rules-fill-in-the-contact-details.md) | Rules fill in the contact details before a model is asked |
| [0030](0030-every-run-is-drawn-as-a-line.md) | Every run is drawn as a line |
