---
id: GATE-REVIEW-ANCHORS
title: A review finding reaches tidy and the judge only anchored, on the story's lines
part: decision
reports:
- review-anchors
pass: the report is in the review skills' format — its findings that hold are kept in `reviews.md`, `none` keeps none
fail: a report is not in the review skills' format — it goes back to its reviewer (`RUN-REVIEWS-1`)
note: a finding is dropped — its severity is no must-fix or should-fix, it names no defect, its anchor is missing or does not resolve, or its place is no line the story's diff adds or changes; the reason is journaled (`signal reviews`). Or a perspective left no report — the judge runs that pass itself
---

# GATE-REVIEW-ANCHORS

**When:** the review perspectives wrote their reports, before tidy and the judge read them (`story-gate.py --reviews`)

**Why:** a finding that cites no rule the project holds is taste, and one on a line the story did not write is not the
story's; told to leave both out, the reviewers followed their own skills' format and wrote them anyway, and tidy and
the judge spent their sessions on them (WP-235). The gate keeps the findings whose anchor resolves — a line of a project
document, a rule the project's rule suites name or an installed skill names by its id (never a skill's line, which would
anchor anything), a glossary term — on a line the story's diff adds or changes, writes them to `reviews.md` for tidy and the judge, and journals every finding kept or dropped with its
reason, so the figures count both
