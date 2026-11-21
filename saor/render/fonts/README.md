# Bundled fonts

Static font files used by both the export renderer (Pillow) and the browser preview
(served at `/fonts/<file>`, loaded with `FontFace`). Using the same files on both sides
is what makes text metrics match (ARCHITECTURE 5.9). Every file in this folder with a
`.ttf`/`.otf`/`.woff2` extension is picked up automatically; family and style come from
the font's name table.

All fonts are licensed under the SIL Open Font License 1.1. Each family's licence text
is in this folder next to its files.

| Family | Files | Version | Source | Licence |
|---|---|---|---|---|
| Inter | Inter-Regular.ttf, Inter-Italic.ttf, Inter-SemiBold.ttf, Inter-Bold.ttf, Inter-BoldItalic.ttf, Inter-Black.ttf | 4.1 | https://github.com/rsms/inter/releases/download/v4.1/Inter-4.1.zip (`extras/ttf/`) | OFL 1.1, `Inter-LICENSE.txt` |
| Crimson Text (serif) | CrimsonText-Regular.ttf, CrimsonText-Italic.ttf, CrimsonText-Bold.ttf, CrimsonText-BoldItalic.ttf | as published in google/fonts `ofl/crimsontext` (upstream https://github.com/googlefonts/Crimson) | https://github.com/google/fonts/tree/main/ofl/crimsontext | OFL 1.1, `CrimsonText-OFL.txt` |
| IBM Plex Mono (monospace) | IBMPlexMono-Regular.ttf, IBMPlexMono-Italic.ttf, IBMPlexMono-Bold.ttf, IBMPlexMono-BoldItalic.ttf | as published in google/fonts `ofl/ibmplexmono` (upstream https://github.com/IBM/plex) | https://github.com/google/fonts/tree/main/ofl/ibmplexmono | OFL 1.1, `IBMPlexMono-OFL.txt` |
| Bebas Neue (condensed display) | BebasNeue-Regular.ttf | as published in google/fonts `ofl/bebasneue` (upstream https://github.com/dharmatype/Bebas-Neue) | https://github.com/google/fonts/tree/main/ofl/bebasneue | OFL 1.1, `BebasNeue-OFL.txt` |

Files were downloaded on 2026-11-18 and are unmodified. Total size is about 3.5 MB.

Copyright notices (from the licence files):

- Inter: Copyright (c) 2016 The Inter Project Authors (https://github.com/rsms/inter)
- Crimson Text: Copyright 2010 The Crimson Text Project Authors (https://github.com/googlefonts/Crimson)
- IBM Plex Mono: Copyright © 2017 IBM Corp. with Reserved Font Name "Plex"
- Bebas Neue: Copyright © 2010 by Dharma Type
