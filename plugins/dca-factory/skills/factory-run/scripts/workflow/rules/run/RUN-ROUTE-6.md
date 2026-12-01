---
id: RUN-ROUTE-6
title: A stage that cannot decide stops and asks
part: decision
fail: the question names no record (a hand-over of an older contract's `## needs-human`) — the run exits 1
goes.fail: stop
ask: the block's `needs_human:` names a record — the story waits for it (exit 3)
goes.ask: stop
---

# RUN-ROUTE-6

**When:** a stage's hand-over names a record in its block's `needs_human:`

**Why:** a stage that cannot decide stops and asks
