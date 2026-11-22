---
id: RUN-WINDOW-3
title: A stage a shared session left unfinished runs once on its own
part: decision
stages:
- test
- build
- tidy
- judge
- document
pass: the stage's own process writes its file; the run goes on to the gates it re-checks
fail: its own process writes no file either
goes.fail: stop
---

# RUN-WINDOW-3

**When:** a shared session ended its turn with the files of its earlier stages written and a later one's missing

**Why:** a session that ends after judging — or after building — has done nothing wrong; the stage it did not start
is run in a process of its own, once, instead of failing the story and the work already judged with it
