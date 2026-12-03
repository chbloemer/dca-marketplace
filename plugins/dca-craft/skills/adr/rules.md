# adr — rule index

Generated from the skill's rule ids (SKILL.md) — never edit it: change the skill and generate it again.

applies_to: []

One line per rule, `<id> | <the rule>`; a checklist's row keeps its cells. Cite a rule as `rule:<id>`. Read the skill's file a section is headed with only to understand one of its rules.

## SKILL.md

adr/accepted-immutable | Accepted = immutable. Change only by a new ADR that supersedes; the history is the point.
adr/file-name | Files: `NNNN-kebab-case-title.md`, 4-digit zero-padded — `0007-use-spring-modulith-instead-of-microservices.md`.
adr/no-placeholder-prose | Leave `Context`, `Decision`, `Consequences` empty with a comment cue — no placeholder prose; the user authors them.
adr/complete-before-accept | `Context`, `Decision`, `Consequences` all non-empty, else refuse and list what is missing.
adr/decision-stated | No clear "we will do X" in `Decision` → not an ADR yet.
adr/no-implementation-detail | Implementation detail → a code change, not an ADR.
adr/one-active-per-topic | Duplicate topic → warn, suggest `supersede`.
adr/trade-offs-named | No trade-offs in `Consequences`.
