---
id: STAGE-COMMON-34
part: told
why: unattended stages lost turns on commands the runner refused, scripts fed on stdin above all
origin: 083e9339
section: The shell a stage has
order: 34
---

# STAGE-COMMON-34

Allowed without asking (the prompt lists them): the gate, the cli, the profile's commands, `cd`, `ls`, `cat`, `head`,
`tail`, `wc`, `sort`, `grep`, `diff`, `pwd`, `git status`, `git diff`, `git log`, `git ls-files`, `git apply --check`
(trying a break patch), `git rm` (a file the plan marks `removed`), `git mv` (a file the plan removes at one path and
adds at another — its bytes kept; write a first new file in the destination folder before, `mkdir` is not allowed). List with Glob, search with Grep, write with Write.
Anything else is refused unattended and the turn is lost. Change files with the editor tools, never a script on stdin
(`python3 -` with a heredoc) — refused three times per story on the bench.
