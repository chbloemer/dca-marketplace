---
runs_with: architecture
---

# Review rules the DCA rule suite holds

A rule a rule set names for citation (`{#<skill>/<slug>}`) that a rule of the DCA architecture suite checks in full
needs no reader: the suite is its judge. One row per rule.

- **Held** — `held by` names the suite's rules that together check the rule's condition in full. A delivery pipeline
  leaves the rule out of a project's review only where that project's suite runs every one of them: its set selected,
  not switched off or only warned, an experimental one opted in. Where it cannot tell, the rule stays in the review.
- **Checkable** — `held by` is empty; the last cell says how a check could hold the rule, a partial holder named with
  what remains. A rule moves to held by naming its holders in its row, once the suite checks it in full.
- A rule of a rule set without a row here needs a reader.

`## Holders` gives each rule named under `held by` its set and its maturity, as the rule libraries declare them
(`rules.json` of `dca-java` and `dca-dotnet`). The rule sets stay free of the method: they name their rules, this
table names what holds them.

## Rules

| rule | held by | how a check could hold it |
|---|---|---|
| `rule:review-hexagonal/dependencies-inward` | DCA-HEX-001, DCA-HEX-002, DCA-LAY-002, DCA-LAY-003, DCA-ONI-002 |  |
| `rule:review-hexagonal/plain-adapter-type` |  | output port with no application-side caller → flag (ArchUnit over callers); identity-port exception needs a marker |
| `rule:review-hexagonal/no-transaction-port` |  | partial: DCA-LAY-008 (exp.) covers transaction APIs only; add: no OutputPort with begin/commit/rollback or *UnitOfWork/*Transaction name |
| `rule:review-hexagonal/god-port` |  | partial: DCA-HEX-022 (exp.) holds an output port whose methods share no domain type across groups; one purpose per group and the header interface stay with the review |
| `rule:review-hexagonal/port-owned-by-application` | DCA-HEX-002, DCA-HEX-009, DCA-HEX-010 |  |
| `rule:review-hexagonal/adapter-direction` |  | partial: DCA-HEX-006/013 hold the call direction; DCA-HEX-018/019 (exp.) placement — switch them on |
| `rule:review-hexagonal/no-bypass` |  | partial: DCA-HEX-003, DCA-TAC-002 hold two of three; DCA-HEX-021 (exp.) holds the third — release it |
| `rule:review-hexagonal/port-interface-separate` | DCA-HEX-011 |  |
| `rule:review-hexagonal/immutable-command-result` | DCA-USE-004, DCA-USE-005, DCA-USE-007, DCA-USE-015 |  |
| `rule:review-hexagonal/one-use-case-one-method` |  | partial: DCA-USE-017 holds "nothing outside the input port"; add: an input port declares exactly one operation |
| `rule:review-hexagonal/no-framework-in-domain` | DCA-ONI-002, DCA-ONI-003, DCA-ADV-004, DCA-ADV-011, DCA-LAY-004 |  |
| `rule:review-hexagonal/transaction-placement` | DCA-LAY-004 |  |
| `rule:review-hexagonal/remote-outside-transaction` | DCA-USE-013 |  |
| `rule:review-hexagonal/no-domain-service-in-adapter` | DCA-HEX-012 |  |
| `rule:review-hexagonal/translate-at-edge` |  | partial: DCA-USE-010/011, DCA-NAM-007 hold DTO placement; add: *Response/persistence types hold no domain type as field |
| `rule:review-hexagonal/no-broad-catch` |  | partial: DCA-ERR-010 (exp.) covers port calls; extend to catch(Exception/RuntimeException) around input-port calls in adapters |
| `rule:review-hexagonal/no-transport-on-failure` | DCA-ERR-004 |  |
| `rule:review-ddd/root-only-entry` |  | partial: DCA-TAC-003/005/007 hold references and entry; raw UUID/Long id held by DCA-TAC-025 (exp.) — release it |
| `rule:review-ddd/no-hidden-lookup` |  | partial: DCA-TAC-027 (exp.); extend to resolver/callback parameters stored as fields |
| `rule:review-ddd/no-cross-context-import` | DCA-STR-003, DCA-STR-004, DCA-STR-006, DCA-MAP-008, DCA-MAP-009, DCA-MAP-011 |  |
| `rule:review-ddd/value-immutable` | DCA-TAC-010, DCA-TAC-011, DCA-TAC-012 |  |
| `rule:review-ddd/entity-has-identity` | DCA-TAC-004 |  |
| `rule:review-ddd/typed-id` |  | partial: DCA-TAC-025 (exp.) — release it; add: *Id-named String/UUID parameters in application |
| `rule:review-ddd/event-shape` |  | partial: DCA-ADV-001/008 hold immutability + timestamp; add: domain event name in past tense (suffix lint) |
| `rule:review-ddd/repository-for-roots` | DCA-TAC-016, DCA-TAC-017, DCA-TAC-018, DCA-TAC-021 |  |
| `rule:review-ddd/missed-aggregate` |  | partial: DCA-TAC-035 (exp.) holds the sign "the same concept written through two ports" for a declared root; a concept kept behind a store and never marked a root, and the store writing a whole state back, stay with the review |
| `rule:review-ddd/store-failure-in-application` |  | partial: DCA-ERR-009 (exp.) — release it; add: not-found failure types in application only |
| `rule:clean-code/primitive-obsession` |  | partial: DCA-TAC-025 (exp.) for domain types — release it; outside domain judgement |
| `rule:ubiquitous-language/no-technical-suffix-in-domain` |  | partial: DCA-NAM-010 holds Helper/Util/Impl; extend list with Dto/Entity/Manager (DCA-USE-010 holds DTO) |
| `rule:dca-discipline/no-blocking-bridge` |  | C#: no .Result/.Wait()/GetAwaiter().GetResult() on tasks in application/adapters (Roslyn analyzer) |
| `rule:dca-discipline/no-framework-on-use-case-api` |  | input port parameter/return types from no framework package (ArchUnit over InputPort signatures) |
| `rule:dca-discipline/integration-event-translated` |  | partial: DCA-STR-007/013, DCA-MAP-008 hold placement; add: events/ contract types reference no domain type |
| `rule:dca-discipline/owned-loaded-for-owner` |  | partial: DCA-TAC-026 (exp.) holds the lookup; add: use cases of an Owned aggregate call only the owner lookup |
| `rule:dca-discipline/searcher-owns-not-found` |  | partial: DCA-ERR-009 (exp.); add: domain layer declares no *NotFound failure |
| `rule:dca-modelling/entity-identity-equality` |  | entity equals/hashCode reference only the id field |
| `rule:dca-modelling/event-carries-ids-and-values` |  | domain event field types: ids, value objects, primitives — no aggregate/entity type |
| `rule:dca-modelling/outcome-event-published-in-test` |  | partial: GATE-OUTCOME-RAISED holds "raised in code"; add: a test of the completing use case references the event type |
| `rule:dca-modelling/contract-in-published-language` |  | integration event field types: primitives and published-language types only |
| `rule:dca-modelling/repository-context-wide` |  | partial: DCA-TAC-014 allows use-case-local; add: Repository interfaces only in {context}/application/shared |
| `rule:dca-modelling/owned-event-carries-owner` |  | events whose consumer loads an Owned aggregate carry the owner id type |
| `rule:dca-modelling/returned-refusal-shape` |  | partial: DCA-ERR-008 (exp. diagnostic); add: sealed {Operation}Result with one success case |
| `rule:dca-modelling/failure-placement` | DCA-ERR-002 |  |

## Holders

| holder | set | maturity |
|---|---|---|
| DCA-ADV-004 | advanced | released |
| DCA-ADV-011 | advanced | released |
| DCA-ERR-002 | errors | released |
| DCA-ERR-004 | errors | released |
| DCA-HEX-001 | hexagonal | released |
| DCA-HEX-002 | hexagonal | released |
| DCA-HEX-009 | hexagonal | released |
| DCA-HEX-010 | hexagonal | released |
| DCA-HEX-011 | hexagonal | released |
| DCA-HEX-012 | hexagonal | released |
| DCA-LAY-002 | layered | released |
| DCA-LAY-003 | layered | released |
| DCA-LAY-004 | layered | released |
| DCA-MAP-008 | contextmap | released |
| DCA-MAP-009 | contextmap | released |
| DCA-MAP-011 | contextmap | released |
| DCA-ONI-002 | onion | released |
| DCA-ONI-003 | onion | released |
| DCA-STR-003 | strategic | released |
| DCA-STR-004 | strategic | released |
| DCA-STR-006 | strategic | released |
| DCA-TAC-004 | tactical | released |
| DCA-TAC-010 | tactical | released |
| DCA-TAC-011 | tactical | released |
| DCA-TAC-012 | tactical | released |
| DCA-TAC-016 | tactical | released |
| DCA-TAC-017 | tactical | released |
| DCA-TAC-018 | tactical | released |
| DCA-TAC-021 | tactical | released |
| DCA-USE-004 | usecase | released |
| DCA-USE-005 | usecase | released |
| DCA-USE-007 | usecase | released |
| DCA-USE-013 | usecase | released |
| DCA-USE-015 | usecase | released |
