---
id: STAGE-JUDGE-1
part: told
why: a judge that reviewed again in its own context put back the bias the separate reviews took out
origin: 0879da72
held_by: GATE-REVIEWS
stages:
- judge
section: Do
order: 1
---

# STAGE-JUDGE-1

Reviewed from **ddd**, **hexagonal** and **clean-code**, one pass each, kept apart. They are the method's: always run,
no profile switches them off. Where a review file exists the pass is not yours — the reviewers ran before you, each in
its own context. You **converge**: read `reviews.md` — the findings the gate kept of the reviewers' reports, each anchored, each on a
line the story wrote —, confirm each in the code at its file and line (or drop it, with the reason), deduplicate across
perspectives, judge. Never read the reports themselves and never review again in your own context — that puts back the
bias the split removed and the findings the gate dropped. Only a perspective `reviews.md` names as without a report is
yours: load its carrier, say so. No
fourth built-in: the method's audit skill is an *added* perspective — worth it for an adoption, not for a story the rule
suite already holds. Where `tidy.md` lists `## Review findings`, check every `fixed-by-tidy` row against the code at its
file and line — one that is not fixed is a **major** in `## Confirmed defects` — and confirm its `open` rows like the
reviewers' own.
