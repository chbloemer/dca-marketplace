---
id: GATE-PLAN-KEPT
title: The plan stays as its gate passed it
part: check
stages:
- test
- build
- tidy
reports:
- plan-kept
pass: plan.md is as the first gate of its plan pass that read it passed it
fail: plan.md is not the plan the first gate of its plan pass read — a stage after the plan wrote it
---

# GATE-PLAN-KEPT

**When:** a gate of the test, build or tidy stage runs, for a plan a gate of its plan pass read (contract 38 on)

**Why:** a stage after the plan that rewrites plan.md makes every later hand-over one of an earlier pass, and the
delivery sends the story a round back; what a later stage adds or takes back belongs in its own file

A plan pass begins with the gate before the plan stage, which reads no plan (`before=1`). The first passing gate of
the pass that reads plan.md — the plan gate the stage runs over what it wrote, else the first gate after it — records
the plan's digest among what it read (`read=plan.md@<digest>`), and that is the plan until the next pass begins:
whatever wrote plan.md afterwards, in whatever order, this check compares the file with that record. What a later
stage adds or takes back is an amendment in the run's `amendments.md` — a domain type's line under `## Invariants`
(`invariants-cover`), a planned file taken back under `## Files` (`plan-files`), a planned test renamed under
`## Tests` (`tests-planned`) —, read by one reader beside the plan. A plan that is wrong goes back to the plan stage,
whose new pass makes a new plan.
