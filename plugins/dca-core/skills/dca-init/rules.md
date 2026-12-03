# dca-init — rule index

Generated from the skill's rule ids (SKILL.md) — never edit it: change the skill and generate it again.

applies_to: every part of a change (the skill names none)

One line per rule, `<id> | <the rule>`; a checklist's row keeps its cells. Cite a rule as `rule:<id>`. Read the skill's file a section is headed with only to understand one of its rules.

## SKILL.md

dca-init/inspect-first | write templates without inspecting the project.
dca-init/build-command | assume the build command: the wrapper where present, else `mvn` / `gradle`. Inspection records which; every command this and every other skill shows for the project uses it — `./mvnw` and `./gradlew` in the skills' examples stand for it.
dca-init/never-overwrite | overwrite an existing file silently — occupied target → ask.
dca-init/versions-looked-up | hardcode package versions from memory.
dca-init/dca-part-only | create a build, repository or stack, a browser runner or formatter.
dca-init/no-hand-written-rule | hand-write ArchUnit rules the catalog has — select sets, tune with `off`/`warn`/`ignore`, record reasons.
dca-init/modulith-only-with-modulith | add `dca-archunit-spring-modulith` without Spring Modulith on the class path — the base class does not load.
dca-init/stand-in-named | add a no-op `PlatformTransactionManager` silently: a named file with a comment saying what replaces it.
dca-init/architecture-test-on-debug | run the.NET architecture test against Release — `DcaArchitecture.Load` refuses (ArchUnitNET drops async state machines); a green Release run proves nothing.
dca-init/contexts-declared | skip context declarations — without `@BoundedContext` / `[BoundedContext]` context-scoped rules and the map check nothing.
dca-init/two-marker-policies | invent a third marker policy: migrate, or alias onto the package markers (or a role).
dca-init/installed-skills-only | name an uninstalled skill in the `AGENTS.md` section — a session told to use it improvises silently.
dca-init/no-example-code | scaffold example contexts, aggregates, use cases or ports — that is `/dca-new`.
