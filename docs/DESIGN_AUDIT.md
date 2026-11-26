# Design audit and direction (unslop method)

Method credit: this pass follows the audit → direction → passes approach described by **unslop** by Damir Sokolovsky (<https://github.com/heydamir/unslop>, CC BY 4.0). No unslop code or assets were installed or copied into this project. Only the published method was applied by hand.

## 1. Audit: what looked AI-generated (before)

| # | Pattern | Where |
|---|---|---|
| 1 | Indigo → cyan gradients (the stock "AI purple") | logo mark, avatars (`styles.css`), hero background, headline text, CTA band, sign-in side panel, simulator progress bar (`site.css`) |
| 2 | Glow / bloom | radial purple glow behind the hero; `0 30px 80px` shadow on the preview card; 3–8 px coloured rings on active agents and flow nodes |
| 3 | Emoji and unicode glyphs used as icons | 11 sidebar icons (◧ ＋ ⇄ ✓ ≡ ◔ ⚙ ☎ ✉ 👥 ⓘ), topbar 🔍 🔔 ◐, service icons ⚙ ✓ ≡ ◔ ◎ ★, empty states 🛰 🗂 🔧, buttons and callouts ▶ ↻ ✎ ✕ ⏸ ⛔ ✓ |
| 4 | Shouty labels | all-caps, letter-spaced kickers above every website section; uppercase stat labels, table headers, nav groups |
| 5 | Pill-shaped everything | eyebrow pill, round status pills, round chips, 12–20 px radii on every surface |
| 6 | Template motion | every card lifts on hover; pulsing glows |
| 7 | Generic copy | "Ready to run agents safely?", "Create your free account", "→" after nearly every link |
| 8 | Uneven rhythm | identical 84 px sections, centred section heads everywhere, a floating stats card overlapping the hero |

## 2. Direction

* **Character:** a control room you can trust. Calm, exact, accountable. The product's job is to make a person feel in charge of machines, not to look like a machine.
* **World:** operations logbooks and audit ledgers. Hairline rules, sequence numbers, monospaced IDs, paper and ink.
* **Colour:** paper and ink neutrals. One colour moment, **signal orange**, is reserved for the moments when a person is needed or something was stopped: approvals waiting, termination, the "stop" in the headline, and the dot in the logo. Status colours are muted and used only in small tags.
* **Type:** Segoe UI Variable / Inter for text, with tighter headlines. Cascadia Mono / Consolas for numbers, IDs and labels.
* **Signature detail:** ledger numbering. Website sections are numbered `01 … 06`, echoing the event sequence numbers (`#24`) used throughout the product. The logo is an ink square with an "M" and a small signal dot.

## 3. Passes applied

1. **Spacing:** 4/8 px rhythm; consistent card padding; no overlapping stats card; tighter section rhythm.
2. **Colour:** new paper/ink token set (light and dark); every gradient and glow removed; signal orange only for human-needed and stopped states.
3. **Icons:** one hand-drawn 24 px stroke icon set (`frontend/icons.js`) replaces all emoji and glyph icons.
4. **Copy:** sentence case; arrows removed from links; plainer, more specific headlines and calls to action.
5. **Type:** font stack, heading tracking, mono for numbers and IDs, tabular figures.
6. **Layout:** left-aligned section heads with ledger numbers; services as a ruled list; stats as a ruled row.
7. **Details:** 6–8 px radii, square-ish tags, hairline borders instead of shadows, visible focus rings.
8. **Motion:** no hover lifts; one quiet pulse for "waiting for a person"; everything respects `prefers-reduced-motion`.

Functionality, element IDs and the API are unchanged; all automated tests still pass.
