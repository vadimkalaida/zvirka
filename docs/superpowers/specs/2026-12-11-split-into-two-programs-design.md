# Split Звірка into two programs (one repository, three packages)

Date: 2026-12-11 · Status: awaiting owner approval

## Intent

Today one program, «Звірка», holds two unrelated tools behind a start screen: the passport ↔
DS-160 checker and handwriting → text (with an optional ~2.7 GB local AI model). They are
released together, so every passport fix waits for — and ships inside — a ~3 GB installer whose
build fetches and packs the AI model.

The owner wants:

1. **To release the passport checker much faster** than the handwriting/AI part, independently.
2. **To work on each part in a different Claude session** without the sessions interfering.

The owner's father (the end user) gets **two separate programs**, each with its own icon and
its own installer (owner's decision).

## Goals

- Two independently built, versioned and released Windows programs:
  - **«Звірка»** — passport ↔ DS-160 checker. Installer without the AI model (expected a few
    hundred MB; today's is ~3 GB).
  - **«Рукопис»** — handwriting → text, ordinary and AI
    modes, with the bundled model, as today.
- Shared code lives once, in a third package both programs depend on.
- A build of one program never builds, downloads or packs anything only the other one needs.
- Two Claude sessions can work at the same time, one per program, each in its own folder.
- The father can install the new «Звірка» over the one he has (0.3.x) and it just works.

## Non-goals

- No change to what either tool recognizes or how: this is a move, not a rewrite. Behaviour of
  OCR, the passport/DS-160 comparison and handwriting recognition stays identical.
- No separate GitHub repositories (option B, rejected below).
- No common launcher / start screen across the two programs.
- No new features, UI redesign, or auto-update.

## Anti-goals (a failure even if it technically works)

- The passport check breaks or behaves differently on the father's PC after the upgrade.
- The new «Звірка» install leaves the old 2.7 GB AI model behind on disk, or leaves stale files
  from the hub build that get loaded.
- Two copies of «Звірка» installed side by side (old hub + new checker).
- A passport release still needs the AI model fetched or a ~3 GB artifact.
- Any real client data entering code, tests, docs or commit messages (standing project rule).
- Weakening the offline/privacy guarantees (no network, no files written, no client data in
  logs) of either program.

## Constraints

- Python 3.12, uv, PySide6, PyInstaller, Inno Setup 6.5.2+, GitHub Actions `windows-latest`
  (unchanged toolchain).
- Free private repo: Actions artifact storage is exhausted by a 3 GB file; installers are
  published as GitHub **pre-releases** split into < 2 GiB parts plus a `.sha256`
  (see `.github/workflows/build-windows.yml`). Keep that mechanism.
- Builds are started by the owner (`gh workflow run …`); no cron.
- Release tags must not match the workflow's own tag trigger (today: trigger `v*`, release tag
  `installer-<ver>`).
- Only `main` or a version tag may replace a release (existing guard).
- Tests run offline; real client photos never enter the repo.

## Approaches considered

**A. One repository, uv workspace with three packages — chosen by the owner.**
`packages/core`, `packages/passport`, `packages/handwriting`, one `uv.lock`. Separate build
workflows, tags and releases per program. Parallel sessions use separate git worktrees (two
folders, two branches) of the same repo. A change to shared code is one commit, checked by both
programs' tests. Trade-off: one shared history; a core change can break the other program (its
tests catch it).

**B. Three separate repositories, core consumed as a pinned git dependency.** Fullest isolation,
but every shared-code fix (frequent: `normalize.py`, `places.py` during passport work) becomes
release core → bump pin in each app; CI would also need a token to fetch a private repo.
Rejected: friction outweighs isolation for a one-person project.

**C. Two repositories, shared code copied into each.** Rejected: OCR/normalization fixes would
have to be made twice and the copies would drift.

## Design

### Repository layout

```
pyproject.toml            # uv workspace root (virtual: no package), dev tools, ruff, pytest
uv.lock                   # one lock for all three
conftest.py               # shared pytest fixtures (engine, fixture_image, no_network)
README.md                 # overview, developer setup, how parallel work is done
packages/
  core/                   # dist "zvirka-core", import "zvirka_core"
    pyproject.toml
    src/zvirka_core/
      ocr/                # engine.py + models/ (det, rec_en, rec_eslav)
      imaging.py normalize.py countries.py places.py
      data/places_ua.tsv.gz
      resources.py        # one helper for "file bundled in package X" (dev and PyInstaller)
      console.py          # setup_console() from cli.py
      strings_uk.py       # strings used by both programs (see below)
      ui/                 # input_zone.py, EngineLoader, base style + light palette, app bootstrap
    tests/
  passport/               # dist "zvirka-passport", import "passcheck" (kept: least churn)
    pyproject.toml
    src/passcheck/        # mrz, passport, passport_ua, ds160, compare, deep_scan, pipeline,
                          # models, cli, strings_uk, selftest/, ui/ (window, passport page,
                          # results view, CheckWorker)
    packaging/            # passcheck.spec, installer.iss, launch.py, zvirka.ico/.icns
    tests/  (+ tests/fixtures used only here)
    README.md             # father's usage + install + download for this program
  handwriting/            # dist "zvirka-handwriting", import "rukopys"
    pyproject.toml
    src/rukopys/          # handwriting, vlm, uk_spell, export, cli, strings_uk,
                          # data/uk_words.tsv.gz, ui/ (window, handwriting page, HandwritingWorker)
    packaging/            # spec, installer.iss, launch.py, icon, vlm_assets.json
    scripts/              # fetch_vlm_assets.py, build_uk_words.py, vlm_eval.py
    tests/  (+ tests/fixtures/handwriting_sample.png)
    README.md
.github/workflows/build-passport.yml
.github/workflows/build-handwriting.yml
scripts/publish_release.sh  # shared "split + sha256 + replace pre-release" step
```

Module placement follows today's import graph, which already separates cleanly: the passport
modules and the handwriting modules never import each other; both use the OCR engine,
`imaging`, `normalize`, `countries`, `places`, `ui/input_zone` and the engine loader. Moves are
done with `git mv` so history follows the files.

Dependencies: core — numpy, onnxruntime, opencv-python-headless, pyclipper, pillow, pycountry,
rapidfuzz, PySide6. Passport — core. Handwriting — core, python-docx. Dev group (pytest,
pytest-qt, ruff, pyinstaller) at the workspace root.

### Bundled-file paths

Today five modules each compute `sys._MEIPASS / "passcheck" / …`. They move to one helper in
`zvirka_core.resources` keyed by package name, and each program's `.spec` bundles data under
that package's name (`zvirka_core/ocr/models`, `zvirka_core/data`, `passcheck/selftest`,
`rukopys/data`, `rukopys/vlm/…`). Getting one of these wrong only shows in the built app, so
both workflows keep the built-app self-test.

### UI strings

`strings_uk.py` splits three ways: shared (offline note, image-load error, browse/remove,
paste hint, file dialog, unexpected error, app-wide labels) in core; passport strings in
`passcheck`; `HW_*` strings in `rukopys`. The hub strings (`HUB_*`) and `BACK_TO_MENU` are
deleted. The "all visible strings are Ukrainian" test runs per program.

### The two programs

Each opens **directly on its tool** — no start screen, no «← Меню» button. Window title, icon,
paste shortcut, light palette and engine warm-up come from the shared core UI bootstrap.

| | «Звірка» (passport) | «Рукопис» (handwriting) |
|---|---|---|
| GUI exe / CLI exe | `Zvirka.exe` / `zvirka-cli.exe` (unchanged) | `Rukopys.exe` / `rukopys-cli.exe` |
| CLI | `check …`, `--self-test` (`handwriting` subcommand removed) | `handwriting …` options as today, `--self-test` |
| Inno AppId | **same as today** → installs over the existing «Звірка» | new AppId, `AppName` «Рукопис», folder `{localappdata}\Programs\Rukopys`, installer `rukopys-setup-<ver>.exe` |
| Self-test (`--self-test`, Start-menu «самоперевірка» shortcut) | as today | **new** (design call): ordinary OCR on a bundled sample page (`rukopys/selftest/`, a copy of `handwriting_sample.png`) must contain an expected phrase, **and** the AI model + llama.cpp runtime must be found (`vlm.locate()`); seconds, not minutes — it does not run the AI model. CI keeps the separate AI smoke test («Шевченка») |
| AI model | none | bundled as today |
| Icon | today's icon | a variant of it (builder's call) |

**Upgrade on the father's PC.** The passport installer keeps today's AppId and install folder,
so it replaces the hub program in place (no second «Звірка»). It must delete
`{app}\_internal` before copying (Inno `[InstallDelete]`), which removes the old bundled AI
model (~2.7 GB) and any stale hub-build files. After this upgrade the father has no handwriting
tool until he installs the handwriting program — the two installers are handed over together
for the first release.

**Versions.** Independent from here on. Both start at **0.4.0** (passport continues past 0.3.3
so the in-place upgrade reads naturally; the handwriting program starts at the same number for
simplicity). Each program's version lives in its own `pyproject.toml`, `__init__.py` and
`installer.iss`.

### Builds and releases

- `build-passport.yml`: triggers `workflow_dispatch` and tag `passport-v*`. Steps: sync, run core
  + passport tests, PyInstaller (passport spec), built-app `--self-test`, Inno Setup, publish
  pre-release **`passport-installer-<ver>`**. No model fetch, no model cache.
- `build-handwriting.yml`: triggers `workflow_dispatch` and tag `handwriting-v*`. Same as today's
  workflow (model cache + checksum-verified fetch, AI smoke test on
  `handwriting_sample.png`), publishing **`handwriting-installer-<ver>`**.
- Both use `scripts/publish_release.sh` (today's split + sha256 + delete-and-recreate logic),
  keep the `main`-or-tag guard, and `permissions: contents: write`.
- `build-windows.yml` is deleted. Existing `installer-0.3.x` releases stay untouched.
- Release tag names do not match either trigger glob.

### Working in two sessions

After the split lands on `main`:

- A second git worktree, e.g. `../application-handwriting`, on its own branch, for the
  handwriting session; the passport session keeps using this folder. Each session commits on its
  own branch and merges to `main`.
- Rule written into the root README: a change under `packages/core/` runs **all** tests before
  commit; otherwise a session runs core + its own package's tests.
- `.claude/worktrees/` is already git-ignored; the sibling folder is outside the repo.

### Tests

- Each package has its own `tests/`; root `pytest` runs all three (`testpaths`).
- Shared fixtures (`engine`, `fixture_image`, `no_network`) live in the root `conftest.py`.
- `test_ui.py` splits: passport window tests → passport; handwriting page tests → handwriting;
  hub navigation tests (`test_app_opens_on_start_screen_and_navigates`,
  `test_paste_goes_to_current_tool`) are replaced by "window opens on the tool" + "paste goes to
  the tool" per program.
- Privacy tests (`test_privacy.py`) stay with passport; handwriting's offline tests stay with
  handwriting.
- The whole existing suite must pass after the move with no change to assertions other than
  imports, paths, and the hub tests above.

### Done when

1. `uv run pytest` at the root is green; `ruff check` and `ruff format --check` clean.
2. Both workflows succeed on `main`; the passport release has no AI model, and its installer
   size and build time are recorded in the README.
3. Built-app self-test passes for both; the handwriting AI smoke test passes.
4. Installing the new «Звірка» over a 0.3.x install yields one «Звірка», no `vlm` folder in its
   install directory, and a passing self-test (checked on Windows by the owner).
5. The second worktree exists and both READMEs describe build, download and install for their
   program.

## Left to the builder

- Exact split of `ui/` between core and the apps (e.g. whether `results_view` or the page
  header helper belongs to core), as long as nothing passport-only lands in core.
- Where `scripts/make_fixtures.py`, `spike_ocr.py`, `synth_eval.py`, `make_icon.py`,
  `build_places.py` go (with the package they serve).
- Which `tests/fixtures` files each package needs; a file used by two packages' tests may live
  with core's tests.
- Order of commits (recommended: move into the layout with no behaviour change first, then the
  two windows, then packaging/CI), done on a branch and merged once green.
- The «Рукопис» icon (a variant of today's, distinct at a glance on the desktop).

## Decided by the owner

- Two separate programs, each with its own icon and installer.
- Approach A (one repository, three packages).
- The handwriting program is called **«Рукопис»** (desktop icon, Start menu, window title).
