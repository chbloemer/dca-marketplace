---
id: GATE-STORY-REVIEW
title: A released story was read by fresh readers
part: check
stages:
- plan
reports:
- story-review
pass: the story was released under a contract before 40, or its `review.md` was made on the story as it stands and
  leaves no row open
fail: released from contract 40 without `review.md`, with one made on an earlier text, or with a row left open — an
  `open` row not answered, or a `source-decides` row whose cited anchor does not resolve in its file or whose section
  lacks the cited word — from contract 43 an anchor `<file>#<anchor>`; a review made under an older contract keeps its
  `<file>:<line>`
note: the readers did not run — said, not refused
---

# GATE-STORY-REVIEW

**When:** the backlog check runs over a story, and the plan gate — for a story whose `approved_contract:` is 40 or
newer

**Why:** every question a story raises is asked while it is written, with the person there; a run asks no one. A cited
source is checked, never believed: a correction made without a question rests on a file, an anchor and a word that
exist. The anchor names an identity — a term, a heading, a criterion key, a symbol — so a line moved around it never
stops a story whose source still says it.
