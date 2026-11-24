---
id: GATE-FILES-LISTED
title: A hand-over lists every file the stage changed
part: check
reports:
- files-listed
pass: the hand-over lists every file the stage changed
fail: the stage changed files and left no hand-over the gate could write them into, or a changed file is still missing
skip: the stage's changes were not recorded
note: a listed path is one the stage did not change
---

# GATE-FILES-LISTED

**When:** a gate of a stage that lists its files runs (test, build, tidy)

**Why:** the judge and the next stage read the list, not the tree. The list is the factory's to know: before the check,
the gate adds to the hand-over every file the stage changed that it does not name (a test file put back to its red
version aside), so a stage never types it. What is left to refuse is what the factory cannot write — a stage that
changed files and left no hand-over at all.
