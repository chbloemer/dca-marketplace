# Review rules the factory's gate holds

A rule a rule set names for citation (`{#<skill>/<slug>}`) that a check of the story gate holds in full needs no
reader: the gate is its judge, on every story it runs. One row per rule.

- **Held** — `held by` names the gate's checks (`GATE-*`, each a rule of `workflow/rules/gate/`) that together hold the
  rule's condition in full. The factory leaves the rule out of the review of every project it runs.
- **Checkable** — `held by` is empty; the last cell says how a check could hold the rule, a partial holder named with
  what remains. A rule moves to held by naming its holders in its row, once a check holds it in full.
- A rule of a rule set without a row here, and without one in a `holders.md` of an installed skill, needs a reader.

A rule another check holds — a project's architecture rule suite — has its row beside that suite's skill, in its
`holders.md`, never here.

## Rules

| rule | held by | how a check could hold it |
|---|---|---|
| `rule:review-hexagonal/one-refusal-style` |  | per context: input ports either all return sealed results or all throw — count both, mixed → finding |
| `rule:review-hexagonal/one-handler-per-context` |  | count exception handlers per context in adapter/incoming; a global handler referencing a context failure type → finding |
| `rule:review-hexagonal/every-case-answered` |  | switch over a sealed result with a default branch → finding (static analysis / compiler exhaustiveness) |
| `rule:review-hexagonal/problem-document` |  | exception handlers return ProblemDetail/ProblemDetails type only |
| `rule:review-hexagonal/adapter-words` |  | no getMessage()/.Message call in incoming adapters on a failure type |
| `rule:testing/action-proven` |  | mutation testing: delete the call under test, suite stays green → finding (gate over a mutant run) |
| `rule:testing/adapter-test-named-by-state` |  | test-name lint in adapter tests: after…/when…/…After… patterns → finding |
| `rule:testing/seen-red` | GATE-TESTS-RED, GATE-RED-PROOF, GATE-BREAK-PROOF |  |
| `rule:testing/one-shared-helper` |  | same helper (name/body) declared in two test files → finding (duplicate detection over test sources) |
| `rule:testing/no-stack-change` |  | gate: the test stage diff touches no build file / dependency / source-set declaration |
| `rule:testing/one-e2e-per-story` | GATE-HAPPY-PATH, GATE-LEVELS, GATE-PLAN-LEVELS |  |
| `rule:testing/use-case-once-through-port` |  | use-case tests may not mock OutputPort types; one test class per input port |
| `rule:testing/published-event-asserted` |  | use case publishing an event type → its port test references that event type |
| `rule:testing/adapter-test-where-adapter-produces` | GATE-ADAPTER-SHAPE |  |
| `rule:testing/invariant-unit-test` | GATE-INVARIANTS, GATE-INVARIANTS-COVER, GATE-INVARIANT-BREAKS |  |
| `rule:testing/port-contract-test` |  | output port with ≥2 implementations → each implementation has a test subclassing one contract test |
| `rule:testing/can-turn-red` | GATE-BREAK-PROOF, GATE-RED-PROOF, GATE-INVARIANT-BREAKS |  |
| `rule:testing/no-logic` |  | lint test bodies: no loop/if/ternary/string building in a test method |
| `rule:testing/injected-time` |  | no now()/Instant.now/DateTime.Now/random in production code outside one clock/random adapter |
| `rule:testing/no-sleep` |  | no Thread.sleep/Task.Delay/waitForTimeout in test sources |
| `rule:testing/stable-locator` |  | e2e lint: no nth()/:nth-child/index locators; selectors by data-test |
| `rule:testing/held-test-kept` |  | gate: assertion lines of tests that existed before the story changed only where the plan names the requirement |
| `rule:review-ddd/decide-then-write` |  | in a use-case method no throw/refusal return after the first repository save call (control-flow analysis) |
| `rule:review-ddd/closed-result` |  | result type with ≥3 boolean/nullable fields → finding |
| `rule:clean-code/no-encoding` |  | linter: no Hungarian/I-/m_ prefixes (Checkstyle/analyzer naming rule) |
| `rule:clean-code/parameter-object` |  | linter: >3 parameters (PMD ExcessiveParameterList / CA analyzer) |
| `rule:clean-code/no-flag-parameter` |  | linter: boolean parameter on public method (Sonar S2301) |
| `rule:clean-code/open-closed` |  | linter: switch/instanceof chain over subtypes |
| `rule:clean-code/substitutable` |  | override throwing UnsupportedOperationException/NotSupportedException |
| `rule:clean-code/no-restating-comment` |  | linter: commented-out code, journal lines, old ownerless TODO (Sonar S125) |
| `rule:clean-code/long-method` |  | linter: method length threshold |
| `rule:clean-code/long-parameter-list` |  | linter: parameter count threshold |
| `rule:clean-code/data-clumps` |  | same 3+ parameter group in several signatures (static analysis) |
| `rule:clean-code/message-chains` |  | linter: Law of Demeter chain length |
| `rule:clean-code/dead-code` |  | compiler/linter unused-member warnings as errors |
| `rule:clean-code/duplicate-code` |  | copy-paste detector (CPD / jscpd) with a threshold |
| `rule:frontend/one-styling-method` |  | stylelint/repo check: one styling method (no CSS file beside utility classes / CSS-in-JS) |
| `rule:frontend/one-primary-action` |  | DOM check per rendered view: ≤1 primary-variant button |
| `rule:frontend/typefaces-and-scale` |  | stylelint: font-family/size/colour only via tokens |
| `rule:frontend/layer-order` |  | stylelint: one @layer order statement, matching the list |
| `rule:frontend/no-id-no-important` |  | stylelint selector-max-id 0, declaration-no-important outside utilities |
| `rule:frontend/file-per-component` |  | file layout check: one style module per component file |
| `rule:frontend/no-reach-in` |  | stylelint plugin: selector with two block classes sets only placement properties |
| `rule:frontend/own-classes-only` |  | template lint: a component passes no class to a child |
| `rule:frontend/prose-zone` |  | stylelint: tag selectors only under .prose |
| `rule:frontend/class-for-style-only` |  | lint tests/scripts: selectors by data-test/data-*, never style classes |
| `rule:frontend/state-in-attributes` |  | stylelint/template lint: no is-*/active/error state classes |
| `rule:frontend/tone-on-root` |  | stylelint: tone custom properties not set on :root |
| `rule:frontend/token-per-decision` |  | stylelint: no literal colour/font/length outside token file |
| `rule:frontend/state-aliases-semantic` |  | token file check: state tokens reference semantic tokens |
| `rule:frontend/hook-fallback` |  | stylelint: var(--block-*) always with a fallback |
| `rule:frontend/token-names` |  | stylelint custom-property-pattern |
| `rule:frontend/two-theme-axes` |  | theme file check: every theme defines light and dark |
| `rule:frontend/theme-file` |  | theme file check: only public tokens reassigned; example lists all |
| `rule:frontend/spacing-scale` |  | stylelint: margin/padding/gap only var(--space-*) |
| `rule:frontend/parent-spaces-children` |  | stylelint: no outer margin on component root selectors |
| `rule:frontend/type-floors` |  | stylelint/token check: text tokens ≥ floors, rem |
| `rule:frontend/control-sizes` |  | stylelint: control height/size via --control-* |
| `rule:frontend/svg-icons` |  | template lint: no glyph characters as icons; svg aria-hidden |
| `rule:frontend/container-queries` |  | stylelint: @media only in page-frame files |
| `rule:frontend/named-widths` |  | stylelint: max-width only via width tokens |
| `rule:frontend/field-is-form-row` |  | axe: label, aria-describedby rules on rendered pages |
| `rule:frontend/landmarks` |  | axe: landmark, skip-link, one h1, lang |
| `rule:frontend/view-composes` |  | template lint: no style attribute / colour in view files |
| `rule:frontend/heading-order` |  | axe heading-order |
| `rule:frontend/wcag-aa` |  | axe color-contrast, reflow and target-size checks in both schemes |
| `rule:frontend/native-first` |  | axe/template lint: no click handler on div/span |
| `rule:frontend/motion-and-forced-colors` |  | stylelint: animations inside prefers-reduced-motion guard; logical properties |
| `rule:frontend/house-contrast` |  | contrast check of token pairs against house ratios |
| `rule:frontend/escaping-and-csp` |  | lint raw-html bypasses; CSP header test |
| `rule:frontend/gallery-complete` |  | gallery test: every component has a fixture per state |
| `rule:ubiquitous-language/one-glossary-per-context` |  | file check: one glossary.md per context under the spec, none beside code |
| `rule:ubiquitous-language/shared-term-defined-once` |  | glossary check: a term heading in at most one glossary unless shared kernel |
| `rule:ubiquitous-language/words-in-the-glossary` |  | partial: file check: every designed context has a glossary (GATE-GLOSSARY holds only proposed terms) |
| `rule:ubiquitous-language/required-fields` |  | glossary lint: Definition and Type present per entry |
| `rule:ubiquitous-language/type-from-list` |  | glossary lint: Type value from the fixed list |
| `rule:ubiquitous-language/code-follows-entry` |  | compare code identifiers with the entries' code words |
| `rule:ubiquitous-language/operation-verb-from-glossary` |  | compare input-port/method verbs with the term's Operations |
| `rule:ubiquitous-language/no-deprecated-synonym` |  | grep identifiers for struck-through glossary words |
| `rule:ubiquitous-language/no-implementation-verb` |  | name lint: process*/execute*/handle* in domain/application |
| `rule:e2e-testing/paused-fake-clock` |  | e2e lint: tests of timed pages install the fake clock before load; no waitForTimeout |
| `rule:e2e-testing/no-source-reading` |  | e2e lint: no request/fetch of .js/.html read as text in browser tests |
| `rule:e2e-testing/test-attribute-selector` |  | e2e lint: locators only by data-test/role; no CSS class, id, XPath |
| `rule:e2e-testing/attribute-in-template` |  | every data-test key used in tests exists in a template |
| `rule:e2e-testing/assert-the-element` |  | e2e lint: no assertion on body/page whole text |
| `rule:e2e-testing/whole-suite-run` | GATE-SUITE |  |
| `rule:e2e-testing/through-page-objects` |  | e2e lint: test files call no page.* API directly |
| `rule:e2e-testing/selector-constants` |  | e2e lint: no inline selector strings in Page Object methods |
| `rule:e2e-testing/action-returns-page` |  | type check: Page Object action methods return a Page Object type |
| `rule:e2e-testing/url-validated` |  | Page Object constructors contain a URL assertion |
| `rule:e2e-testing/explicit-wait` |  | e2e lint: no sleep/waitForTimeout |
| `rule:e2e-testing/no-test-as-setup` |  | lint: a test method calls no other test method |
| `rule:e2e-testing/no-store-assertion` |  | e2e sources import no repository/database client |
| `rule:e2e-testing/no-snapshot-primary` |  | e2e lint: a test whose only assertion is a screenshot comparison |
| `rule:dca-modelling/outcome-event-named-as-measured` | GATE-OUTCOME |  |
