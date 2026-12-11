# Split Звірка into two programs — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Turn the single hub program into a uv workspace of three packages — `zvirka_core`
(shared), `passcheck` («Звірка», passport ↔ DS-160) and `rukopys` («Рукопис», handwriting) — each
program with its own window, CLI, PyInstaller spec, Inno installer and GitHub workflow.

**Architecture:** Mechanical moves first (`git mv`, imports rewritten, behaviour unchanged, suite
green after every task), then the two single-tool windows replace the hub, then packaging and CI.
Shared code is consumed as a workspace dependency; bundled files are found through one helper.

**Tech Stack:** Python 3.12, uv workspace, PySide6, PyInstaller, Inno Setup 6.5.2+, GitHub Actions
(`windows-latest`), pytest + pytest-qt, ruff.

**Spec:** `docs/superpowers/specs/2026-12-11-split-into-two-programs-design.md`

## Global Constraints

- No behaviour change in OCR, passport/DS-160 comparison or handwriting recognition: existing test
  assertions change only in imports, paths, and the hub tests named in Task 3.
- Never copy real client data into code, tests, docs or commit messages; fictional data only
  (IVANENKO OLENA, TKACHENKO MARIANA, DOROSHENKO). Grep the staged diff before every commit.
- Never open or add anything under `samples/private/`.
- Python `>=3.12,<3.13`; ruff line-length 100, rules `E,F,I,B,UP`; `ruff check` and
  `ruff format --check` clean after every task.
- Offline guarantees stay: no network, no files written during a check, no client data in logs.
- «Звірка» keeps Inno `AppId={{6B0E3B8C-5D2F-4E7A-9C51-2F8A7D3E4B10}`, folder
  `{localappdata}\Programs\Zvirka`, exes `Zvirka.exe` / `zvirka-cli.exe`.
- «Рукопис»: new AppId, `AppName` «Рукопис», folder `{localappdata}\Programs\Rukopys`, exes
  `Rukopys.exe` / `rukopys-cli.exe`, installer `rukopys-setup-<ver>.exe`.
- Both programs version **0.4.0**, each in its own `pyproject.toml`, `__init__.py`, `installer.iss`.
- Workflows: triggers `workflow_dispatch` + tags `passport-v*` / `handwriting-v*`; release tags
  `passport-installer-<ver>` / `handwriting-installer-<ver>` (must not match either trigger);
  release only from `main` or a version tag; `permissions: contents: write`; parts < 2 GiB
  (`split -b 1900M`) + `.sha256`; pre-release.
- Work on branch `split-two-programs`; commit after each task; do not push or merge without the
  owner's OK. Builds are dispatched by the owner only.

## Review Focus

1. **Built app can't find a bundled file** (OCR models, places gazetteer, `uk_words`, self-test
   images, icon, AI model) because a `_MEIPASS` sub-path still says `passcheck` or a spec bundles
   under the wrong package name → expected: both built apps' `--self-test` pass. Pinned by
   `test_bundled_resolves_frozen_layout` (Task 1) and the self-test steps in Task 5.
2. **Upgrade over 0.3.x leaves the old 2.7 GB model or stale hub files**, or installs a second
   «Звірка» → expected: one «Звірка», `_internal` replaced. Pinned by
   `test_passport_installer_upgrades_in_place` (Task 4).
3. **A release tag matches a workflow trigger** and starts a build loop, or the two programs'
   tags collide → pinned by `test_release_tags_do_not_trigger_builds` (Task 5).
4. **The two installers share an AppId or folder** (installing «Рукопис» would uninstall
   «Звірка») → pinned by `test_installers_are_distinct_programs` (Task 4).
5. **«Рукопис» makes a network call or pulls an HTTP library** now that it runs without the
   passport privacy tests next to it → pinned by `test_rukopys_cli_runs_offline` (Task 3).

---

### Task 1: Workspace + `zvirka_core` package

**Files:**
- Create: `pyproject.toml` (replace: workspace root, virtual), `packages/core/pyproject.toml`,
  `packages/passport/pyproject.toml`, `conftest.py` (root, from `tests/conftest.py`),
  `packages/core/src/zvirka_core/{__init__.py,resources.py,console.py}`
- Move (`git mv`) to `packages/core/src/zvirka_core/`: `ocr/` (with `models/`), `imaging.py`,
  `normalize.py`, `countries.py`, `places.py`, `data/places_ua.tsv.gz`
- Move the rest of `src/passcheck/` to `packages/passport/src/passcheck/` (handwriting files
  included for now — Task 2 moves them out)
- Move tests: `test_normalize.py`, `test_countries.py`, `test_places.py` and `test_ocr_engine.py`
  → `packages/core/tests/`; every other `tests/test_*.py` → `packages/passport/tests/`;
  `tests/fixtures/` → `packages/passport/tests/fixtures/` except `ua_passport_specimen.jpg`
  → `packages/core/tests/fixtures/`
- Move `scripts/build_places.py` → `packages/core/scripts/`; `spike_ocr.py`, `make_fixtures.py`,
  `synth_eval.py` → `packages/passport/scripts/`
- Modify: `.gitignore` (unchanged entries still valid), every moved module's imports
- Test: `packages/core/tests/test_resources.py`

**Interfaces:**
- Produces: `zvirka_core.resources.bundled(package: str, *parts: str) -> Path` — frozen:
  `Path(sys._MEIPASS) / package / *parts`; dev: the installed package's directory (via
  `importlib.util.find_spec(package).submodule_search_locations[0]`) / `*parts`.
- Produces: `zvirka_core.console.setup_console() -> None` (moved verbatim from `cli.py`).
- Produces: module paths `zvirka_core.ocr.engine` (`OcrEngine`, `OcrLine`, `sort_lines`,
  `ModelMissingError`), `zvirka_core.imaging`, `zvirka_core.normalize`, `zvirka_core.countries`,
  `zvirka_core.places` — names inside unchanged.
- Produces: root `conftest.py` fixtures `engine`, `fixture_image(name)`, `no_network`;
  `fixture_image` looks up `name` in `packages/core/tests/fixtures`, then
  `packages/passport/tests/fixtures`, then `packages/handwriting/tests/fixtures`.

- [ ] **Step 1: Create branch** — `git checkout -b split-two-programs`.
- [ ] **Step 2: Write the failing test** `packages/core/tests/test_resources.py`:

```python
def test_bundled_resolves_dev_layout():
    from zvirka_core.resources import bundled
    assert bundled("zvirka_core", "ocr", "models", "det", "inference.onnx").is_file()
    assert bundled("zvirka_core", "data", "places_ua.tsv.gz").is_file()

def test_bundled_resolves_frozen_layout(monkeypatch, tmp_path):
    import sys
    from zvirka_core.resources import bundled
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    assert bundled("rukopys", "data", "uk_words.tsv.gz") == tmp_path / "rukopys" / "data" / "uk_words.tsv.gz"
```

- [ ] **Step 3: Do the moves, write the three `pyproject.toml`s, rewrite imports.**
  Root: `[tool.uv.workspace] members = ["packages/*"]`, `[tool.uv.sources]` entries
  `zvirka-core = { workspace = true }` (and later the two apps), dev group as today, ruff and
  pytest config (`testpaths = ["packages/core/tests", "packages/passport/tests",
  "packages/handwriting/tests"]`), the `places.py` E501 per-file ignore at its new path.
  Core deps: numpy, onnxruntime, opencv-python-headless, pyclipper, pillow, pycountry, rapidfuzz,
  PySide6. Passport deps for now: `zvirka-core`, python-docx (removed in Task 2). Hatch wheel
  `packages = ["src/<pkg>"]` per package. Replace the `_MEIPASS` blocks in `ocr/engine.py`,
  `places.py` with `bundled("zvirka_core", …)`; in `cli.py`, `uk_spell.py`, `vlm.py`,
  `ui/main_window.py` with `bundled("passcheck", …)` (Task 2 changes the handwriting ones).
  Fix `ROOT`-relative paths in moved scripts. `uv lock && uv sync --all-packages`.
- [ ] **Step 4: Run** `uv run pytest` — Expected: all pass (same count as before + 2), 1 skip.
  The `find_anchor` test in `test_ocr_engine.py` imports `passcheck`: move that one test to
  `packages/passport/tests/test_passport_ua.py`.
- [ ] **Step 5: Run** `uv run ruff check . && uv run ruff format --check .` — clean.
- [ ] **Step 6: Commit** — `refactor: move shared OCR/text code into a zvirka_core workspace package`.

### Task 2: `rukopys` package (handwriting moved out of `passcheck`)

**Files:**
- Create: `packages/handwriting/pyproject.toml` (dist `zvirka-handwriting`, deps `zvirka-core`,
  python-docx), `packages/handwriting/src/rukopys/__init__.py` (`__version__ = "0.3.3"` until
  Task 5), `rukopys/strings_uk.py`
- Move from `passcheck` to `rukopys`: `handwriting.py`, `vlm.py`, `uk_spell.py`, `export.py`,
  `data/uk_words.tsv.gz`, `ui/handwriting_page.py`, `HandwritingWorker` (from `ui/worker.py`
  into `rukopys/ui/worker.py`)
- Move: `tests/test_handwriting.py`, `tests/test_vlm.py` and the handwriting tests of
  `test_ui.py` (into `packages/handwriting/tests/test_ui.py`), `fixtures/handwriting_sample.png`
  → `packages/handwriting/tests/fixtures/`; `packaging/vlm_assets.json`, `scripts/fetch_vlm_assets.py`,
  `scripts/build_uk_words.py`, `scripts/vlm_eval.py` → `packages/handwriting/…`
- Modify: `passcheck/strings_uk.py` (drop `HW_*` into `rukopys/strings_uk.py`),
  `passcheck/ui/main_window.py` (imports `rukopys.ui.handwriting_page.HandwritingPage` —
  temporary, removed in Task 3), `passcheck/cli.py` (`handwriting` subcommand imports from
  `rukopys` — temporary), `.gitignore` (`packaging/vlm/` → `packages/handwriting/packaging/vlm/`;
  keep `.models/`), passport `pyproject.toml` (drop python-docx; add `zvirka-handwriting` as a
  temporary dependency, removed in Task 3)

**Interfaces:**
- Consumes: `zvirka_core.resources.bundled`, `zvirka_core.ocr.engine`, `zvirka_core.normalize`,
  `zvirka_core.places`.
- Produces: `rukopys.handwriting.recognize`, `recognize_ai`, `rukopys.vlm.locate() -> Runtime |
  None`, `rukopys.export.save_docx/save_txt`, `rukopys.ui.handwriting_page.HandwritingPage`,
  `rukopys.ui.worker.HandwritingWorker`, `rukopys.strings_uk` (`HW_*` names unchanged).
- `vlm._candidate_dirs()`: frozen `bundled("rukopys", "vlm")`; `ZVIRKA_VLM_DIR`; dev
  `packages/handwriting/packaging/vlm` and repo-root `.models`.

- [ ] **Step 1: Do the moves and rewrite imports**; `uk_words` via `bundled("rukopys", "data",
  "uk_words.tsv.gz")`; `fetch_vlm_assets.py` writes into `packages/handwriting/packaging/vlm`.
- [ ] **Step 2: Run** `uv lock && uv sync --all-packages && uv run pytest` — all pass.
- [ ] **Step 3: Run** `grep -rn "passcheck" packages/handwriting packages/core` — Expected: no
  hits except test-file fixture names (core and handwriting must not import passcheck).
- [ ] **Step 4: Ruff clean, commit** — `refactor: move handwriting into a rukopys workspace package`.

### Task 3: Two single-tool windows and CLIs (hub removed)

**Files:**
- Create: `packages/core/src/zvirka_core/ui/{__init__.py,app.py,tool_window.py}`; move
  `input_zone.py` and `EngineLoader` (→ `zvirka_core/ui/engine_loader.py`) into core UI; split
  `passcheck/strings_uk.py` shared strings into `zvirka_core/strings_uk.py`
- Create: `packages/handwriting/src/rukopys/{__main__.py,cli.py,selftest/handwriting_sample.png}`,
  `rukopys/ui/main_window.py`, `rukopys/ui/assets/icon.png` (copy of today's for now; Task 4
  makes the variant)
- Modify: `passcheck/ui/main_window.py` (single tool), `passcheck/ui/passport_page.py` and
  `rukopys/ui/handwriting_page.py` (drop `back_requested` and the «← Меню» header),
  `passcheck/cli.py` (drop `handwriting`, use `zvirka_core.console`), `passcheck/strings_uk.py`
  (drop `HUB_*`, `BACK_TO_MENU`)
- Delete: `passcheck/ui/home_page.py`, `passcheck/ui/common.py`; temporary
  `zvirka-handwriting` dependency of passport
- Test: `packages/passport/tests/test_ui.py`, `packages/handwriting/tests/test_ui.py`,
  `packages/handwriting/tests/test_cli.py`

**Interfaces:**
- Produces: `zvirka_core.ui.app.BASE_STYLE: str` (today's `STYLE` minus `Hub*`/`BackButton`
  rules), `apply_light_style(app: QApplication, extra_style: str = "") -> None`,
  `run_app(app_name: str, icon: Path, make_window: Callable[[], QMainWindow]) -> int`.
- Produces: `zvirka_core.ui.tool_window.ToolWindow(QMainWindow)`:
  `__init__(self, page: QWidget, title: str, engine=None)`, attribute `page`; starts
  `EngineLoader` when `engine is None` and calls `page.set_engine`; Ctrl+V →
  `page.paste_from_clipboard()`; `closeEvent` → `page.wait_for_worker()`. Pages must provide
  those three methods (both already do).
- Produces: `passcheck.ui.main_window.MainWindow(engine=None)` = `ToolWindow(PassportPage(engine),
  S.APP_TITLE, engine)`; `run_gui() -> int`. Same shape for `rukopys.ui.main_window` with
  `HandwritingPage`, title `"Рукопис — рукописний текст → .docx / .txt"`.
- Produces: `rukopys.cli.main(argv: list[str] | None = None) -> int` —
  `rukopys-cli IMAGES… [--out F] [--no-spellfix] [--ai]` (today's `handwriting` options, no
  subcommand) and `rukopys-cli --self-test`; `rukopys.cli.run_selftest() -> int`;
  `rukopys.__main__.main()` (GUI without args, CLI with).
- `zvirka_core.strings_uk.APP_*` stays per program: `passcheck.strings_uk.APP_NAME = "Звірка"`,
  `rukopys.strings_uk.APP_NAME = "Рукопис"`.

- [ ] **Step 1: Write the failing tests.** Passport `test_ui.py`: fixture `window` becomes
  `MainWindow(engine=engine).page`; replace the two hub tests with:

```python
def test_app_opens_on_passport_tool(qtbot, engine):
    win = MainWindow(engine=engine); qtbot.addWidget(win)
    assert isinstance(win.page, PassportPage) and win.windowTitle() == S.APP_TITLE

def test_paste_goes_to_the_tool(qtbot, engine, fixture_image):  # Ctrl+V path via the window
    ...  # set clipboard image (pol_id_card_synthetic.png), call win._paste(); one image lands in the active zone
```

  Handwriting `test_ui.py`: same two tests for `rukopys.ui.main_window.MainWindow` /
  `HandwritingPage`, title starts with `"Рукопис"`; existing handwriting UI tests use
  `MainWindow(engine=engine).page`. Handwriting `test_cli.py`:

```python
def test_rukopys_selftest_passes(engine, monkeypatch, capsys):
    from rukopys import cli, vlm
    monkeypatch.setattr(vlm, "locate", lambda: object())  # model presence is checked, not run
    assert cli.main(["--self-test"]) == 0 and "OK" in capsys.readouterr().out

def test_rukopys_selftest_fails_without_ai_model(monkeypatch, capsys):
    from rukopys import cli, vlm
    monkeypatch.setattr(vlm, "locate", lambda: None)
    assert cli.main(["--self-test"]) == 1

def test_rukopys_cli_prints_text(fixture_image_path, capsys):
    from rukopys import cli
    assert cli.main([str(fixture_image_path("handwriting_sample.png"))]) == 0
    assert "Шевченка" in capsys.readouterr().out

def test_rukopys_cli_runs_offline(no_network, capsys):  # Review Focus 5
    ...  # same run as above with network blocked; then assert none of requests/httpx/urllib3/aiohttp in sys.modules
```

  Add `fixture_image_path(name) -> Path` to the root `conftest.py` (same lookup as
  `fixture_image`). Also keep `test_all_visible_strings_are_ukrainian` in each package, over
  `zvirka_core.strings_uk` + that package's `strings_uk`.
- [ ] **Step 2: Run** `uv run pytest packages/*/tests/test_ui.py packages/handwriting/tests/test_cli.py`
  — Expected: FAIL (`MainWindow` has no `page`, `rukopys.cli` missing).
- [ ] **Step 3: Implement** the interfaces above. Self-test: `recognize(OcrEngine(), [image])`
  on `bundled("rukopys", "selftest", "handwriting_sample.png")` with spellfix on; pass iff text
  contains `"Шевченка"` and `vlm.locate()` is not `None`; print `self-test: OK|FAILED (…s)` and,
  on a missing model, `S.HW_AI_NOT_INSTALLED`. `passcheck.cli` keeps `check` and `--self-test`
  exactly as today.
- [ ] **Step 4: Run** `uv run pytest` — all pass; `uv run python -m passcheck` and
  `uv run python -m rukopys` open their window (manual look, then close).
- [ ] **Step 5: Run** `grep -rn "rukopys" packages/passport packages/core; grep -rn "passcheck" packages/handwriting/src packages/core/src`
  — Expected: no hits.
- [ ] **Step 6: Ruff clean, commit** — `feat: «Звірка» and «Рукопис» as two single-tool programs`.

### Task 4: Packaging — two PyInstaller specs, two installers

**Files:**
- Move: `packaging/passcheck.spec`, `installer.iss`, `launch.py`, `zvirka.ico`, `zvirka.icns`
  → `packages/passport/packaging/`; `scripts/make_icon.py` → `packages/core/scripts/`
- Create: `packages/handwriting/packaging/{rukopys.spec,installer.iss,launch.py,rukopys.ico,rukopys.icns}`,
  `packages/handwriting/src/rukopys/ui/assets/icon.png` (variant)
- Test: `packages/passport/tests/test_packaging.py`

**Interfaces:**
- Consumes: data locations from Tasks 1–3 (`zvirka_core/ocr/models`, `zvirka_core/data`,
  `passcheck/selftest`, `passcheck/ui/assets`, `rukopys/data`, `rukopys/selftest`,
  `rukopys/ui/assets`, `rukopys/vlm/{models,bin}`).
- Produces: `uv run pyinstaller packages/passport/packaging/passcheck.spec` → `build/dist/zvirka/`
  (`Zvirka`, `zvirka-cli`); `…/handwriting/packaging/rukopys.spec` → `build/dist/rukopys/`
  (`Rukopys`, `rukopys-cli`); Inno output `build/installer/zvirka-setup-<ver>.exe` /
  `rukopys-setup-<ver>.exe`.

- [ ] **Step 1: Write the failing test** `test_packaging.py` (reads the two `.iss` files as text):

```python
def test_passport_installer_upgrades_in_place():  # Review Focus 2
    iss = PASSPORT_ISS.read_text(encoding="utf-8")
    assert "AppId={{6B0E3B8C-5D2F-4E7A-9C51-2F8A7D3E4B10}" in iss
    assert r"DefaultDirName={localappdata}\Programs\Zvirka" in iss
    assert "[InstallDelete]" in iss and r'Name: "{app}\_internal"' in iss
    assert "gguf" not in iss  # no AI model in «Звірка»

def test_installers_are_distinct_programs():  # Review Focus 4
    p, r = PASSPORT_ISS.read_text(encoding="utf-8"), HANDWRITING_ISS.read_text(encoding="utf-8")
    assert _app_id(p) != _app_id(r)
    assert r"DefaultDirName={localappdata}\Programs\Rukopys" in r
    assert 'AppName "Рукопис"' in r and "rukopys-setup-" in r
```

- [ ] **Step 2: Run** `uv run pytest packages/passport/tests/test_packaging.py` — FAIL (files missing).
- [ ] **Step 3: Write the specs and installers.** Passport spec = today's minus the VLM block and
  python-docx data, datas under the new package names, `hiddenimports=["passcheck.ui.main_window",
  "passcheck.cli"]`. Passport `.iss` = today's minus the `.gguf` line, plus
  `[InstallDelete] Type: filesandordirs; Name: "{app}\_internal"`. Handwriting spec = the VLM
  part of today's spec + python-docx data, names `Rukopys`/`rukopys-cli`/`rukopys`; its `.iss`
  = today's with a new GUID, name/folder/exe/installer names from Global Constraints, the
  `.gguf` nocompression line pointing at `_internal\rukopys\vlm\models`, a self-test shortcut
  running `rukopys-cli.exe --self-test`, the same `[InstallDelete]`. Icon variant: extend
  `make_icon.py` with a «Рукопис» variant (same style, a pen in place of the tick).
- [ ] **Step 4: Run** the test — PASS; then on macOS
  `uv run pyinstaller packages/passport/packaging/passcheck.spec --noconfirm --distpath build/dist --workpath build/work && build/dist/zvirka/zvirka-cli --self-test`
  — Expected: `self-test: OK`. Build `rukopys.spec` likewise; `rukopys-cli --self-test` prints
  the OCR part as passing and FAILED only for the missing AI model (no model on the Mac build) —
  record that in the commit message.
- [ ] **Step 5: Ruff clean, commit** — `build: separate PyInstaller specs and installers for «Звірка» and «Рукопис»`.

### Task 5: Workflows, publish script, versions 0.4.0

**Files:**
- Create: `.github/workflows/build-passport.yml`, `.github/workflows/build-handwriting.yml`,
  `scripts/publish_release.sh`
- Delete: `.github/workflows/build-windows.yml`
- Modify: versions → `0.4.0` in `packages/passport/{pyproject.toml,src/passcheck/__init__.py,packaging/installer.iss}`
  and `packages/handwriting/{pyproject.toml,src/rukopys/__init__.py,packaging/installer.iss}`;
  core `0.4.0` too; `uv.lock`
- Test: `packages/passport/tests/test_packaging.py` (add)

**Interfaces:**
- Produces: `scripts/publish_release.sh <exe-prefix> <tag-prefix> <title-name>` — run inside
  `build/installer`: finds `<exe-prefix>-*.exe`, derives `<ver>`, writes `.sha256`,
  `split -b 1900M -d -a 2`, `gh release delete "<tag-prefix>-<ver>" --yes --cleanup-tag || true`,
  `gh release create … --prerelease --target "$GITHUB_SHA"` with notes giving the join command
  (today's step body, parameterised).

- [ ] **Step 1: Write the failing test** (parses workflow YAML as text; no new dependency):

```python
def test_release_tags_do_not_trigger_builds():  # Review Focus 3
    from fnmatch import fnmatch
    triggers = ["passport-v*", "handwriting-v*"]
    for tag in ("passport-installer-0.4.0", "handwriting-installer-0.4.0"):
        assert not any(fnmatch(tag, t) for t in triggers)
    assert 'tags: ["passport-v*"]' in PASSPORT_WF.read_text() and "passport-installer" in PASSPORT_WF.read_text()
    assert 'tags: ["handwriting-v*"]' in HANDWRITING_WF.read_text() and "handwriting-installer" in HANDWRITING_WF.read_text()
    assert "fetch_vlm_assets" not in PASSPORT_WF.read_text()  # «Звірка» never packs the AI model
```

- [ ] **Step 2: Run** it — FAIL (workflows missing).
- [ ] **Step 3: Write the workflows.** Passport: checkout, setup-uv (3.12), `uv sync --frozen
  --all-packages`, `uv run pytest packages/core/tests packages/passport/tests`, PyInstaller
  (passport spec), `build\dist\zvirka\zvirka-cli.exe --self-test`, Inno (same choco/ISCC lookup
  as today, `packages\passport\packaging\installer.iss`), publish
  (`zvirka-setup passport-installer «Звірка»`) under the `main`-or-`refs/tags/passport-v` guard.
  Handwriting: the same plus today's model cache (key on
  `packages/handwriting/packaging/vlm_assets.json`, path `packages/handwriting/packaging/vlm`),
  checksum fetch, `rukopys-cli.exe --self-test`, the AI smoke test as today but
  `build\dist\rukopys\rukopys-cli.exe packages\handwriting\tests\fixtures\handwriting_sample.png --ai` matching «Шевченка», publish
  (`rukopys-setup handwriting-installer «Рукопис»`) under the `main`-or-`refs/tags/handwriting-v`
  guard. Bump versions; `uv lock`.
- [ ] **Step 4: Run** `uv run pytest` — all pass; ruff clean;
  `bash -n scripts/publish_release.sh` — no output.
- [ ] **Step 5: Commit** — `ci: separate build and release workflows for «Звірка» and «Рукопис» (0.4.0)`.

### Task 6: Docs and the second working folder

**Files:**
- Modify: `README.md` (root: what the three packages are, developer setup with
  `uv sync --all-packages`, the parallel-work rule, links to the two READMEs)
- Create: `packages/passport/README.md` (father's passport usage, install over 0.3.x, build and
  `gh release download passport-installer-0.4.0 …` join + `shasum -a 256 -c`),
  `packages/handwriting/README.md` (same for «Рукопис», incl. AI model notes, data licences for
  `uk_words`/Qwen/llama.cpp moved from the old README)

- [ ] **Step 1: Write the READMEs.** Root README states: a change under `packages/core/` runs
  `uv run pytest` (everything) before commit; otherwise core + own package tests. Keep the
  «Private samples policy» section in the root README.
- [ ] **Step 2: Verify** every command in the READMEs exists: `grep -n "gh release download\|pytest\|pyinstaller" README.md packages/*/README.md` and compare against Tasks 4–5 names.
- [ ] **Step 3: Grep the whole branch diff for client data** (`git diff main... | grep -nE` with the
  real-value patterns kept outside the repo) — Expected: no hits. Commit —
  `docs: per-program READMEs and the two-session workflow`.
- [ ] **Step 4: Ask the owner** to approve merging `split-two-programs` into `main` and pushing.
  After merge: `git worktree add ../application-handwriting -b handwriting` (the handwriting
  session's folder); the owner dispatches `build-passport.yml` and `build-handwriting.yml`;
  verify both releases exist (`gh release view passport-installer-0.4.0`,
  `gh release view handwriting-installer-0.4.0`) and the passport installer has a single part
  (no model); record its size and the run time in `packages/passport/README.md`.
