# Resolved configuration shared by dca-init and dca-new

`dca-init` writes it for every project, the vendored catalog included, as flat `key: value` lines into
`dca.profile.yaml` at the project root; every key optional, an absent one takes its default. `dca-new` reads these
keys and the current architecture test and properties before rendering. Keep every other line of the file.
Dependencies or overrides changed → refresh these keys from the actual resolved preset report; never infer Spring from
Java alone.

Record: language, base package/root namespace, actual framework preset and detection/explicit origin, exact
injectable and transactional annotation FQNs (or empty), transaction mode (declarative/explicit/none), configured
operation containers, the naming suffixes, and verification command. Role overrides in DcaLayout take precedence over
preset defaults. Use the installed preset's literal role lists, third-party providers included; never guess an
annotation.

The suffixes are the ones the architecture test holds the project to — `use_case_suffix`, `input_port_suffix`,
`repository_suffix`, `controller_suffix`, `rest_controller_suffix` — from decision D on a fresh install, from the
existing `DcaLayout`'s `with*Suffix(...)` / `With*Suffix(...)` calls on a retrofit; without a call, the library's
default (`UseCase`, `InputPort`, `Repository`, `Controller`, `Resource`; .NET `Controller` for both controller
kinds). A plan, a modelling skill or a delivery stage reads them to name a new element before the suite runs.

Beside them, `failure_suffix:` holds what no suite resolves (`Exception` by default, or `none`): the suffix of every
domain and use-case failure, whose name is the rule it breaks. Keep a value the team set.

For Java use-case templates:

| Value | spring, declarative write | none, constructor wiring |
|---|---|---|
| injectableImport | `import org.springframework.stereotype.Service;` | empty |
| injectableAnnotation | `@Service` | empty |
| transactionalImport | `import org.springframework.transaction.annotation.Transactional;` | empty |
| transactionalAnnotation | `@Transactional` | empty |
| wiring | component scan or explicit configuration | render `Configuration.java.tmpl`; host calls its factory |

Queries and explicit-boundary writes leave transactional import/annotation empty. A command that publishes still
needs a real transaction implementation: for none, draw an explicit boundary around load/mutate/save/publish. An
annotation only supplies metadata; configure the runtime transaction manager separately. `DCA-NAM-002` lists use cases without an injectable stereotype
for information and never fails. Other
presets use their resolved role FQNs; injectable empty → explicit constructor wiring as with none. `.NET` uses
constructor injection and the project's registration style; write operations use ITransactionBoundary.

Render placeholders, conditionals and imports completely; unresolved placeholders fail the smoke check.
