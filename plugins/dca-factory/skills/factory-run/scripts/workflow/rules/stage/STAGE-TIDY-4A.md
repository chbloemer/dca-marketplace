---
id: STAGE-TIDY-4A
part: told
why: the same sentence, comment or list was written out two to six times in a story's change, story after story, and a line in the agent instructions did not stop it; the judge found it every time
origin: d562b79a
finding: code/duplication
held_by: lesson
since: 2026-12-01
stages:
- tidy
section: Do
order: 4
---

# STAGE-TIDY-4A

4a. **Repeats first.** Run `factory-cli.py --repeats <story>`: it lists the lines the story's change added that stand
   more than once in the project — twice in the change, or once beside a copy that already stood. Lift each into one
   place (a constant, a function, the type that owns it, shared test support) and name the move in `## Moves`; a copy
   of what already stood is lifted by calling the place it was copied from — only where both must change does the
   original's file join the footprint (1). A copy across bounded contexts is never lifted here (sharing it is the
   plan's decision), and a repeat that is right (two tests that must say the same on their own) stays: name either
   under `## Left alone`, with why.
