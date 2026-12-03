# context-map — rule index

Generated from the skill's rule ids (SKILL.md) — never edit it: change the skill and generate it again.

applies_to: every part of a change (the skill names none)

One line per rule, `<id> | <the rule>`; a checklist's row keeps its cells. Cite a rule as `rule:<id>`. Read the skill's file a section is headed with only to understand one of its rules.

## SKILL.md

context-map/maps-differ-is-finding | A difference between them is a finding (planned not built, or built not designed) — never reconciled silently.
context-map/translation-named | Translation: where and how the downstream turns the upstream's model into its own (adapter or translator), or "none" for a Conformist.
context-map/relationship-has-reason | Reason: why this shape. A relationship without a reason is a draft, not a design.
context-map/questions-asked | Ask them; never answer them for the person.
context-map/designed-not-implemented | map OHS, downstream has no outgoing adapter for it → "designed but not implemented"
context-map/diverges-from-pattern | downstream imports upstream's domain types, map says OHS → "implementation diverges from the designed pattern"
context-map/built-not-designed | context in code not on map / on map not in code → "built without being designed" / "designed, not built yet"
context-map/classification-mismatch | map vs classification decision record → "classification mismatch — align map or record"
context-map/generic-over-invested | Generic with a rich model (aggregates, domain events, invariants) → "over-investment in a generic subdomain, or misclassified"
context-map/core-under-modelled | Core without invariants, only CRUD → "under-modelled core, or misclassified"
