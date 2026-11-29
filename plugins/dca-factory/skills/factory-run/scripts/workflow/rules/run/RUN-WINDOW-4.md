---
id: RUN-WINDOW-4
title: A gate's pass on the same inputs stands
part: decision
stages:
- plan
- test
- build
- tidy
pass: the gate's newest verdict on today's inputs is a pass — it stands, journaled as standing, and the gate is not run again
fail: no verdict on these inputs, or the newest one refused — the gate judges them
---

# RUN-WINDOW-4

**When:** the runner is about to run a builder stage's gate — after a stage, before one, resumed, or re-checking what
a shared session left

**Why:** a verdict is a verdict on its inputs — the gate's version, the story with its decisions, the hand-overs it
reads and the project's tree; judged again on the same inputs it can only say the same, and judged on inputs a later
stage changed it says something about another tree. What changed is judged again, and nothing twice. The gate before
a stage reads only the stage's inputs — never its own hand-over, and of the tree what the project describes —, so a
plan gate before a re-plan is not judged again because the code changed.
