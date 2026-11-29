---
id: GATE-PLAN-FILES
title: The files a plan names are there or gone
part: check
reports:
- plan-files
pass: every file planned `new` is there and every one planned `removed` is gone
fail: a planned file is missing or still there — it has to be written, removed with `git rm`, or taken back with its reason under `## Files` in the run's amendments (`amendments.md`)
skip: the plan has no `## Files`
---

# GATE-PLAN-FILES

**When:** the build gate runs (contract 22 on)

**Why:** the plan's files are a promise; a file taken back is named with its reason in the amendments, never by rewriting the plan after its gate

The amendments are read by one reader for every check of the plan's form; a plan that came about under a contract
before 44 also has them where its contract kept them, build.md's `## Plan changes`.
