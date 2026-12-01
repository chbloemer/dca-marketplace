---
id: STAGE-BUILD-4
part: told
why: refusals mixed throwing and returning in one context, or were caught by a base type that also swallowed port failures
origin: cb147a90
held_by: GATE-COMMANDS, GATE-PLAN-FACTS
stages:
- build
section: Do
order: 5
---

# STAGE-BUILD-4

4. Use the project's building blocks and conventions (markers, base types, layout, error handling); its architecture
   suite is binding.
   - Expected refusals take `## Context`'s `refusals:` style — a case of the closed result or the failure type.
   - **Decide, then write**: every refusal before the first write.
   - A failure an output port declares: its contract's type, thrown by the adapter, caught by its concrete type in the
     use case, never a base type; no incoming adapter catches a base type that would also catch it.
   - Which base types and marker: the project's carriers say.
