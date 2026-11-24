---
id: GATE-LINT
title: The lint command passes
part: check
reports:
- lint
pass: the command exits 0
fail: the command fails — the command is named and its output quoted, never a linter's own rule
skip: the profile declares no `lint:` command
---

# GATE-LINT

**When:** a gate runs whose stage names profile commands (build, tidy, integrate), beside `architecture:`

**Why:** linters are a check of their own, not part of the architecture suite: chained into `architecture:`, a red
linter hid which rule of the suite refused, and a lesson could not form per rule. A refused `lint` names its command;
what a linter calls its rules is the linter's, read by no code of the factory.
