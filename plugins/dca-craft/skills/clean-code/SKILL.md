---
name: clean-code
applies_to: [domain, application, adapter, tests]
description: |
  Applies Clean Code, Pragmatic Programmer and Refactoring principles during code edits: meaningful names, small
  functions, no comment smell, SLAP (Single Level of Abstraction), SOLID, code smells with their refactorings, DRY
  with judgment, Boy-Scout-Rule. Every rule carries an id, so it is also the clean-code rule set the `review` skill
  checks a change against. Complements language-specific style guides; does not replace formatters.
disable-model-invocation: false
---

# /clean-code

Writing principles while editing, not a linter. Propose; the user decides. Reviewing a change: load `review`
beside it; cite each rule by its id.

## Names

- {#clean-code/domain-words} Domain words over technical ones: `placeOrder`, not `processData`; `Customer`, not
  `UserDto` in domain code.
- {#clean-code/no-encoding} No encoding prefixes (`m_`, `str`, `I` unless the language's convention requires it).
- {#clean-code/name-says-what-it-holds} A name says what it holds: a `Map<UserId, User>` is not `userList`; a
  sentence shown on a page is not a `count`. One name never stands for two things in one type, one word never for two
  meanings (no pun); classes are nouns, methods verbs.
- {#clean-code/one-word-per-concept} One word per concept across the code base (`fetch` or `get`, not both).

## Functions

- {#clean-code/one-level-of-abstraction} One task, one level of abstraction (SLAP): orchestration and loop/mapping
  detail never share a body — extract the detail into a named function.
- ~20 lines is a smell threshold, not a limit: a linear 40-line function may stay; a 15-line one with three nested
  ifs splits.
- {#clean-code/parameter-object} 0–2 parameters fine, 3 borderline, 4+ → parameter object (record / value object).
- {#clean-code/no-flag-parameter} No flag parameters: `processAsync(item)` / `processSync(item)`, not
  `process(item, true)`.
- {#clean-code/name-states-the-effect} The name states the full effect: `validate` does not save.
- {#clean-code/no-output-argument} No output argument: return the result, or make it a method of the argument.
- {#clean-code/command-query-separation} A method answers a question or changes state, never both.

## Responsibilities (SOLID)

- {#clean-code/single-responsibility} One reason to change per class: one validating, persisting and publishing
  (`OrderManager`) is three.
- {#clean-code/open-closed} A switch on a type edited for every new type → Replace Conditional with Polymorphism.
- {#clean-code/substitutable} A subtype honours its base's promise: one throwing `UnsupportedOperationException` for
  an inherited method does not.

## Comments

- Default: none — make the code say it.
- Write one only for a why: a non-obvious constraint, a workaround with its reason, a public API boundary.
- {#clean-code/no-restating-comment} Delete: restated code, journal lines, commented-out code, ownerless TODOs older
  than six months.
- {#clean-code/comment-kept-true} A comment the change made wrong or too narrow is rewritten or deleted in the same
  change.
- {#clean-code/comment-states-what-holds} A comment states what holds in this file, never what a source the reader
  cannot see says.

## Duplication and decisions

- {#clean-code/rule-of-three} Rule of Three: extract on the third occurrence, once the shape is stable.
- {#clean-code/extraction-named-by-intent} Name the extraction by intent (`validateOrderPlaceable`), never by shape
  (`commonChecks`).
- {#clean-code/decision-once} One decision in one place: a question the code answers (is it empty, may it be
  cancelled, which price applies) is answered once; every other place asks that answer. A view reads the model's
  decision, never makes it again.

## Subtract before you add

- Smallest change that solves the problem. A requirement the design did not foresee → reshape first, then add.
- {#clean-code/guard-hides-crash} A guard that only hides a crash is no fix: reproduce, fix the cause.
- {#clean-code/no-illegal-value} A value that must never be illegal cannot be created illegal: every way the type is
  made checks it, not one factory beside an open constructor.

## Smells

Name the smell and Fowler's refactoring for it. Example: "Passing `(String customerId, String productId, int qty)` —
introduce an `OrderLineDraft` record?"

| Id | Smell | Refactoring |
|---|---|---|
| {#clean-code/long-method} | Long Method | Extract Method, Replace Temp with Query, Decompose Conditional |
| {#clean-code/long-parameter-list} | Long Parameter List | Introduce Parameter Object, Preserve Whole Object |
| {#clean-code/feature-envy} | Feature Envy | Move Method |
| {#clean-code/data-clumps} | Data Clumps | Extract Class |
| {#clean-code/primitive-obsession} | Primitive Obsession | Replace Primitive with Value Object |
| {#clean-code/parallel-inheritance} | Parallel Inheritance | Move Method/Field |
| {#clean-code/lazy-class} | Lazy Class | Inline Class |
| {#clean-code/speculative-generality} | Speculative Generality | Inline / Collapse Hierarchy |
| {#clean-code/temporary-field} | Temporary Field | Extract Class |
| {#clean-code/message-chains} | Message Chains | Hide Delegate |
| {#clean-code/middle-man} | Middle Man | Remove Middle Man |
| {#clean-code/inappropriate-intimacy} | Inappropriate Intimacy | Move Method/Field, Change Bidirectional to Unidirectional |
| {#clean-code/shotgun-surgery} | Shotgun Surgery | Move Method/Field together |
| {#clean-code/comment-as-crutch} | Comment as Crutch | Extract Method |
| {#clean-code/dead-code} | Dead Code | Delete |
| {#clean-code/duplicate-code} | Duplicate Code | Extract Method after the Rule of Three |

## Boy-Scout Rule

Leave touched code a little cleaner — only adjacent to the change, only mechanical and obvious (rename a local,
extract a block, delete dead code). A risky cleanup goes into its own commit. In a review it is no finding.

## Formatting

Never reformat invisibly mid-edit. Take the formatter command from the configuration file `AGENTS.md` names
(``- configuration: `<file>` ``) or from `AGENTS.md`; offer to run it at the end of a larger edit.

## Not in scope

Formatting (formatter), performance, the domain model (`review-ddd`), ports and adapters (`review-hexagonal`), test
design (`testing`).
