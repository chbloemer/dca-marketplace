---
id: GATE-TESTS-KEPT
title: A test that held before the story keeps holding
part: check
reports:
- tests-kept
pass: every earlier test is kept (lines added only), or each change is backed by the plan and an answer
fail: an earlier test is changed, removed or switched off without backing
skip: there is no baseline (outside git), or a lost one
note: a test is arranged around its assertions, renamed with what it tests, its locators find the same stable markers on another path, or its assertions moved into another test file it calls
---

# GATE-TESTS-KEPT

**When:** a listing gate runs, against the tests that existed before the story

**Why:** a test that held before the story keeps holding unless a person backed the change

A change counts as arranged, and passes with a note the judge and the acceptance see, where every assertion the test
made is still made: a type the test builds gained a field; a name the story renamed; or a locator that names the
same stable markers as before (`data-test`, `data-testid`) on another path or position, with the expected value and
the assertion method unchanged. A locator that drops or swaps a marker, a changed expected value or matcher, and a
locator without markers stay changes — a plan entry under `## Changed tests` and an answer back them, or nothing does.

An assertion a test no longer makes itself counts as moved, noted with source and destination, where it is made
unweakened in another test file the story changed or added — a shared helper — and the test calls the method or the
type that now makes it; copies from several tests may meet in one helper. A test file that is gone counts as moved
where its tests carry on under their names in the destination (the file renamed). An assertion made elsewhere but no
longer called, one with an argument fewer or another expected value, and a gone file whose tests reappear nowhere
stay changes. Removing a test because another one repeats its assertions is no move: a person answers it.
