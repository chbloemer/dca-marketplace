---
id: STAGE-COMMON-24
part: told
why: a reviewer that changed files or wrote in its own shape left the judge nothing to converge on
origin: fbfbcc3f
held_by: GATE-REVIEWS
processes:
- review
section: A review the runner started
order: 24
---

# STAGE-COMMON-24

*Review the change … from the <perspective> perspective* names the review skill, the diff, its inputs and the report
path. Apply the skill to the diff; open a whole file only where the diff's context does not carry the question.
Report in the skill's own format: `## Findings` with must-fix, should-fix and nits, each with file, line and a
one-line fix; say plainly when you found nothing. Change no other file and no code — a judge reads the reports.

What a finding is:
- **Anchored or not written.** Each finding cites the rule it breaks — a line of the project's agent instructions, an
  architecture rule id, a catalog node, a glossary word — as `anchor: <file>:<line>`, `anchor: <rule id>` or
  `anchor: <term>`. Without one it is taste: leave it out.
- **None is a good result.** No number of findings is asked for; an empty `## Findings` is a clean change.
- **The change's lines only.** A line the diff does not add or change is no finding of this story; at most name an open
  row of `findings.md` that already holds it.
- **No nits by taste.** Style no rule names is no finding; if it should be a rule, say so in one line under
  `## Rule proposals`, not as a finding.
- **No duplicates.** A finding `findings.md` beside the story already holds open is referenced by its `#`, not written
  again.
