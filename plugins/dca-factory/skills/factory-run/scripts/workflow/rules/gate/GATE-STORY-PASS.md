---
id: GATE-STORY-PASS
title: A delivery rests on one pass through every stage
part: check
reports:
- story-pass
pass: every hand-over is of this pass, the judge said pass and the story is unchanged since the plan
fail: a hand-over is missing or from an earlier pass, there is no `verdict: pass`, or the story changed since the plan — a round runs from where the story's state resumes: the stage of the missing pass, plan for a changed story
goes.fail: again
skip: there is no story digest from the plan gate
---

# GATE-STORY-PASS

**When:** the document gate runs

**Why:** a delivery rests on one pass through every stage of the current story

A stage's file holds while a gate that read it let the story on with every stage file up to it as it stands now (the
`read=` its journal line recorded) — never by which file was written after which; a change of an earlier file undoes
it, a change of the plan's amendments does not. A file no gate reads before the document gate (the judge's) holds
where it was written after the file ahead of it.
