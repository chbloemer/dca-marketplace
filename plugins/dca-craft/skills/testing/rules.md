# testing — rule index

Generated from the skill's rule ids (SKILL.md) — never edit it: change the skill and generate it again.

applies_to: [tests]

One line per rule, `<id> | <the rule>`; a checklist's row keeps its cells. Cite a rule as `rule:<id>`. Read the skill's file a section is headed with only to understand one of its rules.

## SKILL.md

testing/action-proven | C1 | Delete the action under test: does it stay green? | It proves nothing about the action. Assert the action's own outcome — or, in an adapter test whose stub answers with the outcome, name the test after the state the stub returns.
testing/adapter-test-named-by-state | C2 | Does an adapter test's name tell a sequence — `after…`, `when…`, `…AfterClearing`, `…AfterAFreshStart`, a verb of the action? | Its stub answered with the outcome; the test shows a state, never the change that led there. Name the state. The sequence is the port test's.
testing/stub-not-asserted | C3 | Does it assert what a stub or mock was arranged to return? | That is the stub, not the code. Assert what the code under test made of it, or drop the assertion.
testing/arrangement-asserted | C4 | Does a call that only arranges the precondition (a use case, an endpoint, a builder that can refuse) drop its result? | A refused arrangement leaves the test green on the wrong state. Assert the arrangement's result, or assert the state on the page before the action.
testing/stored-state-not-in-adapter-test | C5 | Does an adapter test assert what is stored, or a value the use case computes? | The stub answers what you told it. Move it to the port test.
testing/seen-red | C6 | Was it never seen red on its assertion (only on a missing class or wiring)? | Not yet trusted. Break the production code minimally, see red, revert.
testing/existing-helper | Find the existing helper before writing one, and call it.
testing/one-shared-helper | A helper a second test file needs moves to the suite's one shared place — a support module, a test-fixtures source set, a shared test project — the moment it would be copied; never a second copy beside the first.
testing/no-stack-change | A new dependency, source set or runner is the person's stack decision, never part of writing a test.
testing/one-e2e-per-story | One scenario per story — its happy path — gets the e2e test. The rest below the surface; a `Then` only a browser observes is the exception, reason written down.
testing/use-case-once-through-port | A use case is tested once, through its input port, never once per adapter, never with output ports mocked: a mocked output port proves the mock, and the adapter behind it is the thing most likely to be wrong. Real outgoing adapters and the project's own database; an external system stubbed at the protocol, never mocked at the port, never called for real.
testing/published-event-asserted | An event the use case publishes — domain or integration — is proven where the application publishes it, with its values: a recorder of the published events, a listener the test registers, the outbox, the receiving system's stub. Never by the list of events the aggregate registered: it stays green when the use case never publishes. That list is the aggregate's unit test.
testing/adapter-test-where-adapter-produces | Adapter test only where the adapter itself produces what the `Then` says (quoted text, status, redirect, mark). A value the use case computes (trimmed, counted, sorted) and the page shows gets the port test alone: an adapter test of it either repeats the port test or claims a computation its stub never ran.
testing/refusal-tested-twice | A refusal the page shows needs both: port test proves which refusal; adapter test proves the text, its stub answering with that same refusal — same returned case or the very failure type, never a parent or generic one.
testing/invariant-unit-test | Every invariant of a domain type has its own unit test, guards included; a guard nobody named is not written.
testing/adapter-case-tested | An adapter case no scenario names (malformed body, timeout) gets its own test.
testing/port-contract-test | Output port with several adapters: each passes one contract test of what the port promises.
testing/fresh-fixture | Fresh fixture, every level. A test creates what it needs with its own values (title from the test name plus a random part, its own user) and reads no data another test can change. Store reset before each test is allowed; unique data is better (parallel runs). Seed data is shared: a test that changes a seeded record or needs one of its values exact creates its own. Smell: Interacting Tests — "expected 2 rows, got 4", only on the build server.
testing/visible-fixture | Visible, minimal fixture. What the outcome depends on stands in the test — no seed row, no hidden builder default (Mystery Guest). Minimal Fixture: no general fixture shared by tests needing different parts. Builders may default; the test states the values its outcome depends on (DAMP over DRY).
testing/named-after-behaviour | One behaviour, named after what it proves. `refusesAnEmptyTitle`, `showsTwoOfThreeTasksOpen` — what a caller observes; never the method under test, never a criterion's key or number. A test that stays green with the action deleted does not name the action: an adapter test whose stub answers with the outcome is named after the state it shows, never after the change that led there (C1, C2).
testing/can-turn-red | A test can turn red. Seen red on its assertion — not a missing class or wiring error — before trusted. Ask of every assertion: with the behaviour absent, would it turn red? Always green whatever the code does: a stub returning the expected answer, an assertion inside an `if`, an absence checked before the page reacted, an assertion on a mechanism the code does not use. Behaviour already there: break the production code minimally, see red, revert — mutation testing by hand.
testing/no-logic | No logic in a test. No loop, condition, or expected value built from parts. Cases that fail apart are separate tests. A helper that makes a value unique is fixture: keep it in a variable, assert against it.
testing/state-over-interaction | State over interaction. Assert an interaction only where it is the outcome: a message to a system the application does not own, an event published, an incoming adapter's translation (the command it hands its port, or not calling the use case for unparseable input). A stub's return is never the asserted result. Never mock what you test or a value object.
testing/injected-time | Time and randomness injected; the test fixes them. Never `now()` in the code under test.
testing/no-sleep | No fixed sleep. Poll for the resulting state with a timeout.
testing/flaky-fixed | A flaky test is fixed at once — never retried green, never deferred. Its cause is usually one of these rules.
testing/stable-locator | Select by a stable marker, never by position among siblings. Use the element's own marker and the data the test created. Holds for every level that reads a page, adapter tests included.
testing/swap-turns-red | Test data a swap would turn red. Two quantities or names sharing a value let the code mix them up and stay green; give each its own.
testing/held-test-kept | A test that held before is not rewritten to match new code. Add a case; change an old expectation only where the requirement changed, and say so. Rearranging (a new constructor argument, a locator naming the same markers on a new path) keeps every assertion, expected value and matcher.
testing/no-scratch-test | A spike or scratch test left behind.
