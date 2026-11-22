---
id: STAGE-TIDY-4A
part: told
why: the same sentence, comment or list was written out two to six times in a story's change, story after story, and a line in the agent instructions did not stop it; the judge found it every time
stages:
- tidy
section: Do
order: 4
---

# STAGE-TIDY-4A

4a. **Repeats first.** Run `factory-cli.py --repeats <story>`: it lists the lines the story's change added more than
   once — a sentence, a comment, a long expression or list. Lift each into one place (a constant, a function, the
   type that owns it, shared test support) and name the move in `## Moves`; where a repeat is right — two tests that
   must say the same thing on their own — say why under `## Left alone`.
