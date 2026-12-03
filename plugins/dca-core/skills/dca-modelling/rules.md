# dca-modelling — rule index

Generated from the skill's rule ids (SKILL.md, reference/failures.md) — never edit it: change the skill and generate it again.

applies_to: [domain, application]

One line per rule, `<id> | <the rule>`; a checklist's row keeps its cells. Cite a rule as `rule:<id>`. Read the skill's file a section is headed with only to understand one of its rules.

## SKILL.md

dca-modelling/conventions-from-project | Every package name, marker base class, suffix, test framework and folder name comes from `dca.profile.yaml`, the architecture test or the code — never from the examples here. Adapt to what is there; impose nothing the project does not use; no convention established → propose one and ask before writing.
dca-modelling/independent-facts-apart | Three+ states or ruled transitions → enum or value; independent facts (completed, archived) → separate fields, never one status. A glossary status wins.
dca-modelling/entity-identity-equality | An entity is equal by identity, never by its attributes.
dca-modelling/event-carries-ids-and-values | An event carries ids and value objects — what its readers need, the aggregate's id among them — never the aggregate, an entity or a snapshot of it.
dca-modelling/outcome-event-named-as-measured | Outcome event (what an epic's metric or key result measures, named before the code): a domain event of the context where the outcome happens, named exactly as the measure names it — no synonym, no translation. The aggregate raises it at the transition completing the flow; the use case publishes it.
dca-modelling/outcome-event-published-in-test | The use case completing the flow has a test that proves the outcome event published, with its values — observed where the application publishes it, never only through `domainEvents()`. The aggregate's unit test asserting the registration is not this proof.
dca-modelling/contract-in-published-language | An integration event carries primitives and published-language types only — no domain type of the publishing context.
dca-modelling/breaking-change-new-version | A breaking schema change is a new class with the same logical `name` and a raised `version`; the old one stays while a reader uses it.
dca-modelling/repository-context-wide | A repository is context-wide, in `{context}/application/shared/` — never in a feature folder, also when use cases are grouped `application/{feature}/{usecase}/`.
dca-modelling/owned-marked | it implements `Owned<OwnerId>`, owner held as a field;
dca-modelling/owned-event-carries-owner | an event asking for an effect on it carries the owner, so its use case loads through the owner too. `findById` stays for paths with no owner to name;
dca-modelling/owner-change-explicit | the owner changes only through an explicit operation after the use case proved the caller's right — use-case logic with its own tests.
dca-modelling/unowned-said | Nobody owns it → unmarked. No identity and the id is the secret (long random id in a link) → not `Owned`, and a comment beside it says so, so nobody reads it as forgotten. Reasoning: catalog decision *Ownership as a marker*.
dca-modelling/follow-ups-named | Generate a follow-up the task did not ask for — the report names it.

## reference/failures.md

dca-modelling/returned-refusal-shape | Returned: the input port returns a sealed `{Operation}Result` — one success case named for what happened, one nested record per refusal named after it implementing `Refusal`, ids and figures, no `Exception` suffix. One outcome → plain result record. Several successes, no refusal → may seal, no case marked `Refusal`.
dca-modelling/failure-placement | Placement: a domain failure beside the model raising it; a use-case failure with its use case, or `application/shared` when several raise it; an output-port failure beside its port; a refusal case nested in its result, never its own file.
