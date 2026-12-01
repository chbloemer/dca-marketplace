---
id: STAGE-INTEGRATE-1
part: told
why: unknown
origin: c6b5a764
held_by: none: how a conflict is read is the stage's
stages:
- integrate
section: Do
order: 1
---

# STAGE-INTEGRATE-1

1. Read the story, its plan, then every conflicted file. `<<<<<<<`…`=======` is the story's side, `=======`…`>>>>>>>`
   the main line's. `git log --oneline -5 <target>` and `git diff <target>...HEAD -- <file>` show what each side meant.
