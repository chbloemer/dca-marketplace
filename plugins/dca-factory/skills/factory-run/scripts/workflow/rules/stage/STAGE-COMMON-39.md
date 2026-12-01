---
id: STAGE-COMMON-39
part: told
why: a stage that met a story, a plan and tests that could not all hold edited a test or the plan until the gate went green
origin: 765f2662
held_by: GATE-TESTS-KEPT, GATE-PLAN-KEPT, GATE-DECISIONS
section: A question is a decision record
order: 39
---

# STAGE-COMMON-39

**The specification contradicts itself → stop.** Story, plan and tests cannot all hold (a criterion asks one thing, a
test another, the plan a third; a test whose assertions exclude each other) → a decision record, and the block's
`contradiction: <the criterion, the plan line and the test that cannot all hold>`. Never edit a test or the plan to
resolve it, never satisfy one side by breaking the other — a person decides which is right.
