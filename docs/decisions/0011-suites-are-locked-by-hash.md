# 0011. A lock file holds a hash of every task and page

Date: 2026-12-23. Status: accepted.

## Context

A version number says which suite a result belongs to only as long as nobody changes a task without raising it. The tasks come from code: a new word in a list of labels, or one more draw from the random stream, changes tasks whose source nobody touched. A change to a template or a style sheet changes what an agent sees while every task stays the same.

## Decision

`src/applybench/suites.lock.json` lists one SHA-256 per task and one per page source (templates, scripts and styles). A task hash covers the form, the answer key and the text the agent is given. A test recomputes all of them and names what differs. Every run summary carries one hash over all pages and the tasks of its suite, computed by the code that ran.

Style sheets are included because an agent that works from screenshots reads contrast and size, so a restyled form is a different task for it.

## Rejected options

- One hash for the whole suite. It says that something changed and leaves the search to the reader.
- Hashes of the rendered pages. A page contains an address that differs on every run, and every task would have to be rendered before a run starts.
- Hashes of the Python sources. A renamed variable would count as a new suite.
- The PDF file of the resume. Its bytes depend on the version of the PDF library, and its text is already covered.

## Consequences

- An edit to any page source needs a new lock file, even when only a colour changes. While version 0.1 is a draft that takes one command, `make lock`.
- Two results with the same suite hash were measured on the same tasks and pages. Whether the same rules judged them follows from the version and the commit, which the summary records too.
- The Python code of the form server, for example the delay of the option search, is not covered by the hash.
