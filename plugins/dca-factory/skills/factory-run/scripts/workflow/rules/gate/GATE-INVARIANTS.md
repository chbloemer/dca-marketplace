---
id: GATE-INVARIANTS
title: Every invariant has a unit test of its own
part: check
stages:
- plan
- test
- adopt
kinds:
- story
- adopt
reports:
- invariants
pass: every invariant the plan names has its own unit test in tests.md's `gate:invariants` table
fail: a domain type has no `## Invariants` line, there is no table, a row does not fit, or a rule is untested
---

# GATE-INVARIANTS

**When:** the plan gate runs for a story — each domain type the plan changes has its `## Invariants` line (contract 13 on) —, and the test gate for a story (contract 13 on) or an adoption (24 on) — the line, the table and each rule's test

**Why:** every rule of a domain type gets a unit test of its own, beside the criteria
