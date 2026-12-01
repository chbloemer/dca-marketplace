---
id: STAGE-BUILD-9
part: told
why: a builder that met a story, a plan and tests that could not all hold edited a test or the plan until the gate went green
origin: 765f2662
held_by: GATE-TESTS-KEPT, GATE-PLAN-KEPT, GATE-DECISIONS
stages:
- build
section: Do
order: 30
---

# STAGE-BUILD-9

9. **Specification contradicts itself → stop.** Story, plan and tests cannot all hold (a criterion asks one thing, a
   test another, the plan a third) → the block's `needs_human:` naming `<story>-<nn>` and its `contradiction: <the
   criterion, the plan line and the test that cannot all hold>`, record beside the story. Never edit a test or the plan to resolve
   it, never satisfy one side by breaking the other — a person decides which is right.
