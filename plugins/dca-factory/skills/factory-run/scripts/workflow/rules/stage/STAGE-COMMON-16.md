---
id: STAGE-COMMON-16
part: told
why: a document written after a judge that did not pass would document a story that goes back
origin: fbfbcc3f
held_by: RUN-VERDICT-1
section: One session, several stages
order: 16
---

# STAGE-COMMON-16

- Judge and document: write `judge.md` with its block's verdict first. Only on `verdict: pass` run the document skeleton,
  fill its block and table, cite paths from `## Paths` exactly, run the document gate and fix what it names (at most three
  attempts). Any other verdict: stop after `judge.md`, no `document.md`. No code change.
