---
id: GATE-FILES-LISTED
title: A hand-over lists every file the stage changed
part: check
reports:
- files-listed
pass: the hand-over lists every file the stage changed
fail: there is no `## Files`, or a changed file is missing from it
skip: the stage's changes were not recorded
note: a listed path is one the stage did not change
---

# GATE-FILES-LISTED

**When:** a gate of a stage that lists its files runs (test, build, tidy)

**Why:** the judge and the next stage read the list, not the tree. At the test stage the gate first adds what the
stage changed and did not list — a compile stub in a production file, written after the list — so only build and tidy
meet the refusal.
