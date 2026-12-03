---
name: skill-writing
description: |
  Writes or rewrites an agent skill (SKILL.md and its reference files), or a rule or brief a model reads, as short
  as it can be with the same behaviour, each rule citable by a stable id. Use when creating a skill, shortening one,
  reviewing one for size or focus, or when a skill, rule or brief text grew.
---

# /skill-writing

Reader: a model that already knows the field. Write only what it lacks. Not for prose a person reads.

## Keep / cut

| Keep | Cut |
|---|---|
| the project's decisions and conventions | what a term means (SOLID, DRY, TDD, a smell), why a practice is good |
| the output form a caller parses (headings, tables, ids) — byte for byte | intros, "this skill is…", restated description |
| boundaries: when not to apply, which skill does it instead | motivation, history, anecdotes |
| one example where a rule alone would be read wrong | a second example of the same point |
| thresholds, names, commands, paths | hedges, politeness, repetition across sections |
| {#skill-writing/reason-for-judgement} **the reason behind a rule that needs judgement** ("the stub answers what you told it") — it lets the model catch a case that does not look like the example | the reason behind a mechanical rule (a path, a format, a command) |
| {#skill-writing/negative-half-kept} the negative half of a rule ("never after the change that led there") | |
| a named pattern or smell (Mystery Guest, Interacting Tests) — one word recalls the whole case | its definition |

Doubt whether a line carries a decision → keep it, shorter.

Measured (testing skill, 2026-11-15): dropping three reasons and one "never …" half brought back a removed defect
class, two of two runs; 2 KB saved, a judge round lost.

## Form

- Imperative, bullets, tables. One line per rule.
- Example over rule list: a short bad/good pair beats five sentences.
- Freedom fits the task: heuristics for open judgement, a template for a preferred shape, an exact command for a
  fragile step.
- {#skill-writing/one-job} One job per skill. `description`: what it does + when it applies (the trigger words a
  caller uses), third person.
- {#skill-writing/answer-checkably} Answer checkably: tables, ids, `file:line`, fixed headings — never only prose.
- {#skill-writing/check-over-prose} What a check can enforce belongs in the check; the skill keeps what no check can
  (judgement).
- {#skill-writing/most-important-first} **Most important first.** Defect classes a reviewer or judge keeps finding go
  on top as a checklist: one row per class, ordered by how often the review's or judge's findings records show it
  (counted, never guessed), a yes/no question and its fix. Say when to run it
  (when the thing is planned, before it is handed over).

## Rule ids

- {#skill-writing/rule-ids} Every rule whose breach is a defect carries an id, first on its line (after the list
  marker, or in a table's first cell): `{#<skill>/<slug>}` — `<skill>` the skill's folder name, `<slug>` lowercase
  words joined by `-`. Findings, plans and briefs name the rule as `rule:<skill>/<slug>` instead of restating it.
- Taste, advice and a threshold left to judgement get no id: no finding rests on them.
- {#skill-writing/stable-rule-id} An id is unique across the skills, never renamed, never reused — what cites it would
  break. A rule that goes takes its id along; a rule whose meaning changes gets a new one.
- `SKILL.md` or a reference file it names; the same markup in both.
- A skill with ids is a rule set: `review` checks a change against it once the project names it — a project's own
  skill (team conventions, in any tool's skill folder) as much as a published one.
- A rule set names the parts of a change its rules are about in its front matter, so a review per part loads it only
  there: `applies_to: [domain, application, adapter, frontend, tests]` — any of those words; `[]` for rules about
  documents alone. Without the line it applies to every part.
- Beside a rule set's `SKILL.md` stands its rule index `rules.md` — one line per id, `<id> | <the rule>`, `applies_to:`
  at its top —, generated from the declarations and never edited: a review loads the index, not the skill. So a rule's
  line and the lines under it say the rule; an example goes in a parenthesis that quotes code, or below the rule.

## Size

- {#skill-writing/skill-size} `SKILL.md` < 500 lines and < ~5,000 tokens (≈ 20,000 chars); aim far lower — a
  discipline fits in 4 KB.
- {#skill-writing/detail-in-reference} Detail a call does not always need → `reference/<topic>.md`, named from
  `SKILL.md` with when to read it. One level deep: a reference never sends on to another.
- {#skill-writing/generated-stays-generated} Generated files stay as generated; change the source.

## Rewrite procedure

1. Note bytes and lines before.
2. Mark each line: ours (decision, convention, contract, boundary) or general knowledge.
3. Drop general knowledge; compress the rest into the form above. Parsed headings and rule ids stay unchanged.
4. Diff old against new: every decision present, or its removal named. A removed sentence that was a reason for a
   judgement rule, a "never" half or a named pattern stays.
5. Note bytes and lines after. Measure behaviour (evaluation, bench) — do not assume it held.

## Sources

Anthropic, *Skill authoring best practices*; agentskills.io specification; OpenAI, *Codex skills*; Anthropic,
*Effective context engineering for AI agents*; Robert C. Martin, *ub-mode* (a whole discipline in ~4 KB).
