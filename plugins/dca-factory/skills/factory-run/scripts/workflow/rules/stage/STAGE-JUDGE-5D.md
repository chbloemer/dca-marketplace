---
id: STAGE-JUDGE-5D
part: told
why: a change that hid a failure's cause passed review, and the same failure came back elsewhere
origin: c2ef8e8c
held_by: GATE-FIX-CAUSE
stages:
- judge
section: Do
order: 9
---

# STAGE-JUDGE-5D

5d. A **symptom fix** — the change adds a retry, a tolerance, a special case for one input, a skip, a wider pattern, a
   fallback, a sleep or a swallowed error to make a refusal, a red test or a finding go away, and names no cause
   outside the system that it answers — is a confirmed `major`: `Target` code (or test), `Type` symptom-fix,
   `Qualifier` incorrect; the fix is the cause, named and fixed where it arises. Named and truly outside the system (a
   remote service's documented rate limit, a platform's known flaw): no finding.
