---
id: STAGE-BACKLOG-5
part: told
why: a change no actor sees had to pose as a story with criteria and a red test it could never have
origin: 8eef8cee
section: Task
retired: describes a file's form for every reader, not what a stage does — it stays reference text in factory-run/reference/backlog-contract.md
---

# STAGE-BACKLOG-5

`kind: task` in a story's front matter makes it a change no actor sees: a refactoring, a judge's finding that
changes no behaviour, a dependency or build change, a unit test for an invariant that already holds. It has **no**
acceptance criteria — a criterion is behaviour, and behaviour that changes is a story with a red test; the plan gate
refuses a task with one. What it does stands in the body, in a sentence or two. `closes:` names the finding rows it
settles, `<story>#<n>` (the row's number in that story's `findings.md`) or `<name>#<n>` for a project finding
(`product/findings/<name>.md`, such as `flaky#1`), each open; the delivering gate sets them to `done`. It runs plan, build, tidy, judge and document — no test stage —, and its evidence is the existing suite: the
build and tidy gates run every test command the profile declares, whole, with the architecture, lint and format checks; a
test that existed before the task may not change what it expects (`tests-kept`), a new one may be added. What holds is what held: its
plan's spec delta may only move criteria between features of its context, word for word, where the task regroups its
code by feature (`- moves <key>: <from> → <to>`, `- adds feature <name>`). A task that cuts contexts anew moves criteria from one context to another the same way: `- moves <key>: <context>/<feature> → <context>/<feature>` (`<context>/context` for a context's own file), `- adds feature <context>/<name>` for a feature new to that context; the key may not stand in the other context already. A task that moves code moves its tests with it (`git mv`): a test kept means its behaviour and assertions kept — its file, `use` paths and crate may follow the code; `tests-kept` reads a moved test as kept. A move that makes a hand-over visible (an event on the stream) is a story for that visible part alone; the move itself stays a task. Taking a feature away is not a task — an actor sees it gone — but a story whose criterion is the absence.
