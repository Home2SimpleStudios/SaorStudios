# Saor Studios design system

The reference for anyone writing Saor Studios UI: tokens, class vocabulary, the UI
kit and the rules that keep the editor consistent in both themes. Live
reference: run the server and open `/kit.html` (every kit component and state,
in the current theme); the editor itself is `/`.

Everything is plain CSS and plain JavaScript modules (Preact + htm, vendored).
There is no TypeScript, no preprocessor and no build step.

---

## 1. Principles

1. **The footage is the hero.** Chrome is quiet, cool-neutral and low-contrast so media, clips and
   the stage carry the colour. Colour in chrome means something (selection, state, clip type).
2. **One accent, used sparingly.** "Wright amber" marks the primary action, selection, focus and
   active state. Never decorate with it. The playhead has its own colour (`--playhead`).
3. **Dense but breathable.** 13px base, 28px minimum hit targets, 4px grid. A pro tool, not a form.
4. **The agent is visible.** Agent actions show up live: the top-bar pill pulses while it acts, the
   Activity feed lists every command, toasts of kind `agent` announce changes.
5. **Both themes are first-class.** Dark is the default; light is designed, not inverted. Only
   tokens — if you type a hex code outside `tokens.css`, you are probably wrong (exceptions: §9).
6. **Keyboard and screen-reader friendly.** Visible focus rings, `aria-label` on every icon-only
   control (IconButton requires `label`), AA text contrast, `prefers-reduced-motion` respected.

---

## 2. Files

```
saor/web/
  index.html            import map, theme bootstrap, stylesheet order, #app
  kit.html              UI-kit reference page (loads js/kit.js + css/kit.css)
  assets/               favicon.svg (the mark), logo.svg (mark + wordmark, for dark backgrounds)
  vendor/               pristine third-party files (see THIRD_PARTY_NOTICES.md) — never edit
  css/
    tokens.css          ALL design tokens (both themes)
    base.css            @font-face, reset, typography, focus, scrollbars, .icon
    layout.css          .app grid, .panel*, .splitter, panel error state, connection banner
    components.css      kit component styles
    topbar.css  library.css  preview.css  inspector.css  timeline.css  dialogs.css   one per feature
    kit.css             kit page only
  js/
    theme-boot.js       classic script: applies the saved theme before first paint (no flash)
    lib/html.js         the ONLY import point for Preact/htm (html, h, render, Fragment, createContext, createRef, all hooks)
    ui/                 the kit (one small component per file) + index.js barrel + icons.js + theme.js
    core/               store, clock, api, timing, edits… (docs/ARCHITECTURE.md §10) — the UI kit never imports it
    features/           topbar/ library/ preview/ inspector/ timeline/ dialogs/ recording/
    app.js              the editor shell; kit.js — the kit page
```

Import kit components from the barrel: `import { Button, NumberField, toast } from '../../ui/index.js';`
and Preact/htm from `../../lib/html.js`. Never import `preact` directly in components.

---

## 3. Tokens (`css/tokens.css`)

Theme-independent tokens live on `:root`; colour tokens are defined per theme under
`:root[data-theme="dark"]` and `:root[data-theme="light"]`. `theme-boot.js` sets `data-theme`
before first paint (default `dark`).

### 3.1 Surfaces and lines (elevation goes up = lighter in dark, whiter in light)

| Token | Use |
|---|---|
| `--surface-0` | Sunken: preview well, input wells inside cards, segmented-control track |
| `--bg` | App background behind panels; splitter gutters |
| `--surface-1` | Panels, dialogs, ruler, track headers |
| `--surface-2` | Raised: inputs, buttons (secondary), cards, agent card |
| `--surface-3` | Hover fill, menus, toasts (dark), tooltips' inverse |
| `--surface-4` | Pressed / selected-item fill, slider + progress tracks |
| `--overlay-backdrop` | Behind modal dialogs |
| `--border-subtle` / `--border` / `--border-strong` | Dividers inside panels / control outlines and panel edges / hover outlines |
| `--stage-backdrop` | Preview viewport behind the stage |
| `--stage-checker-a/-b` | Transparency checkerboard |
| `--lane-bg`, `--lane-gridline` | Timeline lanes and their 1-second grid |

### 3.2 Text

| Token | Use | Contrast on surface-1 (dark / light) |
|---|---|---|
| `--text` | Primary text | 15.2 / 16.7 |
| `--text-muted` | Secondary text, labels, inactive icons | 7.9 / 6.9 |
| `--text-subtle` | Captions, units, meta, placeholders | 5.4 / 5.0 |
| `--text-disabled` | Disabled only (not required to meet AA) | — |
| `--text-on-accent` / `--text-on-danger` | Text on accent / danger fills | 7.9 / 6.5 on accent |

### 3.3 Accent and state

| Token | Use |
|---|---|
| `--accent` (+`-hover`, `-active`) | Primary button fill, slider fill, checked switch/checkbox, active tab underline |
| `--accent-text` | Accent used as text/icon on surfaces (AA) |
| `--accent-soft` | Tinted fill: selected list row, active icon tab, focus halo, menu hover |
| `--accent-border` | Focused input border |
| `--focus-ring` | 2px keyboard focus outline (`:focus-visible`) |
| `--selection`, `--selection-fill` | Selected clip outline + trim handles, stage bounding box; marquee fill |
| `--playhead` | Playhead line/head, current-time readout in the timeline corner |
| `--marker` | Timeline markers |
| `--snap-guide`, `--drop-indicator` | Snapping line; insertion line while dragging |
| `--success`, `--warning`, `--danger`, `--info` (+`-soft`) | Status text/icons; `-soft` for tinted backgrounds |
| `--record` | Record dot, REC indicator |
| `--agent` | Agent presence (pill dot, activity avatar, `agent` toasts) |
| `--media-scrim`, `--media-scrim-soft`, `--media-scrim-text` | Chips/overlays drawn ON media (same in both themes) |
| `--knob` | Switch thumb (on), stage handles |
| `--clip-fade-shade`, `--clip-lock-hatch` | Fade triangles and locked-clip hatch on clips |

### 3.4 Clip-type colour map

Each type has five tokens: `--clip-{type}` (identity hue: swatches, track stripe, icons),
`-bg` (clip body), `-border`, `-fg` (label text), `-detail` (waveform, keyframes, type icon on the clip).

| Type | Hue (dark / light) | Meaning |
|---|---|---|
| `video` | blue `#5b85ff` / `#3b6ef5` | video files, screen + camera recordings |
| `audio` | green `#38c483` / `#1d9c62` | audio files, voice-over, music |
| `image` | cyan `#26bcd3` / `#0e97ad` | still images |
| `text`  | violet `#a184ff` / `#7457e8` | titles, captions, lower thirds |
| `shape` | pink `#ec6fae` / `#d64b92` | rect / ellipse / line / arrow annotations |

Dark-theme clips are deep-toned bodies with light labels; light-theme clips are pastel tints
with dark labels. Hues avoid the accent (amber ~25°) and the playhead (red ~355°), so a selected
clip's amber outline and the playhead always read against any clip.

### 3.5 Type, space, radius, size, motion, layers

- Fonts: `--font-sans` is `"Inter Variable"` (vendored variable Inter, UI only) with a system
  fallback; `--font-mono` is the system monospace stack (MCP URL, tool names).
  **Naming rule:** the UI font family is registered as `"Inter Variable"` so that the family name
  `"Inter"` always means the text-clip font files served by `/api/fonts` (`core/fonts.js`). That
  keeps preview text metrics identical to export. Never register a UI font as `"Inter"`.
- Sizes: `--font-size-2xs` 10 · `xs` 11 · `sm` 12 · `md` **13 (base)** · `lg` 14 · `xl` 16 · `2xl` 20.
  Weights: `--font-weight-regular` 420 · `medium` 520 · `semibold` 600 · `bold` 680.
- Numerals: add class `tnum` (or `timecode`) to anything numeric that updates; inputs are tabular already.
- Spacing: `--space-0-5` 2 · `1` 4 · `1-5` 6 · `2` 8 · `3` 12 · `4` 16 · `5` 20 · `6` 24 · `8` 32 · `10` 40.
- Radii: `--radius-xs` 3 (clips/chips) · `sm` 4 · `md` 6 (buttons, inputs) · `lg` 8 (panels, cards, menus) · `xl` 12 (dialogs) · `full`.
- Controls: `--control-h-sm` 28 · `md` 32 · `lg` 36. Icons: `--icon-size-sm/md/lg` 14/16/20, `--icon-stroke` 1.75.
- Shell: `--topbar-h` 48 · `--library-w` 300 · `--inspector-w` 300 · `--timeline-h` 332 · `--splitter-size` 6 · `--panel-header-h` 40 (narrower defaults ≤ 1280px).
- Timeline: `--track-header-w` 208 · `--ruler-h` 28 · `--track-h` 52 (video/image) · `--track-h-audio` 44 · `--track-h-compact` 36 (text/shape) · `--clip-radius` · `--clip-handle-w` 6 · `--playhead-w` 2.
- Motion: `--duration-fast` 120ms (hover/press) · `--duration` 160ms (state) · `--duration-slow` 240ms (enter), `--ease`, `--ease-out`. All zero under `prefers-reduced-motion`.
- Shadows: `--shadow-1` (raised controls) · `--shadow-2` (menus, toasts) · `--shadow-3` (dialogs); `--inset-highlight` top edge on secondary buttons.
- Layers: `--z-popover` 100 (reserved) · `--z-dialog` 200 · `--z-menu` 300 · `--z-toast` 400 · `--z-tooltip` 500.

---

## 4. Layout anatomy (class names)

```
.app  (CSS grid; areas: topbar / library split-l preview split-r inspector / split-b / timeline)
├─ header.topbar                         .topbar-start | .topbar-center | .topbar-end
│   .brand(.logo-mark .brand-wordmark(.brand-wordmark-rest)) .project-name(.project-name-input) .save-state(.is-saving|.is-error)
│   .agent-pill.agent-pill--{disconnected|connected|acting}  .record-btn(.record-dot)  .btn--primary Export
├─ aside.panel.library                   .panel-header.library-tabs (Tabs variant=icon) · .library-subheader
│   .panel-body.library-body → .media(.media-filters .media-grid .asset-card .asset-thumb .asset-type
│   .asset-duration .asset-used .asset-processing .asset-info .drop-zone[.is-drag-over]) | .preset-grid
│   .preset-card .preset-preview | .activity(.activity-list .activity-item--{agent|user}.is-{ok|error|running})
│   .agent-card(.is-connected .is-open) > button.agent-card-head(.agent-card-chevron) + .agent-card-body(.agent-card-url .agent-card-code)
├─ .splitter.splitter--library / --inspector / --timeline   (Splitter component)
├─ section.panel.preview                 .panel-header · .preview-viewport > .stage > .stage-canvas · .transport
│   overlay: .stage-selection > .stage-handle--{nw,n,ne,e,se,s,sw,w,rotate} .stage-rotate-stem .stage-selection-label
│   transport: .transport-side .transport-controls .transport-play .transport-timecode(.transport-current/-total)
├─ aside.panel.inspector                 .inspector-header(.clip-type-chip--{type} .inspector-heading)
│   .panel-body.inspector-body > .inspector-sections > Section* ; rows are Field; .prop-slider .prop-grid
│   .kf-toggle--{none|animated|on} .kf-nav ; nothing selected → project settings + .summary-list
└─ section.panel.timeline                .timeline-toolbar(.timeline-toolbar-end .timeline-zoom)
    .timeline-body[--pps,--content-w] > .timeline-grid
      .timeline-corner · .timeline-ruler(canvas.timeline-ruler-canvas .timeline-marker .playhead-head)
      per track: .track-header.track-header--{kind}[.is-locked .is-dimmed](.track-kind .track-name .track-toggles)
                 .track-lane.track-lane--{kind}[.is-locked .is-drop-target] > .clip* .clip-transition
      .timeline-overlay > .marker-line .playhead-line .timeline-marquee .drop-indicator .snap-guide
```

Panels: `.panel` › `.panel-header` (`.panel-title`, `.panel-subtitle`, `.panel-header-actions`) ›
`.panel-body`. Panels are separated by the splitters (6px gutters showing `--bg`). A panel that
crashed renders as `.panel.panel--failed` with an EmptyState and a Reload button; `.connection-banner`
shows while the WebSocket is connecting or reconnecting.

### Timeline clip markup

```html
<div class="clip clip--video is-selected" style="left:…px;width:…px" role="button" tabindex="0" aria-pressed="true">
  <div class="clip-thumbs" style="background-image:url(…)"></div>      <!-- video/image filmstrip -->
  <svg class="clip-wave">…</svg>                                        <!-- audio: fill = --clip-detail -->
  <div class="clip-label"><svg class="icon"/><span class="clip-name">…</span><span class="clip-badge">1.25×</span></div>
  <div class="clip-fade clip-fade--in" style="width:…"></div>
  <span class="clip-keyframe [is-selected]" style="left:…"></span>
  <span class="clip-handle clip-handle--start"></span><span class="clip-handle clip-handle--end"></span>
</div>
```

States: hover (CSS), `.is-selected`, `.is-locked` (no handles, hatch), `.is-dragging`, `.is-ghost`
(original position while dragging). Lane geometry: `left = start * pps`, `width = duration * pps`;
`--pps` on `.timeline-body` (lanes draw a 1 s grid from it). Filmstrip tiles keep the source aspect
ratio at every zoom; clip labels stay visible (sticky) while a long clip scrolls.

---

## 5. Kit components (`js/ui/`)

All components are controlled (value in, callback out), accept `class` and pass extra props
(`aria-*`, `id`, `title`, handlers) to the main element. Import from `js/ui/index.js`.

**Mount `<KitHosts/>` once** at the app root — it renders the menu, tooltip and toast hosts.

| Component | Props (defaults) | Notes |
|---|---|---|
| `Icon` | `name`, `size='md'` (sm 14/md 16/lg 20), `label?` | decorative unless `label`. Names: `ICON_NAMES` / kit page |
| `Button` | `variant='secondary'` (primary/secondary/ghost/danger), `size='md'` (sm/md/lg), `icon?`, `iconRight?`, `loading`, `block`, `disabled` | one `primary` per view |
| `IconButton` | `icon`, **`label`** (aria + tooltip), `shortcut?`, `variant='ghost'`, `size='sm'`, `active`, `tooltipSide` | `active` = persistent on (current tool) |
| `ToggleButton` | `pressed`, `onChange(next)`, `icon`, `iconPressed?`, `label`, `shortcut?`, `tone='accent'` (accent/danger/warning/neutral), `size='sm'` | `aria-pressed`; mute/hide/lock/snap/keyframe |
| `Switch` | `checked`, `onChange(next)`, `label?` (else `aria-label`), `disabled` | `role="switch"` |
| `Checkbox` | `checked`, `onChange(next)`, `label?`, `indeterminate`, `disabled` | |
| `SegmentedControl` | `options[{value,label?,icon?,ariaLabel?}]`, `value`, `onChange(value)`, `size='sm'`, `block` | radiogroup with arrow keys; icon-only options need `ariaLabel` |
| `Tabs` | `items[{id,label,icon?,badge?,dot?}]`, `value`, `onChange(id)`, `variant='line'` (line/icon/pill), `idPrefix='tabs'` | render your panel with `role="tabpanel" id="{idPrefix}-panel-{id}"` |
| `Slider` | `value`, `onInput(v)` (drag), `onCommit(v)` (release), `min=0`, `max=100`, `step=1`, `disabled`, `aria-label` | |
| `NumberField` | `value`, `onInput(v)`, `onCommit(v, {via})`, `label?` (text or `<Icon>`; drag to scrub), `unit?`, `min`, `max`, `step=1`, `scrubStep?`, `precision?`, `disabled` | see below |
| `TextField` | `value`, `onInput(v)`, `onCommit(v)` (Enter/blur, once), `icon?`, `suffix?`, `size='sm'`, `invalid`, `type='text'` | |
| `TextArea` | `value`, `onInput`, `onCommit` (blur / Ctrl+Enter), `rows=3` | |
| `Field` | `label`, `htmlFor?`, `hint?`, `layout='inline'` (inline/stacked), `trailing?` | inspector row; label column = `--field-label-w` |
| `Select` | `value`, `onChange(v)`, `options[{value,label,disabled?}|{group,options}]`, `size='sm'`, `variant='default'` (or ghost) | native `<select>` |
| `ColorField` | `value '#rrggbb'`, `onInput`, `onCommit`, `aria-label`, `disabled` | swatch opens the native picker + hex input |
| `Section` | `title`, `icon?`, `defaultOpen=true` or controlled `open`+`onToggle`, `actions?`, `summary?` | `summary` shows when collapsed |
| `Dialog` | `open`, `onClose`, `title`, `description?`, `icon?`, `size='md'` (sm 400/md 520/lg 720), `footer?`, `dismissible=true` | focus trap, Escape, backdrop click, focus restore |
| `MenuList` | `items`, `onClose?` | presentational; used by the host |
| `openMenu({anchor|x,y, items, align='start'})`, `openContextMenu(event, items)`, `closeMenu()` | | items: `{label, icon?, shortcut?, onSelect, danger?, disabled?, checked?}` · `{separator:true}` · `{heading}` |
| `MenuButton` | `items`, `label`, `icon='more'`, `align='end'` | IconButton that opens a dropdown |
| `Tooltip` | `label`, `shortcut?`, `side?` | or put `data-tooltip`, `data-tooltip-kbd`, `data-tooltip-side` on any element |
| `toast(message, {kind='info', title, action:{label,onClick}, duration=4000})` → id; `dismissToast(id)` | | kinds: info/success/warning/error/agent; `duration:0` = sticky; max 4 visible |
| `ProgressBar` | `value` (0..1 or `null` = indeterminate), `label`, `showValue=false`, `tone='accent'` (accent/success/danger), `size='md'` | |
| `Splitter` | `orientation` (vertical = resizes a width), `value`, `onChange(px)`, `min=120`, `max=800`, `reverse`, `onReset?`, `label` | drag, arrows (Shift = big step), Home/End, dbl-click/Enter reset |
| `EmptyState` | `icon?`, `title`, `description?`, `action?`, `compact` | |
| `Kbd` | `keys=['Ctrl','Z']` or children | |
| `Badge` | `tone='neutral'` (accent/success/warning/danger/info), `icon?` | |
| CSS-only | `.status-dot(--agent|--record)(.is-live)`, `.divider(--vertical)`, `.eyebrow`, `.tnum`, `.timecode`, `.spin` | |

### NumberField event contract (the inspector depends on it)

- `onInput(v)` — fires continuously while the user **scrubs** the label (and on each committed edit).
  Use it for live preview only (drafts). No undo entry, no command.
- `onCommit(v, { via })` — fires **once** when an edit ends. Send the command here.
  `via` says how: `'scrub'` (label drag released), `'type'` (Enter or blur after typing),
  `'step'` (each arrow-key step). The inspector coalesces undo only for `via === 'step'`, so holding
  an arrow key is one undo step while each scrub or typed value is its own.
- Scrub: drag the label horizontally, `scrubStep` (default `step`) per pixel; Shift ×10, Alt ×0.1.
  Click without dragging focuses the input. Escape reverts typing. Values are clamped and rounded to `precision`.

```js
<${NumberField} label="X" value=${x} unit="px"
  onInput=${(v) => draftClipProps(clip, { x: v })}
  onCommit=${(v, { via }) => commitClipProps(clip, { x: v },
    via === 'step' ? { coalesce: `x:${clip.id}` } : {})} />
```

### Theme API (`js/ui/theme.js`, re-exported from the barrel)

`getTheme()` → `'dark'|'light'` · `setTheme(t)` (persists to `localStorage["saor.theme"]`) ·
`toggleTheme()` · `onThemeChange(cb)` → unsubscribe · `useTheme()` hook (re-renders on change) ·
`token('--name')` → resolved string · `tokenPx('--track-h')` → number.

### Icons (`js/ui/icons.js`)

98 Lucide icons (renamed to editor vocabulary) plus a few of our own at the end of the
file, all on a 24px grid. To add one, copy its node array from Lucide's `icon-nodes.json` or draw
it on the same grid; check it on the kit page.

### Logo (`assets/`, `LogoMark` in `js/features/topbar/TopBar.js`)

The mark is an "S" drawn as one ribbon running through three timeline rows, on an accent tile. The
same shape lives in three places that change together: `assets/favicon.svg`, `LogoMark` (theme-aware:
`--accent` tile, `--text-on-accent` ribbon) and the `logo` line icon. The wordmark sets "Saor" in
bold and "Studios" in regular weight, muted. `assets/logo.svg` is the full lockup for dark
backgrounds; the strokes under "Saor" spell the name in Ogham, the oldest Irish script (S four
strokes below the line, A one and O two across it, R five slanted across it). Leave them out
below about 40px of height, where they turn to noise.

---

## 6. Canvas theming (timeline ruler, waveforms, preview overlays)

Anything drawn on `<canvas>` must read colours from tokens at draw time and redraw on theme change:

```js
import { token, useTheme } from '../../ui/index.js';
const theme = useTheme();                 // or onThemeChange(redraw) outside components
useEffect(() => {
  ctx.fillStyle = token('--ruler-tick');  // never hard-code; never cache across themes
  ...
}, [width, pps, theme]);
```

- Ruler: `--ruler-tick`, `--ruler-tick-major`, `--ruler-text`, background `--surface-1` (reference: `features/timeline/Ruler.js`).
- Waveforms: `--clip-{type}-detail` (or SVG with `fill: currentColor` and the colour set in CSS).
- Stage overlays: `--selection`, `--knob`, `--snap-guide`; safe areas/grid use white at low alpha on the frame.
- Scale canvases by `devicePixelRatio`. Use `--font-sans` for UI text drawn on canvas (`token('--font-sans')`).
  Text **clips** on the stage use the text-clip fonts from `/api/fonts`, never the UI font.

---

## 7. Interaction and state conventions

- Hover: one step up in surface (`--surface-3`) or `--border-strong`; never change layout.
- Pressed/on: `--surface-4` (neutral) or `--accent-soft` + `--accent-text` (accent).
- Selection: `--selection` outline (clips: 1px border + 1px ring; stage: 1.5px box + white handles).
- Focus: `:focus-visible` gets a 2px `--focus-ring` outline; inputs show it on the wrapper (`:focus-within`).
- Disabled: `opacity: .45–.5`, no hover.
- Agent presence (top-bar pill, from `core/activity.js`): `agent-pill--acting` "Agent is editing"
  (an MCP command in the last 2.5 s, live pulse), `--connected` "Agent active" (in the last 5 minutes),
  `--disconnected` "No agent active". The Activity tab shows a `dot` and the running row is
  `.activity-item.is-running`. Notable agent edits may announce themselves with
  `toast(msg, { kind: 'agent', title: 'Agent is editing', action: { … } })`. Say "Agent", never a product name.
- Save state: "Saving…" shows only while a mutating command from this GUI is in flight.
- Timecodes: `HH:MM:SS:FF` with class `timecode`; durations in lists `m:ss`.
- Floating layers: menus/tooltips/toasts are page-level hosts above dialogs via z-index. Do not use
  `<dialog>.showModal()` or the Popover API for app UI — a native modal makes those hosts inert.

---

## 8. Do / Don't

| Do | Don't |
|---|---|
| Use tokens for every colour, size, radius, duration | Hard-code hex / px values in feature CSS |
| One `btn--primary` per view (Export, dialog confirm) | Use the accent for decoration or large fills |
| `IconButton` with a real `label` (+ `shortcut`) | Icon-only `<button>` without `aria-label` |
| Clip-type colours only for clip-type meaning | Reuse `--clip-*` hues for unrelated UI |
| Gradients only when they encode something (time grid, slider fill, fades) | Gradient/glass/glow chrome |
| `tnum` on changing numbers | Proportional digits in timecodes (jitter) |
| Put feature styles in the feature's own stylesheet | Edit `components.css` for a one-off — add a kit variant instead |
| Read canvas colours via `token()` on every draw | Cache colours at module load |
| Keep 28px minimum hit targets | Shrink controls below `--control-h-sm` (exception: 24px icon actions inside a 40px section header / keyframe toggles in a 28px row) |
| Register UI fonts under their own family name | Register anything as `"Inter"` in the UI (it means the text-clip font) |

---

## 9. Restyling and adding a theme

- **Restyle:** edit values in `tokens.css` only. Changing `--accent` (+ hover/active/text/soft/border,
  `--focus-ring`, `--selection`) re-skins every accent use; `--font-sans` swaps the UI typeface;
  `--radius-*` and `--control-h-*` change the feel. Check `kit.html` and the editor in both themes afterwards.
- **Add a theme:** copy the `:root[data-theme="light"]` block to `:root[data-theme="yourname"]`, adjust
  every colour token (keep the names), set `color-scheme`, then add the name to `THEMES` in
  `js/ui/theme.js` and to `js/theme-boot.js`. Re-check contrast (text tokens ≥ 4.5:1 on
  `--surface-1/2`, `--clip-*-fg` on `--clip-*-bg` ≥ 4.5:1, focus ring ≥ 3:1).
- **Literal colours that are allowed:** content illustrations (preset previews), the SVG
  favicon/logo files, and `#000`/`#fff` inside CSS masks.

---

## 10. The kit page

`kit.html` shows the kit components only (every component, variant and state, plus the icon set),
in the current theme with a theme toggle. It does not import any feature code. When you add or
change a kit component, add it to `js/kit.js`.
