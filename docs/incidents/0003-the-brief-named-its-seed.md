# 0003. The brief contained the way to the answer key

Date: 2026-12-23. Found in the independent review of the first three form families.

## What happened

Every agent receives a brief: the instruction, the candidate profile, the resume and the address of the form. The brief also had a `task_id` field with a value such as `classic-en-1042`. The generator is public and deterministic, so those three parts are enough to rebuild the task together with its answer key. An agent that can run code could have done it in one line.

No result was affected. Only scripted agents had run until then, and none of them reads the field.

## How it was noticed

The reviewer listed everything an agent receives and asked of each item what could be computed from it. A test already checked that the form page does not contain the answer key. Nothing checked whether the key could be derived.

## Cause

The id was added to make logs easier to read. The harness knows the id anyway, so the agent never needed it.

## Fix

The brief no longer contains the id. The harness adds it to the result.

The hidden suite needs more than that, because its results are published. When it is built, its tasks will appear under aliases and its seeds will be 64-bit numbers derived from the salt, so that nobody can find a seed by generating tasks until one matches a published form.

## Regression test

`tests/test_tasks.py::test_the_brief_does_not_say_which_task_it_is` checks that neither the id nor the seed occurs anywhere in the brief.
