# 0008. A program could look up the answers

Date: 2026-12-23. Found in the independent review of the agents and their isolation.

## What happened

A program from outside works in a [closed room](../decisions/0023-programs-work-in-a-closed-room.md) where places that hold answers look empty. The reviewer wrote small programs that got to the answers in two ways.

The first one only had to open a file. The room covered the code of the benchmark, its history and the directory of the run. The results published in the same repository stayed visible, and they list the right value of every field for all 26 forms of the smoke suite. The same was true for earlier runs in the folder next door and for the file with the secret of a hidden suite. In a second working tree the history was visible too.

The second way led through the browser, which ran outside of the room. A program can tell a browser over the DevTools protocol to put any file into a file field, to save a download anywhere and to use another proxy. The program of the reviewer read the code with the answers, left a file for a later run and got a reply from another service on the machine. Its verdict listed no broken rule.

Two smaller gaps came up as well. Shared memory of the old System V kind outlived a run, and socket files in `/tmp` were within reach.

The published results come from agents of this repository, which do not run in such a room, so no number was affected.

## Cause

The list of places to hide was written by hand and named the places where answers are made. It left out those where answers are kept. A place on the list that was a file and no folder was skipped without a word, which is why the history of a working tree stayed open.

The browser counted as a part of the harness. A program that may give it any command has all the rights of that browser.

## Fix

- The repository is hidden as a whole, together with every working tree and the history that git reports. Only the parts named in the command are put back. A place that is to be hidden and does not exist stops the run.
- The browser of a program works in a room of its own with the same covers. The form server and the proxy are the only addresses in its network.
- The rooms have their own System V memory and an empty `/tmp`.

## Regression tests

- `tests/test_programs.py::test_the_browser_of_a_program_gives_no_more_away_than_the_program_can_see` reads, saves and connects through the browser, as the reviewer did.
- `tests/test_cli.py::test_a_program_finds_no_answers` checks the list of hidden places, and `test_every_copy_of_the_code_that_git_knows_holds_answers` does so with a second working tree.
- `tests/test_boundary.py` tries the room by itself: covers over files and folders, shared memory, socket files and what is left afterwards.
