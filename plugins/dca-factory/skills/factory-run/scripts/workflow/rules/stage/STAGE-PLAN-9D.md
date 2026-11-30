---
id: STAGE-PLAN-9D
part: told
why: the plan named domain types without their fields' types; the build met the architecture check's refusal of a bare primitive in the domain and invented the value types afterwards, story after story
origin: 6bee167d
stages:
- plan
section: Do
order: 15
---

# STAGE-PLAN-9D

9d. **Every field and parameter of a new domain type has its type in the plan.** Where the project's architecture
   check refuses a bare primitive or a bare text in the domain (its rules say so — read them before you plan types),
   name the value type for each such field — new ones under `## Changes`, with the one invariant it holds or "none" —,
   so the build writes them first instead of meeting the refusal.
