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
   more than once in the project — twice in the change, or once beside a copy that already stood: a sentence, a
   comment, a long expression or list, a helper copied from another file. Lift each into one place (a
   constant, a function, the type that owns it, shared test support, a module both use) and name the move in `## Moves`. A copy of what already stood is lifted the cheapest way: the
   story's code calls the place it was copied from; only where both must change does the original's file join the
   footprint (1). A copy across bounded contexts is never lifted here — whether they share it is the plan's decision
   (a shared kernel, or each its own): name it under `## Left alone`; where a repeat is right — two tests that
   must say the same thing on their own — say why under `## Left alone`.
