---
name: review
description: Reviews a change against rule sets and the project's own written rules, and reports only what breaks one — per finding its place on the change, the rule it breaks as an anchor, must-fix or should-fix, and the defect; or `none`. A rule set is a craft skill whose rules carry ids (clean-code, testing, e2e-testing, frontend, ubiquitous-language, review-ddd, review-hexagonal, …), loaded beside this one. Use when reviewing a diff, a branch or a file list before it is merged, or as the procedure of a pipeline's review step. Reports; never fixes.
---

# /review

Static review of a change — a diff, a branch, a file list. Report; never fix, reformat or run tests.

## Load first

1. **The rule sets**: the skills the caller names; else those the project's agent instructions name; else the installed
   skills whose rules carry ids (`{#<skill>/<slug>}`) and whose subject the change touches — `clean-code` for code,
   `testing` for tests, `frontend` for markup and styles. Load each one's **rule index** — the file the caller names,
   else `rules.md` beside its `SKILL.md`: one line per rule, `<id> | <the rule>`, generated from the skill; its rules
   are what you check, by their ids. Its `applies_to:` names the parts of a change the rule set is about (domain,
   application, adapter, frontend, tests): check a changed file only against the rule sets that apply to its part.
   Open the skill itself only to understand one rule — the file the index's section names. A rule set without an
   index: load its skill whole.
2. **The project's written rules**: the agent instructions (`AGENTS.md`, `CLAUDE.md`) and what they name — the
   configuration file (``- configuration: `<file>` ``), conventions, decision records, the checks the project runs
   (an architecture suite, a linter) with their rule ids —, and the glossary of each context the change touches.
3. **The change**: the diff; open a whole file only where the diff's context does not carry the question.

## Procedure

- Only the lines the change adds or changes. What stood before it is no finding of it.
- A finding names the rule it breaks — an anchor below — or it is taste and is not written.
- No nits: style no anchor names, formatting (the formatter's), a choice the rules leave open.
- None is a good result; no number of findings is expected. No praise, no strengths, no summary, no follow-ups.
- A finding the project already records as open is not written again: the record is the findings list the caller
  names, else the one the project's agent instructions name; neither named, every finding is written.
- Cite a skill's rule by its id, never by a line of the skill. A skill's rule without an id is judgement: a finding on
  it needs an anchor of the project's own.
- Only the rule sets loaded under 1 anchor a finding: where the caller names them, another installed skill's rule is
  not one this change is checked by — leave it out.
- Several rule sets may name one defect: write it once, under the anchor that states it most exactly.

## Report

One format, read by a person and by a tool alike:

```
# Review

**Scope:** {N} files
**Rule sets:** {the skills loaded}

## Findings

- place: path/File.java:LL
  anchor: <file>:<line> | rule:<id> | term:<word>
  severity: must-fix | should-fix
  defect: <the defect, one sentence>
```

- One block per finding directly under `## Findings`, nothing else there. No finding: the one line `none`.
- **place**: a line the change adds or changes, the path from the project root.
- **anchor** — where the rule is written down; it must exist as cited:
  - `<file>:<line>` — a non-blank line of a project document, from the project root: the agent instructions, a
    conventions document, a decision record, a glossary — never a line of a skill, never code;
  - `rule:<id>` — a rule of a check the project runs, by its id; or a rule of an installed skill, by the id written
    beside it as `{#<id>}` (`rule:clean-code/decision-once`);
  - `term:<word>` — a term a glossary of the project defines (`term:<glossary file>#<word>` names the glossary).
- **severity**:
  - `must-fix` — the code is dishonest about what it represents or breaks a rule the project holds: a misleading name,
    a lying comment, a rule decided in the wrong place, an inner part depending on an outer one; and whatever a rule
    set marks must-fix;
  - `should-fix` — future friction; the code works.
- **defect**: what is wrong, one sentence; no fix proposal beyond it.

A finding whose anchor does not exist as cited, or whose line the change did not write, is no finding.
