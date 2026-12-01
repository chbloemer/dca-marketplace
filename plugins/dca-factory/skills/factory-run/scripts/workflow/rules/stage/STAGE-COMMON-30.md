---
id: STAGE-COMMON-30
part: told
why: a stage question lived only in its transcript, so no other session found it and its answer had no place to land
origin: f3a39296
held_by: GATE-DECISIONS, RUN-ROUTE-6
section: A question is a decision record
order: 30
---

# STAGE-COMMON-30

A stage that cannot go on still writes its file, its block's `needs_human:` naming a **decision record**
(`- <story>-<nn>`, at `<story>/decisions/<nn>.md`, `nn` the story's next two-digit number), and stops at once — in
a session carrying several stages, no later stage runs. The record holds the question, the options, the evidence
read, your recommendation, never an answer. The story file and every `## Answer` are the person's; a change to
them stops the story. Shape: `factory-run/templates/decision.md.tmpl`; the gate reads exactly this front matter
and refuses a record whose `id:` or `story:` does not match its place (`GATE-DECISIONS`):
