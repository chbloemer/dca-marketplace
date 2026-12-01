---
name: build
role: builds
order: 3
hand_over: build.md
window: builder
kinds:
- story
- task
traits:
- gated
- post_gated
- tested
- lists
- guarded
- suite
- writes
- in_order
commands:
- architecture
- lint
- format
sizes:
- build.md
takes:
  code-defect: story task
  test-defect: task
  weak-test: task
raises:
- test-defect
shell:
- git rm
- git mv
carries:
- brief
- needs_human
- contradiction
- applied
- back
- causes
---

# build

Writes the production code that turns the story's red tests green, with the smallest change that works.

<!-- frame: what the stage is told, each rule by its marker -->

Read what every stage is told first (its file: in the prompt).

Input, nothing else: the story, `plan.md` with its `amendments.md`, `tests.md` (in `.dca-factory/runs/<story>/`), `## Look and feel` and
`## Qualities` of `product/overview.md` (or `product:`), in a repeat round the gate or judge report. Open the plan's
and the tests' `## Files` first; search the tree only for the rest.
Output: the production code and `.dca-factory/runs/<story>/build.md`.

## Do

<!-- rule: STAGE-BUILD-1 -->
<!-- rule: STAGE-BUILD-1A -->
<!-- rule: STAGE-BUILD-2 -->
<!-- rule: STAGE-BUILD-4 -->
<!-- rule: STAGE-BUILD-4A -->
<!-- rule: STAGE-BUILD-8 -->

## Ask, do not recall

`knowledge: <skill>` in the profile: ask it, cite the node path; never a source the profile does not name.

## Who carries this stage

`carrier.build: <name>`: use that skill or agent; none in this tool → do the stage as written here and say so in your
file. `carrier.guard:` applies to every file you write; `carrier.frontend:` to every page, template, stylesheet and
client script.
A skill under *The skills you load* whose rules carry ids (`{#<skill>/<slug>}`) is a rule set: the review checks
the change against the rule sets of the stages that write it — write by yours.

## The build file

```markdown
---
brief: <digest>                   (the runner writes it; keep it)
needs_human:                      (a `- <story>-<nn>` line per decision record — only when the run must stop)
contradiction:                    (only when the specification contradicting itself is why you ask)
applied:                          (a `- <story>-<nn>` line per answered record you applied)
back:                             (a refusal class the stage table sends elsewhere — `## Where a finding goes`)
causes:                           (a `- <why the failure could happen, and where it is fixed>` line per fix of a round)
---
# Build — <story id>

## Changed
| File | Why |
(one row per file this stage changed — the next stages read these files first. The rows' first column
is the pipeline's: the gate adds a row for every file the pipeline recorded as changed that no row names,
before it checks the table — never type the list; write the why for each row)

## Deviations from the plan
- <element>: <what differed and why>        (omit when there were none — "the plan held" is one word,
                                             not a restatement of its design notes)
```

That is the whole file: no criteria restated, no gate outcome; no hand-over edited after the gate ran.

## Do not

<!-- rule: STAGE-BUILD-NOT3 -->
<!-- rule: STAGE-BUILD-NOT4 -->
