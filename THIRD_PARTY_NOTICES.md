# Third-party notices

Clipwright is MIT-licensed (see `LICENSE`). It redistributes the third-party files listed below,
unmodified. Each item's licence text ships next to its files, and the wheel also carries copies in
its `.dist-info/licenses/` folder.

## Front-end libraries and UI font (`clipwright/web/vendor/`)

Loaded by the browser through an import map (no build step).

| Item | Version | Files | Source | Licence |
|---|---|---|---|---|
| Preact | 10.29.8 | `vendor/preact-10.29.8/preact.module.js`, `hooks.module.js` (from `preact/dist/` and `preact/hooks/dist/`) | https://github.com/preactjs/preact (npm `preact`) | MIT — `vendor/preact-10.29.8/LICENSE` |
| htm | 3.1.1 | `vendor/htm-3.1.1/htm.module.js` (from `htm/dist/`) | https://github.com/developit/htm (npm `htm`) | Apache-2.0 — `vendor/htm-3.1.1/LICENSE` |
| Inter (variable font, weight axis, Latin + Latin Extended subsets), UI font | 4.x via @fontsource-variable/inter 5.3.0 | `vendor/inter-5.3.0/inter-latin-wght-normal.woff2`, `inter-latin-ext-wght-normal.woff2` | https://github.com/rsms/inter (packaged by https://fontsource.org, npm `@fontsource-variable/inter`) | SIL Open Font License 1.1 — `vendor/inter-5.3.0/LICENSE` |
| Lucide icons (subset, path data) | lucide-static 1.74.0 | Inlined as path data in `js/ui/icons.js` (98 icons, renamed to editor vocabulary) | https://lucide.dev (npm `lucide-static`) | ISC (parts MIT, from Feather) — `vendor/lucide-1.74.0/LICENSE` |

The Clipwright-specific icons at the end of `js/ui/icons.js`, the logo mark and the favicon
(`clipwright/web/assets/`) are original work under the project's MIT licence.

## Text-clip fonts (`clipwright/render/fonts/`)

Used by the exporter (Pillow) and served to the browser preview at `/fonts/<file>`, so preview and
export use identical font files. All are licensed under the SIL Open Font License 1.1; each
family's licence text is in the same folder. Files are unmodified. Details:
`clipwright/render/fonts/README.md`.

| Family | Files | Version | Source | Copyright | Licence file |
|---|---|---|---|---|---|
| Inter | `Inter-Regular.ttf`, `Inter-Italic.ttf`, `Inter-SemiBold.ttf`, `Inter-Bold.ttf`, `Inter-BoldItalic.ttf`, `Inter-Black.ttf` | 4.1 | https://github.com/rsms/inter (release `Inter-4.1.zip`, `extras/ttf/`) | Copyright (c) 2016 The Inter Project Authors | `Inter-LICENSE.txt` |
| Crimson Text | `CrimsonText-Regular.ttf`, `-Italic`, `-Bold`, `-BoldItalic` | as published in google/fonts `ofl/crimsontext` | https://github.com/google/fonts/tree/main/ofl/crimsontext (upstream https://github.com/googlefonts/Crimson) | Copyright 2010 The Crimson Text Project Authors | `CrimsonText-OFL.txt` |
| IBM Plex Mono | `IBMPlexMono-Regular.ttf`, `-Italic`, `-Bold`, `-BoldItalic` | as published in google/fonts `ofl/ibmplexmono` | https://github.com/google/fonts/tree/main/ofl/ibmplexmono (upstream https://github.com/IBM/plex) | Copyright © 2017 IBM Corp. with Reserved Font Name "Plex" | `IBMPlexMono-OFL.txt` |
| Bebas Neue | `BebasNeue-Regular.ttf` | as published in google/fonts `ofl/bebasneue` | https://github.com/google/fonts/tree/main/ofl/bebasneue (upstream https://github.com/dharmatype/Bebas-Neue) | Copyright © 2010 by Dharma Type | `BebasNeue-OFL.txt` |

## Python dependencies (not redistributed)

Installed from PyPI by `pip` under their own licences; they are not included in this repository or
in the Clipwright wheel. Licences below are as declared in the package metadata of the versions
installed in the development environment (shown in brackets).

| Package | Requirement | Licence |
|---|---|---|
| FastAPI | `fastapi>=0.115` (0.163.2) | MIT |
| Uvicorn | `uvicorn[standard]>=0.30` (0.54.0) | BSD-3-Clause |
| python-multipart | `python-multipart>=0.0.9` (0.0.34) | Apache-2.0 |
| Pillow | `pillow>=10.4` (13.0.0) | MIT-CMU |
| MCP Python SDK | `mcp>=2.3` (2.3.0; with `mcp-types` 2.3.0) | MIT |
| HTTPX | `httpx>=0.27` (0.28.1) | BSD-3-Clause |
| websockets | `websockets>=13` (17.4) | BSD-3-Clause |

Their own transitive dependencies (for example Starlette, Pydantic, AnyIO and the `uvicorn[standard]`
extras) are likewise installed from PyPI under their own licences.

## FFmpeg (not redistributed)

Clipwright runs the `ffmpeg` and `ffprobe` programs found on `PATH`; it does not include or link
FFmpeg. FFmpeg is licensed under the LGPL or GPL depending on how your build was configured.

## Web browser (not redistributed)

`import_html` runs the Chrome, Edge, Chromium or Brave already installed on the machine, headless,
to draw HTML. Clipwright does not include or download a browser.

## Updating a vendored item

Fetch the package in a scratch directory outside the repo (`npm pack <name>@<version>` or
`npm install`), copy only the files listed above into a new versioned folder under
`clipwright/web/vendor/`, copy its licence file, update the import map in `index.html`
and `kit.html`, and update this file. Never edit vendored files.
