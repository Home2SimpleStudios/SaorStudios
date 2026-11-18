# Contributing to Clipwright

Thanks for helping. Clipwright aims to stay small, readable and easy to change. This page covers
setup, tests, the ground rules and what a good pull request looks like.

## Setup

You need Python 3.10+, FFmpeg + ffprobe on `PATH` (tested with 7.1), a Chromium-based browser, and
Node.js 22+ for the front-end tests.

```
git clone <repository-url> clipwright
cd clipwright
python -m venv .venv
.venv\Scripts\activate          # Windows
# source .venv/bin/activate     # macOS / Linux
pip install -e ".[dev]"
clipwright serve --workspace .clipwright --no-open    # a throwaway workspace; .clipwright/ is git-ignored
```

Open http://127.0.0.1:8760. There is no build step: edit files under `clipwright/web/` and reload
the page; restart `clipwright serve` after Python changes.

## Tests

```
python -m pytest -q                   # Python; FFmpeg-dependent tests are skipped without FFmpeg
node --test "tests/js/*.test.js"      # front-end logic; no npm install needed
```

Both suites must pass before a pull request is merged. CI (`.github/workflows/ci.yml`) runs them
on Linux, Windows and macOS.

## Ground rules

1. **No TypeScript, no build step.** Python on the server; plain JavaScript ES modules in the
   browser, served as written. No bundler, transpiler, CSS preprocessor or `package.json`.
2. **No new runtime dependencies without discussion.** Open an issue first. Front-end libraries
   are vendored, unmodified, with their licence (see `THIRD_PARTY_NOTICES.md`).
3. **Every edit is a registered command.** The GUI never changes the project locally; it calls
   `api.command(...)`. Anything the GUI can do must be possible through a command, which makes it
   an MCP tool automatically.
4. **Preview and export follow the rendering spec.** Section 5 of
   [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) is normative. `clipwright/core/timing.py`,
   `clipwright/web/js/core/timing.js` and `tests/fixtures/timing_cases.json` change together, in
   the same pull request, and a rendering change comes with a test that measures the exported output.
5. **Tokens-only styling.** Colours, sizes, radii and durations come from `css/tokens.css`; use
   the UI kit in `js/ui/`. Both themes must work. See [docs/DESIGN.md](docs/DESIGN.md).
6. **Keep modules small and pure where possible.** Put logic that does not need the DOM in its own
   module and unit-test it; keep components and event wiring thin. No feature imports another
   feature.
7. **Errors are for the reader.** A `CommandError` message says what was wrong, the valid range or
   ids, and which command fixes it — an agent should be able to correct itself from it.

## Adding a command or feature

Follow "Where things live and how to extend" in
[docs/ARCHITECTURE.md §11](docs/ARCHITECTURE.md#11-where-things-live-and-how-to-extend). In short,
a command is one `@command(...)` function with a JSON Schema and an agent-readable description,
plus tests for its happy path, each documented error and undo. Update the command catalogue in
ARCHITECTURE.md and the tool table in [docs/MCP.md](docs/MCP.md).

## Commits and pull requests

- One logical change per pull request; keep it reviewable.
- Write commit messages in the imperative ("Add detach_audio command"), with a body explaining why
  when it is not obvious.
- Include tests, and update the docs your change makes untrue.
- Describe what you tested by hand (browser, OS, FFmpeg version) in the pull request.
- Do not commit workspaces, exports, media files or caches.

## Licence

Clipwright is MIT-licensed. By contributing you agree that your contributions are licensed under
the [MIT License](LICENSE). Only add third-party code, fonts or media whose licence allows
redistribution, and record them in `THIRD_PARTY_NOTICES.md`.
