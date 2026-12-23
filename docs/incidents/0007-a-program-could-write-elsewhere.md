# 0007. A program could write outside of its folder

Date: 2026-12-23. Found by the first run of the checks on GitHub.

## What happened

A program from outside works in a [closed room](../decisions/0023-programs-work-in-a-closed-room.md), where every file is read-only except for a folder of its own. On Ubuntu 24.04 that was true for the root filesystem only. Every filesystem mounted below it stayed as writable as it is for the person who starts the benchmark: `/tmp` if it is a separate one, a home folder on another partition, a second disk. A program could have changed files there, also the benchmark itself if it lies on one of them, or left a note for its next run.

The network, the other processes and the folders with answers were closed as promised. The published results come from agents of this repository, which do not run in such a room.

## How it was noticed

All tests passed on the development machine. In the first run on GitHub one of them failed: it starts a program that tries to write to three places, and the third attempt succeeded. That place was the empty cover over a folder with answers, which is a mount of its own.

## Cause

The room was protected with `mount -o remount,bind,ro=recursive /`. The `mount` program of the development machine (util-linux 2.42.4) applies this to all mounts below. The one on Ubuntu 24.04 accepts the option, changes the top mount and reports success.

With a `mount` that leaves out the word `recursive`, the test failed on the development machine in the same way.

## Fix

The harness now makes the system call `mount_setattr` itself. The kernel changes all mounts below a place or none of them, and says so when it cannot. The call exists since Linux 5.12. On an older kernel `--program` stops with an explanation before the first form.

## Regression test

`tests/test_programs.py::test_a_program_sees_the_browser_and_nothing_else` used to try three places. It now also reads the list of all mounts from inside the room and expects three that can be written to: the folder of the run, shared memory and `/proc`.
