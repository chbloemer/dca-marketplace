---
id: RUN-BACKLOG-3
title: A stop ends the run after the running stage
part: decision
pass: the running stage finishes — nothing new starts and the run ends 0
---

# RUN-BACKLOG-3

**When:** the stop record (`.dca-factory/stop`) asks this worker down — `down`, `drain --down`, or a hand `touch`

**Why:** a stop ends the run after the running stage
