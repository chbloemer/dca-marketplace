---
id: GATE-SPEC-SHAPE
title: Every context's spec keeps its shape, and a main line broken before the story costs it no round
part: check
stages:
- test
- build
- tidy
- judge
- document
- integrate
reports:
- spec-shape
- main-spec
pass: every context's spec keeps its files, its keys and a glossary entry of `Type: Feature` for each feature folder
fail: the story's change leaves a context's spec out of shape (spec-shape, a round); or the main line's spec was out of shape before the story (main-spec, the run stops without a round)
---

# GATE-SPEC-SHAPE

**When:** a gate after plan runs

**Why:** a story that changes only a glossary checks no scenario file, so a feature's entry could move while its
scenarios stay — the next story that touches that context would be refused for what it did not do. The check compares
every context's spec where the story stands with the main line it started from (at the integrate gate: the main line as
it is now). What the story brought is the story's to mend in a round; what the main line had already is no stage's,
so it is named and the run stops without counting a round — a task or a person mends the main line, then the story
runs again from that stage.
