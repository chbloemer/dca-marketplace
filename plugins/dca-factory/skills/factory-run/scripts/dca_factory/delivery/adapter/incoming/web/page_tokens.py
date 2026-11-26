"""The page's tokens (WP-180): the one place a colour, a face or a measure is written as a value.

The public tokens are the contract a project's theme overrides (`.dca-factory/theme/theme.css`, the plugin's
`theme.example.css` lists them): a few, each light/dark pair one declaration with `light-dark()`. Everything else is
derived from them — `oklch(from …)` for the brand's tones, `color-mix()` for every tint, halo and dimmed text — so a
theme that sets `--brand` alone recolours the page coherently, and one that sets `--bar` / `--bar-ink` turns the bar
light without touching anything else. A token not in the public list is internal and may change without notice.
"""

#: The public tokens, in the order `theme.example.css` lists them: name → the role a theme gives it.
PUBLIC = {
    "--brand": "the accent: the mark's core, focus rings, done bars, the wordmark's dot",
    "--brand-text": "the accent as text and links (derived from --brand)",
    "--brand-fill": "the ground of the one primary button (derived from --brand)",
    "--brand-ink": "text on --brand-fill",
    "--ink": "text",
    "--paper": "the page's ground",
    "--panel": "cards and panels",
    "--line": "rules and borders",
    "--muted": "secondary text",
    "--bar": "the top bar's ground — light or dark per scheme, the theme decides",
    "--bar-ink": "the top bar's text",
    "--success": "the palette of meanings: what went well — every use below defaults to one of these four",
    "--warning": "the palette: what waits or needs a look",
    "--danger": "the palette: what was refused or stopped",
    "--info": "the palette: what is under way, a neutral notice",
    "--ok": "a story done or delivered (--success)",
    "--pass": "a gate that passed — its dot in the flow, a rule that passed (--success)",
    "--wait": "a story that waits for a person, or runs (--warning)",
    "--stop": "a story refused or stopped (--danger)",
    "--fail": "a gate that refused — its mark in the flow, a rule that failed (--danger)",
    "--run": "a stage that runs (--info)",
    "--shared": "the shared kernel's terms",
    "--display": "the face of headings and controls",
    "--body": "the face of running text",
    "--mono": "the face of displays: states, ids, figures",
    "--density": "how dense the page sits: every space is a step of the scale times this — .85 compact, 1.15 airy",
    **{f"--space-{n}": f"the space scale, a 4 px rhythm: step {n}, {px} px times --density"
       for n, px in enumerate((4, 8, 12, 16, 24, 32, 48, 72), 1)},
    **{f"--text-{step}": f"the type scale: {px} px"
       for step, px in (("xs", 11), ("sm", 12.5), ("md", 14), ("base", 16), ("lg", 18), ("xl", 20), ("2xl", 24), ("3xl", 38))},
    "--text-read": "the reading size of running text — the body face's, apart from the scale",
    **{f"--control-{size}": f"a control's height, size {size}: a button, a field, a select — {px} px times --density"
       for size, px in (("s", 28), ("m", 36), ("l", 44))},
    "--radius-label": "a label's corner: a term, a flag (3 px)",
    "--radius-control": "a control's corner: a button, a field (7 px)",
    "--radius-card": "a card's corner (12 px)",
    "--radius-round": "a state, an event, a dot: round",
    "--measure": "the page's widest width; 1100px keeps it one column on a wide window",
    "--logo": "the logo in the bar, an url(); none keeps the mark — per scheme under :root[data-scheme=\"dark\"]",
    "--logo-width": "the logo's width in the bar",
}

#: The default light values the tab's icon is drawn with — the same as the tokens below.
ICON_INK, ICON_BRAND = "#1c2433", "#148f96"

TOKENS = """
:root {
  color-scheme: light dark;
  /* public — a theme overrides these */
  --brand: #148f96;
  --brand-text: light-dark(oklch(from var(--brand) calc(l - .112) calc(c * .81) h), oklch(from var(--brand) calc(l + .137) calc(c * 1.12) h));
  --brand-fill: oklch(from var(--brand) calc(l - .112) calc(c * .81) h);
  --brand-ink: #ffffff;
  --ink: light-dark(#1c2433, #e8eaf0);
  --paper: light-dark(#f7f6f3, #12171f);
  --panel: light-dark(#ffffff, #1a2130);
  --line: light-dark(#dedbd3, #2b3445);
  --muted: light-dark(#5b6472, #9aa3b2);
  --bar: #171d29;
  --bar-ink: #e8eaf0;
  /* the palette of meanings — a state, not the brand; every use below defaults to one of them */
  --success: light-dark(#0d6b70, #3cbcc3);
  --warning: light-dark(#93600f, #e2ab55);
  --danger: light-dark(#c96a5a, #d9826f);
  --info: light-dark(#148f96, #3cbcc3);
  /* the uses — one overridden alone where it should differ */
  --ok: var(--success);
  --pass: var(--success);
  --wait: var(--warning);
  --stop: var(--danger);
  --fail: var(--danger);
  --run: var(--info);
  --shared: light-dark(#4b47b8, #b3b0f2);
  --display: "Space Grotesk", "Avenir Next", "Trebuchet MS", sans-serif;
  --body: "Newsreader", Georgia, "Times New Roman", serif;
  --mono: "JetBrains Mono", "SF Mono", Menlo, Consolas, monospace;
  --logo: none;
  --logo-width: 2.13ex;
  /* the rhythm — space a 4 px scale times the density, type eight steps, a corner by what it rounds (WP-181) */
  --density: 1;
  --space-1: calc(4px * var(--density));
  --space-2: calc(8px * var(--density));
  --space-3: calc(12px * var(--density));
  --space-4: calc(16px * var(--density));
  --space-5: calc(24px * var(--density));
  --space-6: calc(32px * var(--density));
  --space-7: calc(48px * var(--density));
  --space-8: calc(72px * var(--density));
  --text-xs: 12px;                    /* fine print alone: a column's head, a label in capitals, a count (WP-183) */
  --text-sm: 14px;                    /* the small words one reads: a hint, a card's line, an id, a figure */
  --text-md: 15px;
  --text-base: 16px;
  --text-lg: 18px;
  --text-xl: 20px;
  --text-2xl: 24px;
  --text-3xl: 38px;
  --text-read: 17px;
  --control-s: calc(28px * var(--density));   /* a control's height: s beside a row and in the bar, m by default, */
  --control-m: calc(36px * var(--density));   /* l for the one call a page leads with (WP-183) */
  --control-l: calc(44px * var(--density));
  --radius-label: 3px;
  --radius-control: 7px;
  --radius-card: 12px;
  --radius-round: 999px;
  --measure: min(100%, 1840px);
  --read-measure: 70ch;
  --flow-measure: 1100px;
  --grid-columns: 12;
  --fold-title: calc(var(--space-3) + 14px + var(--space-3));  /* where a fold's title starts, after its caret's column */
  --caret: max(11px, .75em);
  --mark-large: 18px;                           /* an outcome's mark, and how far what follows it stands in */                    /* a fold's chevron: as large as its row's text, never below 11 px */
  /* internal — derived from the public ones */
  --brand-fill-hover: color-mix(in srgb, var(--brand-fill), black 15%);
  --tint: color-mix(in srgb, var(--brand) 14%, transparent);
  --soft: color-mix(in srgb, var(--brand) 8%, var(--panel));
  --group: color-mix(in srgb, var(--brand) 13%, var(--panel));
  --group-line: color-mix(in srgb, var(--brand) 24%, var(--panel));
  --code: color-mix(in srgb, var(--ink) 5%, var(--paper));
  --bar-rule: color-mix(in srgb, var(--bar-ink) 8%, var(--bar));
  --bar-faint: color-mix(in srgb, var(--bar-ink) 48%, var(--bar));   /* a mark, a rule, an edge in the bar: 3:1 and more */
  --bar-dim: color-mix(in srgb, var(--bar-ink) 75%, var(--bar));     /* the bar's quiet words: 7:1 and more, light bar or dark */
  --bar-text: color-mix(in srgb, var(--bar-ink) 80%, var(--bar));
  --bar-off: color-mix(in srgb, var(--bar-ink) 55%, var(--bar));
  --terminal: color-mix(in srgb, var(--bar), black 35%);
  --terminal-ink: color-mix(in srgb, var(--bar-ink) 85%, var(--bar));
  --shadow: 0 6px 24px light-dark(color-mix(in srgb, var(--ink) 10%, transparent), rgb(0 0 0 / .35));
  --control-edge: color-mix(in srgb, var(--ink) 20%, var(--line));   /* an outlined press's edge: clear of the paper */
  --lift: 0 1px 0 var(--control-edge), 0 1px 3px rgb(0 0 0 / .06);
  /* a question's head: the panel a step lighter, its amber bar beside it — orange mixed into a blue panel reads grey */
  --ask-head: light-dark(color-mix(in srgb, var(--ink) 3%, var(--panel)), color-mix(in srgb, var(--ink) 5%, var(--panel)));
  /* a card that stands on a card of the same ground: lifted half a step, its edge clear, a soft shadow (WP-234) */
  --lifted: light-dark(color-mix(in srgb, var(--paper) 55%, var(--panel)), color-mix(in srgb, var(--ink) 3.5%, var(--panel)));
  --lifted-head: light-dark(color-mix(in srgb, var(--ink) 3%, var(--panel)), color-mix(in srgb, var(--ink) 8%, var(--panel)));
  --lifted-shadow: 0 1px 2px light-dark(rgb(0 0 0 / .05), rgb(0 0 0 / .25)), 0 5px 16px light-dark(rgb(0 0 0 / .05), rgb(0 0 0 / .22));
  --advised: light-dark(var(--soft), color-mix(in srgb, var(--brand) 12%, var(--panel)));   /* the option to take */
  --lift-brand: 0 1px 0 var(--brand-fill-hover), 0 1px 3px rgb(0 0 0 / .06);    /* the same lift under a filled press */
}
:root[data-scheme="light"] { color-scheme: light; }
:root[data-scheme="dark"] { color-scheme: dark; }
"""
