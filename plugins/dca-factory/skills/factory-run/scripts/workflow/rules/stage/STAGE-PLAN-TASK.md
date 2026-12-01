---
id: STAGE-PLAN-TASK
part: told
why: a change meant to touch no behaviour could alter an answer or a stored value without becoming a story
origin: 8eef8cee
held_by: GATE-TASK
stages:
- plan
kinds:
- task
section: Task mode
order: 18
---

# STAGE-PLAN-TASK

`kind: task`: no actor-visible change, no criterion. The plan: `## Context`, `## Changes`, `## Files` (`changes: new` /
`changes: removed`), `## Invariants` only where a domain type changes; no criteria, levels or `## Changed tests`.
`## Spec delta` only where the task regroups its context by feature (9f): one `- moves <key>: <from> → <to>` per
criterion whose use case moves (`context` for the context's own file), `- adds feature <name>` with its glossary
proposal (9b) for a new one; from one context to another `- moves <key>: <context>/<feature> → <context>/<feature>`
(`<context>/context` for a context's own file) and `- adds feature <context>/<name>`; anything else there the plan gate
refuses. An existing test stays, except following a type or method the task renames — no question: list the
file with `changes: follows the renamed <old> → <new>`; the gate reads the rename from the tree. Name the finding rows
`closes:` settles and where each sits in today's code (a row's `file:line` is where it was seen, not where it is). A
row no longer there → `## Rows already fixed` (`- <row>: <what is there now>`), nothing changed for it; a row whose fix
would change a word an actor sees (a command's output, a journal word, a gate's text) → `## Rows left open`
(`- <row>: <the word>`), left as it is — the delivery keeps that row open, a story takes it. Behaviour would change after all (an answer, a page, a stored value) →
`needs_human:`: it is a story.
