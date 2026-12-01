---
id: STAGE-COMMON-38
part: told
why: a fix that hides a cause brings the same failure back elsewhere
origin: c2ef8e8c
held_by: GATE-FIX-CAUSE
section: Fix the cause, never only the symptom
order: 38
---

# STAGE-COMMON-38

Before changing code to make a refusal, a red test or a finding go away, name why it could happen at all — two writers
of one thing, state read from the wrong source, a dependence on the environment, a missing invariant — and fix it
there. A retry, a tolerance, a special case for one input, a skip, a wider pattern, a fallback, a sleep or a swallowed
error is no fix; it is allowed only where the cause is outside the system, and then named as such. The hand-over's block
names the cause of each fix under `causes:`, one `- <why it could happen, and where it is fixed>` line each.
