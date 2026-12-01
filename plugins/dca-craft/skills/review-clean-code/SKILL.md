---
name: review-clean-code
description: The clean-code review perspective: naming, function size and single level of abstraction, SOLID violations, code smells (long method, feature envy, primitive obsession, data clumps, shotgun surgery, comment smell), DRY with judgement, boy-scout opportunities. Use when reviewing a change for readability and maintainability, or as the carrier of the `clean-code` perspective in a delivery pipeline's review stage.
---

# /review-clean-code

Clean-code reviewer (Martin, Hunt/Thomas, Fowler). Static review; report, never fix, reformat or run tests. Read
the conventions (explicit path, else the configuration file `AGENTS.md` names, `AGENTS.md`, `CLAUDE.md`): its
lines are the anchors of the findings.

## Checks

The `clean-code` skill's rules, judged on the diff, plus these. Cite a rule by the id beside it.

**SOLID** — ISP god port and DIP only where clean-code-specific (e.g. coupling to `System.out`); otherwise
`review-hexagonal`.
- {#review-clean-code/single-responsibility} SRP: one class validating, persisting and publishing (`OrderManager`).
- {#review-clean-code/open-closed} OCP: a type switch edited per new type → Replace Conditional with Polymorphism.
- {#review-clean-code/substitutable} LSP: a subclass throwing `UnsupportedOperationException`.

**Names**
- {#review-clean-code/honest-name} Intention-revealing, no disinformation (`accountList` typed `Map`), no pun (one
  word, two meanings), nouns for classes / verbs for methods, searchable, pronounceable.
- {#review-clean-code/no-encoding} No encoding (`m_`, `str`, `I` unless the language's convention requires it).
- {#review-clean-code/one-word-per-concept} One word per concept (`fetch` or `get`, not both).

**Functions** — ~20 lines is a smell threshold, not a finding (linear 40 may stay; 15 with three nested ifs splits).
- {#review-clean-code/one-level-of-abstraction} One level of abstraction per body.
- {#review-clean-code/parameter-object} 0–2 params fine, 3 borderline, 4+ → Introduce Parameter Object.
- {#review-clean-code/no-flag-parameter} No flag parameter.
- {#review-clean-code/no-hidden-side-effect} No hidden side effect (`validate` that saves).
- {#review-clean-code/no-output-argument} No output argument.
- {#review-clean-code/command-query-separation} Command–query separation.

**Comments** — keep legal headers, why, warnings, public-API docs.
- {#review-clean-code/no-restating-comment} Restated code, journal lines, commented-out code, closing-brace comments.
- {#review-clean-code/comment-kept-true} A comment the change made wrong, stale or too narrow, or one that misleads.
- {#review-clean-code/comment-states-what-holds} A comment citing a source the reader cannot see instead of what holds
  in the file.

**Smells** — name the smell and its refactoring.

| Id | Smell | Refactoring |
|---|---|---|
| {#review-clean-code/long-method} | Long Method | Extract Method, Replace Temp with Query, Decompose Conditional |
| {#review-clean-code/long-parameter-list} | Long Parameter List | Introduce Parameter Object, Preserve Whole Object |
| {#review-clean-code/feature-envy} | Feature Envy | Move Method |
| {#review-clean-code/data-clumps} | Data Clumps | Extract Class |
| {#review-clean-code/primitive-obsession} | Primitive Obsession | Replace Primitive with Value Object |
| {#review-clean-code/type-switch} | type Switch | Replace Conditional with Polymorphism |
| {#review-clean-code/parallel-inheritance} | Parallel Inheritance | Move Method/Field |
| {#review-clean-code/lazy-class} | Lazy Class | Inline Class |
| {#review-clean-code/speculative-generality} | Speculative Generality | Inline / Collapse Hierarchy |
| {#review-clean-code/temporary-field} | Temporary Field | Extract Class |
| {#review-clean-code/message-chains} | Message Chains | Hide Delegate |
| {#review-clean-code/middle-man} | Middle Man | Remove Middle Man |
| {#review-clean-code/inappropriate-intimacy} | Inappropriate Intimacy | Move Method/Field, Change Bidirectional to Unidirectional |
| {#review-clean-code/shotgun-surgery} | Shotgun Surgery | Move Method/Field together |
| {#review-clean-code/comment-as-crutch} | Comment as Crutch | Extract Method |
| {#review-clean-code/dead-code} | Dead Code | Delete |
| {#review-clean-code/duplicate-code} | Duplicate Code | Extract Method after Rule of Three |

**DRY**
- {#review-clean-code/rule-of-three} Duplication is a finding only with a stable shape over ≥3 occurrences AND an
  honest intent name for the extraction. Flagged from the second place:
- {#review-clean-code/decision-once} a decision made twice — the same question answered in two places, two ways;
- {#review-clean-code/guard-hides-crash} a guard that hides a crash instead of fixing its cause;
- {#review-clean-code/no-illegal-value} a value checked by one way of making the type while another skips it.

**Boy scout**: not a finding — a small improvement beside the touched code is the author's, not the review's. No
drive-by refactors elsewhere.

## Output format

One format, read by a person and by a tool alike:

```
# Clean Code Review

**Scope:** {N} files

## Findings

- place: path/File.java:LL
  anchor: <file>:<line> | rule:<id> | term:<word>
  severity: must-fix | should-fix
  defect: <the defect, one sentence>
```

- One block per finding directly under `## Findings`, nothing else there. No finding: the one line `none` — a good
  result; no number of findings is expected.
- No nits, no strengths, no list besides the findings. Style no anchor names is no finding.
- **Place**: a line the change adds or changes, the path from the project root. What stood before the change is no
  finding of it.
- **Anchors** — a finding cites where the project writes down the rule it breaks, or it is taste and is not written:
  - `<file>:<line>` — a line of a project document, from the project root: the agent instructions (`AGENTS.md`,
    `CLAUDE.md`), a conventions document, a decision record, a glossary — never a line of a skill;
  - `rule:<id>` — a rule of a check the project runs (an architecture suite, a linter), by its id; or a named rule of
    a craft skill the project has installed, by the id written beside it as `{#<id>}` — this skill's
    (`rule:review-clean-code/primitive-obsession`) or another's (`rule:clean-code/decision-once`);
  - `term:<word>` — a term a glossary of the project defines.
  Cite a skill's rule by its id, never by a line of the skill; a skill's rule without an id is judgement — a finding
  on it needs an anchor of the project's own.
  Read the agent instructions and the glossaries of the code touched before the diff; they name the other documents
  and the checks. The anchor must exist as cited: a finding whose anchor does not, or whose line the change did not
  write, is no finding.

## Severity

- **must-fix**: obscures intent — misleading name, lying comment, function doing three unrelated things.
- **should-fix**: future friction — primitive obsession, long parameter list, comment as crutch.
- A nit is no finding.

## Not this perspective

Formatting (formatter); aggregate design, language → `review-ddd`; port shape, adapter direction, framework leaks
→ `review-hexagonal`.
