---
id: GATE-STUB-READ-BACK
title: A test does not double what produces its scenario's observation
part: check
kinds:
- story
reports:
- stub-read-back
pass: no test of a scenario makes a double of a type the plan names as producing what it observes
fail: a test doubles its scenario's producer — it asserts the value it gave the double itself
---

# GATE-STUB-READ-BACK

**When:** the test gate runs, where the plan names `produced by:` on a scenario's line and the profile names
`testDouble:` — read from the test's source, the whole file

**Why:** a test that replaces the code producing what it asserts reads back its own stub: green before the build and
after it, it proves nothing
