---
id: RUN-SCHEDULE-5
title: A story runs in one place at a time
part: decision
pass: the process that holds the stage (`holder=` of its start) runs — the story is running, however old the start; where that process cannot be seen from this host, a start younger than `FACTORY_STALE_AFTER`, said as judged by age
note: the holding process ended — the story was interrupted, and is resumable; unseen and older than `FACTORY_STALE_AFTER` — possibly interrupted, said as judged by age
---

# RUN-SCHEDULE-5

**When:** a stage is open in a story's journal

**Why:** a story runs in one place at a time. Whether a stage still runs is a fact of the process holding it, never
of the time it has taken: a long stage is not a dead one. Only where the process cannot be observed (another host, a
session's own stage) does the age stand in, and the schedule says so
