---
id: STAGE-COMMON-35
part: told
why: each turn resends the whole session, so reads and searches taken one per turn multiplied a stage's input
origin: fbfbcc3f
section: Turns
order: 35
---

# STAGE-COMMON-35

Read files with Read, several in parallel, never in a loop. Each turn resends the whole session: batch independent
reads, searches and writes into one turn.
