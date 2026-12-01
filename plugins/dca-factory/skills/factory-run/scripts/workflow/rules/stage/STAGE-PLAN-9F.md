---
id: STAGE-PLAN-9F
part: told
why: a context's spec was grouped by feature while its use cases lay in a flat list or in groups of other names, so the same behaviour was found under two different words
origin: ae314861
held_by: none: whether the code's feature folders carry the spec's names is judged, never checked
stages:
- plan
section: Do
order: 16
---

# STAGE-PLAN-9F

9f. **A feature has one name, in the spec and in the code.** Where the application groups its use cases by feature
   (its folders, or the project's rules ask for it), the story's `feature:` is also the folder its use cases go in:
   `product/spec/<context>/<feature>/` and the application's `<feature>/<use case>/` carry the same word. A use case
   the story adds goes under its feature; one it moves to another feature moves its criteria with it (`- moves`, 9b),
   and the reverse. A story without `feature:` in such a context names one before it is planned — a word of the
   glossary, proposed as in 9b, never a technical bucket.
