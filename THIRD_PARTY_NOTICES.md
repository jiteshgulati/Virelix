# Third-party notices

Virelix redistributes the following third-party files. Each remains under its own licence; the full
licence texts are included alongside the files.

| Component | Version | Files | Licence | Licence text |
|---|---|---|---|---|
| Bootstrap | 5.3.9 | `frontend/assets/vendor/bootstrap/bootstrap.min.css`, `bootstrap.bundle.min.js` (includes Popper) | MIT, © 2011–2026 The Bootstrap Authors | `frontend/assets/vendor/bootstrap/LICENSE` |
| Inter (variable, Latin subset) | Google Fonts v20 | `frontend/assets/fonts/inter.woff2`, outlined wordmarks and favicon | SIL Open Font License 1.1 | `frontend/assets/fonts/LICENSE-Inter.txt` |
| JetBrains Mono (variable, Latin subset) | Google Fonts v24 | `frontend/assets/fonts/jetbrains-mono.woff2` | SIL Open Font License 1.1 | `frontend/assets/fonts/LICENSE-JetBrains-Mono.txt` |

The minified Bootstrap files keep their original copyright headers; only the trailing source-map
comments were removed.

## Python packages installed with `requirements.txt` (not redistributed)

Search Analytics and Search Quality use these packages. Install them with `pip`.

| Package | Licence |
|---|---|
| pandas (and its dependencies numpy, python-dateutil, tzdata) | BSD-3-Clause (numpy: BSD-3-Clause; python-dateutil: Apache-2.0/BSD; tzdata: Apache-2.0) |
| matplotlib (and its dependencies, including Pillow, contourpy, kiwisolver, fonttools, cycler, pyparsing, packaging) | Matplotlib licence (PSF-based); dependencies under their own permissive licences |

The optional Google verifier is installed from `requirements-auth.txt`. The Google Auth Python Library uses the Apache 2.0 license. Google Identity Services is served directly by Google and the front end uses its official button.

## Development-only tools (not redistributed)

Declared in `tests/e2e/package.json` and `package-lock.json`, installed with `npm ci`, and never
committed:

| Tool | Licence |
|---|---|
| Playwright (`@playwright/test`) | Apache-2.0 |
| axe-core and `@axe-core/playwright` | MPL-2.0 |

## Project licence

The repository owner hasn't yet chosen a licence for Virelix itself, so no project licence is
granted. The notices above cover only the third-party components.
