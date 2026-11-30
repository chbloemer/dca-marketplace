---
id: GATE-DEPENDS-ON
title: The backlog is one graph without a cycle
part: check
stages:
- plan
reports:
- depends-on
pass: no story's `depends_on:` leads, directly or through other stories, back to itself
fail: a story's `depends_on:` closes a cycle — named with the stories on it; the release refuses it
---

# GATE-DEPENDS-ON

**When:** the backlog check runs over a story (`backlog --check`, `backlog release`), and the plan gate

**Why:** a story is released on facts outside its own text. A cycle through `depends_on:` can never start; read only
story by story, it surfaces at the plan stage, after an answer closed it. Read as one graph, the backlog refuses it
while the person who writes the dependency is there.
