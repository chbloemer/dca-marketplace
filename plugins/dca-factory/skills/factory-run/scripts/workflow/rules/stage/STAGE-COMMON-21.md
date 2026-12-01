---
id: STAGE-COMMON-21
part: told
why: after the main line merged into a story its red proofs no longer matched the tests, and a stale proof became a question
origin: c9e3b5aa
held_by: RUN-ROUTE-5, GATE-RED-PROOF
section: A repeat round
order: 21
---

# STAGE-COMMON-21

- *The story's tests changed after the test stage saw them fail* (main merged into the branch): the test stage records
  each named test as it now is — red where the code before the story fails it, else its break — and changes nothing
  it asserts. A stale red proof is never a question.
