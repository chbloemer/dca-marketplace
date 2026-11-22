---
id: GATE-TASK
title: A task has no criteria, closes only open findings and only moves criteria in the spec
part: check
kinds:
- task
reports:
- task
pass: the task has no criteria, every finding it closes is open, and its spec delta only moves criteria between features
fail: the task has a criterion, `closes:` a finding that is not open, or its spec delta adds, changes, removes or rewords a criterion, or moves one from where it does not stand
---

# GATE-TASK

**When:** the plan gate of a task runs

**Why:** a task changes no behaviour; the existing suite is its evidence
