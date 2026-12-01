---
id: STAGE-COMMON-2
part: told
why: a session mistook the worker that started it for a second writer in its working copy
origin: fbfbcc3f
held_by: none: only the stage can mistake its own worker for a second writer
section: A session the runner started
order: 2
---

# STAGE-COMMON-2

- The runner holds the checkout; the worker named at session start is the one that started you, not a second writer.
