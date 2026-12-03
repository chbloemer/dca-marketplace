# skill-writing — rule index

Generated from the skill's rule ids (SKILL.md) — never edit it: change the skill and generate it again.

applies_to: every part of a change (the skill names none)

One line per rule, `<id> | <the rule>`; a checklist's row keeps its cells. Cite a rule as `rule:<id>`. Read the skill's file a section is headed with only to understand one of its rules.

## SKILL.md

skill-writing/reason-for-judgement | the reason behind a rule that needs judgement ("the stub answers what you told it") — it lets the model catch a case that does not look like the example | the reason behind a mechanical rule (a path, a format, a command)
skill-writing/negative-half-kept | the negative half of a rule ("never after the change that led there")
skill-writing/one-job | One job per skill. `description`: what it does + when it applies (the trigger words a caller uses), third person.
skill-writing/answer-checkably | Answer checkably: tables, ids, `file:line`, fixed headings — never only prose.
skill-writing/check-over-prose | What a check can enforce belongs in the check; the skill keeps what no check can (judgement).
skill-writing/most-important-first | Most important first. Defect classes a reviewer or judge keeps finding go on top as a checklist: one row per class, ordered by how often the review's or judge's findings records show it (counted, never guessed), a yes/no question and its fix. Say when to run it (when the thing is planned, before it is handed over).
skill-writing/rule-ids | Every rule whose breach is a defect carries an id, first on its line (after the list marker, or in a table's first cell): `{#<skill>/<slug>}` — `<skill>` the skill's folder name, `<slug>` lowercase words joined by `-`. Findings, plans and briefs name the rule as `rule:<skill>/<slug>` instead of restating it.
skill-writing/stable-rule-id | An id is unique across the skills, never renamed, never reused — what cites it would break. A rule that goes takes its id along; a rule whose meaning changes gets a new one.
skill-writing/skill-size | `SKILL.md` < 500 lines and < ~5,000 tokens (≈ 20,000 chars); aim far lower — a discipline fits in 4 KB.
skill-writing/detail-in-reference | Detail a call does not always need → `reference/<topic>.md`, named from `SKILL.md` with when to read it. One level deep: a reference never sends on to another.
skill-writing/generated-stays-generated | Generated files stay as generated; change the source.
