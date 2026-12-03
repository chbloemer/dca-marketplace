# frontend — rule index

Generated from the skill's rule ids (SKILL.md) — never edit it: change the skill and generate it again.

applies_to: [frontend]

One line per rule, `<id> | <the rule>`; a checklist's row keeps its cells. Cite a rule as `rule:<id>`. Read the skill's file a section is headed with only to understand one of its rules.

## SKILL.md

frontend/one-styling-method | Never mix styling methods.
frontend/one-primary-action | One primary action per view; the rest visibly secondary.
frontend/hierarchy-before-size | Hierarchy through weight, colour, space before size — no sixth font size.
frontend/group-spacing | Space inside a group < space between groups.
frontend/one-alignment-line | One alignment line per region.
frontend/typefaces-and-scale | ≤ 2 typefaces, steps of one type scale, colours of the token set.
frontend/colour-never-alone | Colour never alone — a state also has a word or a shape.
frontend/every-state-visible | Every state visible: hover, focus, selected, disabled, invalid, busy, empty.
frontend/layer-order | `@layer reset, base, tokens, layout, components, utilities;` once. A theme file may be unlayered (wins); third-party CSS into a named layer.
frontend/no-id-no-important | One class per selector where possible; no ids; `!important` only in `utilities` and `forced-colors`/reduced-motion overrides.
frontend/file-per-component | One file/style module per component, named like it; tokens in one file; layout primitives in one.
frontend/few-utilities | Utilities: a few helpers in the last layer, not a second method.
frontend/one-owner-per-style | One owner per style: markup and styles together (partial + block, component + style module); nothing else renders that markup.
frontend/no-reach-in | No reach-in: a rule naming two components only places the inner one (margin, grid area, order, alignment) — never colour, font, padding, border, size. `:deep`, `:global`, `::part` = reviewed exception.
frontend/own-classes-only | A component writes only its own classes; children get content via props, slots, parameters — never a class.
frontend/root-named-for-what-it-is | All methods: root named for what it *is*, never position or look; variant = attribute or own modifier; no unscoped descendant selector except owned children.
frontend/prose-zone | Content zone: outside text (markdown, CMS, long help) styled by tag selectors only inside one `.prose` block.
frontend/class-for-style-only | Classes for style, `data-test` for tests, `data-*` for state/behaviour. Tests never select by style class; scripts never read a style class for behaviour.
frontend/state-in-attributes | State = attribute: ARIA state where one exists, else `data-state="…"`. No `is-open`/`active`/`error` classes, no script-toggled state class (React/Vue too).
frontend/tone-on-root | One state→tone mapping on the component root, never `:root` (leaks into nested components): `.pill[data-state="fail"] { --tone: var(--color-danger); }`; the component paints with `--tone`.
frontend/product-state-words | State words from the product, identical in markup, script, copy, tests.
frontend/state-keyed-by-id | UI state keyed by item id + place shown, never position. Shareable/reloadable state lives in the URL.
frontend/token-per-decision | Every design decision is a custom property; no other literal colour, font stack or length (hairlines and check-allowed values excepted).
frontend/state-aliases-semantic | Product states alias semantic tokens.
frontend/hook-fallback | Hooks with fallback: `background: var(--button-bg, var(--color-action));`.
frontend/public-tokens | Public tokens = semantic tier + documented hooks; only these a theme may override.
frontend/token-names | Names: `--<category>-<role>[-<variant>]`, hooks `--<block>-<property>`; no synonyms.
frontend/two-theme-axes | Two axes: `data-theme="<name>"` (colour world) and `data-scheme="light|dark"` (absent: system decides); every theme has both schemes, via `light-dark()` — never a second stylesheet or per-component overrides.
frontend/theme-file | A theme = one file reassigning public tokens only; an example theme lists every public token.
frontend/spacing-scale | One spacing scale `--space-1 … --space-8` for every margin, padding, gap. Optional `--density` factor, `clamp()`.
frontend/parent-spaces-children | Components own padding, no outer margin; parents space children. A project whose components carry a bottom margin (GOV.UK) keeps it.
frontend/type-floors | Type scale `--text-xs … --text-3xl`, ratio ~1.2–1.25, `rem`. Floors (house rule): body 16 px, small reading text (hint, card line, figure) 14 px, fine print (column head, caps label, count) 12 px; drawings at drawn size.
frontend/no-fixed-text-height | Line height 1.4–1.6 reading, tighter headings; no fixed heights on text boxes.
frontend/control-sizes | Control sizes `--control-s|m|l` for every button, select, input, chip; smallest ≥ 24×24 px.
frontend/svg-icons | Icons: SVG/CSS with `aria-hidden="true"`, name on the control — never a font glyph (×, ▾).
frontend/named-insets | Named insets: alignment offsets are tokens computed from their parts, never eyeballed numbers.
frontend/intrinsic-primitives | Intrinsic primitives, no visual style: stack, cluster, sidebar, switcher, center, grid `repeat(auto-fit, minmax())`.
frontend/container-queries | Components: container queries; media queries: page frame only.
frontend/named-widths | A few named width tokens (narrow, wide, reader), no others; a script's copy is checked equal.
frontend/drawing-scrolls-in-box | A drawing shrinks until its smallest text hits the type floor, then scrolls in its own box — never the page.
frontend/component-levels | Levels: primitives (button, input, label, pill, icon), components (form row, card, table, accordion, dialog), views (template + data). Each piece on one level, using only lower ones.
frontend/same-behaviour-same-component | Same behaviour, same component — extend it, never a second implementation.
frontend/component-contract | Contract where the component lives: variants, sizes (control scale), states, slots, theme hooks. Slot over the tenth boolean prop.
frontend/variant-not-override | New look → new variant, never an instance override.
frontend/field-is-form-row | A field is always a form row: label, control, hint, error; wires `for`/`id`, `aria-describedby`, error state. No bare input in a view.
frontend/landmarks | Template: landmarks, skip link to `main`, one `h1`, `lang`; composes regions with layout primitives, no visual style.
frontend/view-composes | A view composes, never styles: no colour, type, border, component spacing, no `style` attribute (utility-first: layout utilities allowed).
frontend/heading-order | Headings in order, no skipped level; help and contact in the same place on every page.
frontend/wcag-aa | Text 4.5:1, control/state 3:1, both schemes; reflow at 320 px; targets 24×24 px.
frontend/native-first | Native first: `<details>`/`<summary>` or `button` + `aria-expanded`/`aria-controls`; `button` acts, `a` navigates; a clickable `div` is a bug.
frontend/motion-and-forced-colors | `prefers-reduced-motion` turns motion off; `forced-colors` keeps borders and focus; logical properties for RTL.
frontend/house-contrast | House rules: quiet text 7:1 on a dark bar; a light outlined control on off-white has a 3:1 edge against it; 2.4.13 focus appearance.
frontend/plain-words | Plain user words; one term per meaning; structure by layout, not numbering; a number says what it counts.
frontend/escaping-and-csp | Escaping never bypassed with data; strict CSP, data never in `style`; no run-time third party; progressive enhancement on server stacks; performance basics. Per-stack bypasses: `reference/robust.md`.
frontend/gallery-complete | Fixtures with every state and an empty set; a check fails when a component is missing.
frontend/fix-at-the-source | A pointed-at flaw ("this padding is off") is fixed in the component or token, then its twins found — never inside one view.
