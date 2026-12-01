---
id: STAGE-TEST-ROUND
part: told
why: a strengthened green test needed a break to show it bites
origin: a2db7691
held_by: GATE-BREAK-PROOF
stages:
- test
section: A round sent back to this stage
order: 15
---

# STAGE-TEST-ROUND

A test strengthened in a round: the code already meets it, so it is never seen red — prove it bites with its
**break**, `.dca-factory/runs/<story>/breaks/<fully.qualified.Class>--<method>.patch` — a patch `git apply --check`
takes, the smallest production change removing what the new assertion checks (the word from the template, the link
from the page). The gate applies it on a scratch copy, wants red, records the test's new version; the tree stays. An unchanged
test needs no break. The gate lists the changed tests under `## Files`; add each break there.
