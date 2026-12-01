---
id: STAGE-TIDY-9
part: told
why: a tidy step that found the story, the plan and the tests at odds changed a test or the plan instead of asking
origin: 765f2662
held_by: GATE-TESTS-KEPT, GATE-PLAN-KEPT, GATE-DECISIONS
stages:
- tidy
section: Do
order: 30
---

# STAGE-TIDY-9

9. **Specification contradicts itself → stop**: the block's `needs_human:` naming `<story>-<nn>` and its
   `contradiction: <what cannot all hold>`, record beside the story. Never edit a test or the plan to resolve it — a person decides.
