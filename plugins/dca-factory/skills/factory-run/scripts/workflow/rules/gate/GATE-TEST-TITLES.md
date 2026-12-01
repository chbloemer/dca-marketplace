---
id: GATE-TEST-TITLES
title: An end-user test carries its scenario's title
part: check
kinds:
- story
- journey
reports:
- test-titles
pass: the report names each end-user test by its scenario's title
fail: the report names an end-user test otherwise than its scenario's title
---

# GATE-TEST-TITLES

**When:** the test gate runs with end-user tests (contract 9 on), not for an adoption — after the red run, from its report: the
name the runner's report gives the test, never its source. A test the report does not show is `tests-red`'s refusal

**Why:** a reader finds a scenario's test by its title
