---
id: GATE-REVIEW-ANCHORS
title: A review finding reaches tidy and the judge only anchored, on the story's lines
part: decision
reports:
- review-anchors
pass: the report is in the review skill's format — its findings that hold are kept in `reviews.md`, each with the rule set its anchor names, `none` keeps none
fail: the report is not in the review skill's format — it goes back to the reviewer (`RUN-REVIEWS-1`)
note: a finding is dropped — its severity is no must-fix or should-fix, it names no defect, its anchor is missing or does not resolve, it cites a rule of an installed skill no stage that writes the change carries (`not-a-stage-carrier`), it cites a rule a check this project runs holds (`held-by-check`), or its place is no line the story's diff adds or changes; the reason is journaled (`signal reviews`). Or the review left no report — the judge runs its passes itself
---

# GATE-REVIEW-ANCHORS

**When:** the one review process wrote its report, before tidy and the judge read it (`story-gate.py --reviews`)

**Why:** a finding that cites no rule the project holds is taste, and one on a line the story did not write is not the
story's; told to leave both out, the reviewers followed their own skills' format and wrote them anyway, and tidy and
the judge spent their sessions on them (WP-235). The gate keeps the findings whose anchor resolves — a line of a project
document, a rule the project's rule suites name or a rule set names by its id (never a skill's line, which would
anchor anything; a rule set is a skill with rule ids a stage that writes the change carries — plan, test, build, tidy,
the guard, the frontend craft —, published or the project's own), a glossary term — on a line the story's diff adds or
changes, writes them to `reviews.md` for tidy and the judge, and journals every finding kept or dropped with its reason
and its rule set, so the figures count both. A rule of a skill installed in the project but carried by no stage that
writes the change is no rule this project writes by: no stage loaded it, so a finding citing it is dropped as
`not-a-stage-carrier` — what the review checks against is by construction what the stages loaded. A rule a check this
project runs holds in full — a gate check, or a rule of the project's rule suite its selection runs (the holder tables,
`holders.md`) — is that check's to judge: its rule set's index leaves it out, and a finding citing it is dropped as
`held-by-check`, so a review never weighs again what a machine decides.
