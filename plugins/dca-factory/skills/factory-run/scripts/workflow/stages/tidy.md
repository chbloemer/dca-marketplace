---
name: tidy
role: tidies
order: 4
hand_over: tidy.md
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
- tidy.md
shell:
- git rm
- git mv
carries:
- brief
- needs_human
- contradiction
- applied
---

# tidy

The refactor step the build stage skips, taken with every test green and without changing behaviour — so its whole claim is that everything still holds: its gate runs the build's commands again after the refactor.

<!-- frame: what the stage is told, each rule by its marker -->

Read what every stage is told first (its file: in the prompt).

Input, nothing else — you start in a session of your own, without the earlier stages' context: the story, `plan.md`
with its `amendments.md`, `build.md`, the story's change `.dca-factory/evidence/<story>/story.diff` with the files it
touches (`changed.txt` beside it), the review findings the gate kept, `.dca-factory/runs/<story>/reviews.md`, and the
green code those files hold.
Every file you change is a row under `## Moves` — the gate writes the rows' first column from what you changed.
Output: the tidied code and `.dca-factory/runs/<story>/tidy.md`.

The refactor half of red–green–refactor: the only stage that improves code no criterion asks for — and it may not
change what the code *does*.

## Do

<!-- rule: STAGE-TIDY-1 -->
<!-- rule: STAGE-TIDY-2 -->
<!-- rule: STAGE-TIDY-3 -->
<!-- rule: STAGE-TIDY-4 -->
<!-- rule: STAGE-TIDY-4A -->
<!-- rule: STAGE-TIDY-6 -->
<!-- rule: STAGE-TIDY-10 -->

## Who carries this stage

`carrier.tidy: <name>`: use that skill or agent; none in this tool → do the stage as written here and say so in your
file. `carrier.guard:` applies to every file you write; `carrier.frontend:` to every page, template, stylesheet and
client script.
A skill under *The skills you load* whose rules carry ids (`{#<skill>/<slug>}`) is a rule set: the review checks
the change against the rule sets of the stages that write it — write by yours.

## The tidy file

```markdown
---
brief: <digest>                   (the runner writes it; keep it)
needs_human:                      (a `- <story>-<nn>` line per decision record — only when the run must stop)
contradiction:                    (only when the specification contradicting itself is why you ask)
applied:                          (a `- <story>-<nn>` line per answered record you applied)
---
# Tidy — <story id>

## Moves
| File | Move | Why it reads better |
(the first column is the pipeline's: the gate adds a row for every file you changed that no row names —
never type the list; write the move and why for each row)

## Left alone
- <what you saw and did not change>: <why — outside the footprint, or a design question>
```

No gate outcome here; no hand-over edited after the gate ran. Nothing to improve → empty `## Moves` with the reason:
a finished stage, better than a move made to have made one.

## Do not

<!-- rule: STAGE-TIDY-NOT2 -->
<!-- rule: STAGE-TIDY-NOT3 -->
