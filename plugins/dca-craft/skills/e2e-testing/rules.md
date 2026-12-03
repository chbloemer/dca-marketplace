# e2e-testing — rule index

Generated from the skill's rule ids (SKILL.md) — never edit it: change the skill and generate it again.

applies_to: [tests, frontend]

One line per rule, `<id> | <the rule>`; a checklist's row keeps its cells. Cite a rule as `rule:<id>`. Read the skill's file a section is headed with only to understand one of its rules.

## SKILL.md

e2e-testing/paused-fake-clock | Counting, polling, expiring pages: fake clock installed before load at a fixed time, paused there, moved with `runFor`. Never a sleep or real wait.
e2e-testing/stand-in-browser-api | Browser APIs whose answer is the user's (notifications, geolocation, clipboard): replaced before load by a stand-in that records what it is asked and answers as the test decides. Both in `reference/setup.md`.
e2e-testing/no-source-reading | Reading the page's script or markup as text to infer browser behaviour is not a browser test.
e2e-testing/test-attribute-selector | By an explicit test attribute — never CSS class, id, XPath, structural navigation, or visible text (unless the text *is* the behaviour).
e2e-testing/attribute-in-template | No attribute → add it in the template first, then the test.
e2e-testing/one-flow | One business-meaningful flow, summarisable in one sentence; otherwise split. "Every button on this page" is a unit-test concern.
e2e-testing/assert-the-element | Assert the element, not the page — by selector, role or field, never the page's whole text.
e2e-testing/own-state | Each test brings its own state; passes alone and in any order. Start from the app's own reset or data unique to the test, asserting only about that data — never what an earlier test left.
e2e-testing/seeded-data-not-changed | Seeded data is shared: a test that changes a seeded record or needs an exact value creates its own record through the app and reads only that. Where the scenario itself names the seeded record and its exact value, the test runs on its own app started from the seed. A flow that only reads seeded data without exact values stays on the shared app.
e2e-testing/whole-suite-run | Run the whole suite once before handing over; passes alone, fails in the suite = not done.
e2e-testing/through-page-objects | Tests talk to Page Objects, never to the page.
e2e-testing/one-file-per-page | One file per page; a huge page splits into page plus fragment classes.
e2e-testing/selector-constants | Selector keys as constants, never inline.
e2e-testing/action-returns-page | Queries return data; actions return the next Page Object.
e2e-testing/url-validated | Constructor validates the URL.
e2e-testing/explicit-wait | Explicit waits — `waitFor(...)` inside the Page Object; never a sleep.
e2e-testing/regression-fixed-in-code | real regression | fix the production code, leave the test alone
e2e-testing/no-test-as-setup | A test method calling other "test" methods; one test as another's setup (use a helper or per-test hook).
e2e-testing/no-store-assertion | Repository or database assertions (integration-test territory).
e2e-testing/no-snapshot-primary | A visual snapshot as the primary assertion.
