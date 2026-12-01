---
# The stage table's part for every stage. `shell:` is what every stage's shell has beside the gate, the cli and the
# profile's commands — a stage's file adds its own (`git rm`, `git mv`: a file the plan removes or moves, tracked
# files only, its bytes and history kept; `git apply --check`: trying a break patch; `git show`: the main line's side
# of a test). The tool's allow-list and the words of the prompt and the brief are written from it, so a command is
# allowed exactly where it is offered; each head is allowed with every argument, so what writes or runs anything else
# stays out — `rm`, `sed -i`, `xargs`, `find -exec`, a redirect, `mkdir` (a folder comes with its first file).
# `routes:` sends a refusal class to no stage — a person or a round —, a stage's `takes:` to a stage per kind; every
# class has exactly one route per kind, and `classes:` says what each means in the words a stage reads.
shell:
- cd
- ls
- cat
- head
- tail
- wc
- sort
- grep
- diff
- pwd
- git status
- git diff
- git log
- git ls-files
routes:
  decision: person
classes:
  test-defect: a test cannot pass for a reason in its own code — a helper, a locator, a fixture, a page object — while what it asserts is right
  weak-test: a test asserts less than its criterion says, or a change that breaks the criterion leaves it green
  code-defect: the production code does not meet a criterion, a rule or a plan entry
  decision: a choice only a person may make — what is built, a behaviour, a boundary; a decision record, the run waits for the answer
---

# What every stage is told

<!-- frame: what the stage is told, each rule by its marker -->

Every stage holds to these; a session carrying several stages reads them once. The stage's own brief adds its
carrier key, its decision `stage:`, the shell it has and where a finding goes — both written from the stage table.
The runner's prompt gives only the stage, story, brief, paths, commands and an earlier round's reports.

## A session the runner started

<!-- rule: STAGE-COMMON-1 -->

<!-- rule: STAGE-COMMON-2 -->
<!-- rule: STAGE-COMMON-3 -->
<!-- rule: STAGE-COMMON-4 -->
<!-- rule: STAGE-COMMON-5 -->
<!-- rule: STAGE-COMMON-7 -->

## A stage on its own

<!-- rule: STAGE-COMMON-8 -->

## One session, several stages

<!-- rule: STAGE-COMMON-9 -->

<!-- rule: STAGE-COMMON-10 -->
<!-- rule: STAGE-COMMON-11 -->
<!-- rule: STAGE-COMMON-12 -->
<!-- rule: STAGE-COMMON-13 -->
<!-- rule: STAGE-COMMON-14 -->
<!-- rule: STAGE-COMMON-16 -->

## A repeat round

<!-- rule: STAGE-COMMON-17 -->

<!-- rule: STAGE-COMMON-18 -->
<!-- rule: STAGE-COMMON-19 -->
<!-- rule: STAGE-COMMON-21 -->
<!-- rule: STAGE-COMMON-23 -->

## A review the runner started

<!-- rule: STAGE-COMMON-24 -->

## Ask, do not recall — but only a source the project named

<!-- rule: STAGE-COMMON-25 -->

<!-- rule: STAGE-COMMON-26 -->

<!-- rule: STAGE-COMMON-27 -->

## Who carries a stage

<!-- rule: STAGE-COMMON-28 -->

<!-- rule: STAGE-COMMON-29 -->

## A question is a decision record

<!-- rule: STAGE-COMMON-30 -->

```markdown
---
id: <story>-<nn>
story: <story>
stage: <the stage that will apply the answer>
asked: <now, UTC, ISO 8601>
tag: <one word from the list below>
---

# <the question in one line>

## Question
## Options
- a: <one way, and what it costs>
- b: <another>
## Recommendation
<a — why, in one or two sentences>
```

<!-- rule: STAGE-COMMON-30B -->

<!-- rule: STAGE-COMMON-31 -->

<!-- rule: STAGE-COMMON-32 -->

## Fix the cause, never only the symptom

<!-- rule: STAGE-COMMON-38 -->

## The gate is your test run

<!-- rule: STAGE-COMMON-33 -->

## Turns

<!-- rule: STAGE-COMMON-35 -->

## A picture of what you built

<!-- rule: STAGE-COMMON-37 -->
