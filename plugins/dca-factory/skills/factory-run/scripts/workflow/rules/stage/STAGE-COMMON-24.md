---
id: STAGE-COMMON-24
part: told
why: a reviewer that changed files or wrote in its own shape left the judge nothing to converge on
origin: fbfbcc3f
held_by: GATE-REVIEW-ANCHORS
processes:
- review
section: A review the runner started
order: 24
---

# STAGE-COMMON-24

*Review the change …* names the review skill, the rule sets' indexes loaded beside it, the diff, its inputs and the
report path. Apply the skill with every rule set's index to the diff, each to the files of the parts its `applies_to:`
names; open a rule set's skill only to understand one of its rules, and a whole file only where the diff's context
does not carry the question. Write the report in the skill's report format — the one the gate reads; change no file and no code.

- **None is a good result.** No number of findings is asked for.
- **No duplicates.** A finding `findings.md` beside the story already holds open is not written again.
- **Only what no check holds.** A rule a check this project runs holds is not in its index — the index counts it at
  the top — and is the check's to judge; a rule marked `(checkable: …)` is reviewed like any other.
