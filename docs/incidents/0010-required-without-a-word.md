# 0010. Some required questions did not say so

Date: 2026-12-23. Found in the independent review of the agents.

## What happened

Many forms mark a required question with a star. The star is hidden from assistive technology, and the field itself carries the mark `aria-required` in its place. Groups of radio buttons, pairs of month and year, and file fields had the star only. A screen reader, or an agent that reads the page the way a screen reader does, could not know that these questions had to be answered.

This concerned 59 of the 240 forms of the public suite and 9 of the 26 forms of the smoke suite.

## How it was noticed

The reviewer compared what a person sees on every form with what the agents of this project get to read. The automatic accessibility check had passed on all of them, because a missing mark is no error it can find.

## Cause

HTML has no attribute for a required group, and `aria-required` is not allowed on a file field or on a plain group. The template left the mark out there without saying it in words.

## Fix

These questions now have the word "required" next to the star, for assistive technology only. The pages have changed, so the suites have a new hash, and all results were made again. No verdict of an agent without a model changed.

## Regression test

`tests/test_accessibility.py::test_a_required_question_says_so_without_its_star` reads four forms the way an agent does, all pages of them, and looks for the word at every required question. With the old template it fails on each of the four.
