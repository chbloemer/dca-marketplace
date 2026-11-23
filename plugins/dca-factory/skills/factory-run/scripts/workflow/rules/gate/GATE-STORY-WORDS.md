---
id: GATE-STORY-WORDS
title: A story names the words its sources know
part: check
stages:
- plan
reports:
- story-words
pass: every event in `publishes:` and in a criterion's backticked words stands in the context's glossary, every
  profile key a criterion names stands in the profile schema
note: a word its source does not know — said with the nearest known word, never refused
---

# GATE-STORY-WORDS

**When:** the backlog check runs over a story (`backlog --check`, `story-gate.py --check-backlog`), and the plan gate

**Why:** a story that names a word its sources do not carry stops the plan stage hours later for a question a script
could have said while the story was written. Read only where the story is structured — `publishes:` and backticked
code words in its criteria, a `name: value` only on a line that speaks of the profile — never free prose. The
glossary's designed words count as known.
