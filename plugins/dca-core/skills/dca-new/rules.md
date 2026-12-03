# dca-new — rule index

Generated from the skill's rule ids (SKILL.md) — never edit it: change the skill and generate it again.

applies_to: every part of a change (the skill names none)

One line per rule, `<id> | <the rule>`; a checklist's row keeps its cells. Cite a rule as `rule:<id>`. Read the skill's file a section is headed with only to understand one of its rules.

## SKILL.md

dca-new/never-overwrite | Never overwrite an existing file. Target exists → ask "{path} already exists. Overwrite / skip / abort?", default skip.
dca-new/no-business-logic | No business logic — `dca-modelling` and the user fill it.
dca-new/repository-starts-minimal | Repository methods only `findById`/`save`; finders are project decisions.
dca-new/one-context-declaration | `package-info.java` only at the context root; C# one `{Context}Context` marker per context, never per layer.
dca-new/generator-not-memory | No skeleton from memory while a generator is reachable; no version from memory at all.
