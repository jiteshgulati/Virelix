# Virelix design system

The Claude Design handoff and its Living Silk refinement define the interface. The application uses its existing Bootstrap 5 overlays and vanilla JavaScript views. Local CSS and brand assets live under `frontend/assets`.

## Foundations

| Role | Treatment |
|---|---|
| Display, navigation and reading | Inter, locally hosted. Workspace headings use 600 weight and tight tracking. The signed-in Home headline uses 700 weight. |
| Scores, counts, identifiers and measurements | JetBrains Mono with tabular numerals. Document text uses a 66ch measure and 1.75 line height. |
| Brand | Outlined Inter Bold vectors follow the supplied wordmark geometry and use a monochromatic palette. The compact V serves the collapsed sidebar and favicon. |
| Surfaces | Warm neutral page and sidebar, hairline borders, 12px cards, high-emphasis inverted surfaces and shadows on floating controls. |
| Layout | 220px expanded sidebar, 76px collapsed sidebar, 67px topbar, and fluid 16–36px gutters. The sidebar becomes an off-canvas drawer below 820px. |
| Preferences | Light, dark, OLED and system themes share the same semantic tokens. Existing accent choices apply to unread indicators and the highlighted search activity series. Text size, density, sidebar and motion use the existing persisted values. |

## Components and interaction

The shared `vx-btn`, `vx-input`, `vx-segment`, `vx-switch`, `vx-panel`, `vx-list`, `vx-table`, and state components supply the common layout. Bootstrap supplies menus, toasts, modal dialogs, off-canvas navigation, tooltips and popovers. Tables scroll inside their containers and result tabs scroll horizontally on narrow screens.

Home and the authentication panel share the `mountSilk` artwork. The authentication panel uses its own content mask and inverted theme colours. Their lifecycle follows the current route, viewport visibility, colour scheme and motion preferences. Both canvases are decorative and they use a static frame for touch and reduced motion. Search uses one clear button and a paperclip with a keyboard-accessible tooltip.

## Ranked results

Results show their position, source, matched snippet and raw term-frequency score. Server-provided highlight offsets are escaped and rendered using `mark`. The retrieval panel displays the server's `response_time_ms` and derives individual contributions by dividing the first visible result's `term_frequencies` by its raw score. The panel identifies that document and uses an empty state when evidence is unavailable. The reading view can look up the linked search for the selected document's evidence without creating a search event or history entry.

Analytics reads the existing report and export contracts, including the PNG charts rendered by matplotlib. Its terminology distinguishes controlled benchmark runs, opted-in usage telemetry, search success and formal relevance.

## Differences from the design handoff

The handoff prototype is a local design reference and is not part of this repository. The application
follows its layout, typography and artwork, with these deliberate differences:

- Inter and JetBrains Mono are served as local Latin subsets. Other scripts use the platform's fallback fonts.
- Accent choices are limited to the stored preference values (Viridian, Lapis, Oxblood, Ochre, Plum and Graphite). The prototype's other accent names have no server value.
- Private files are included in search through the existing source preference. There is no per-file inclusion switch, and no ranked search limited to one attachment.
- The reader shows scores only when the linked search returns evidence for that document. Direct document links still show details, and highlighting when terms are present.
- Operational screens reuse the layout language with real data, exports and permission states, so figures and chart shapes differ from the prototype's samples.

Verification of the interface uses headless Chromium, Firefox and installed Chrome with automated axe
checks (see [test-results.md](test-results.md)). Physical devices and manual screen-reader testing are
not part of the recorded coverage.
