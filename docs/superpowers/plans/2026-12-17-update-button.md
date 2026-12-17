# Update Button Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A «Перевірити оновлення» button in «Звірка» and «Рукопис» that fetches a signed manifest
from this public repo's releases, downloads the right installer (small program-only one for
«Рукопис» when the AI model is unchanged), verifies it and installs it silently. Nothing else in
either program touches the network.

**Architecture:**
- **Offline side** (`zvirka_core.update_target`): imported at startup; never opens a socket.
- **Network side** (`zvirka_core.updater` plus `zvirka_core.ui.update_dialog`): imported only by
  the button's click handler.
- **Publishing** (`scripts/publish_release.py`, which replaces `publish_release.sh`): CI builds
  `latest.json`, signs it with Ed25519 and uploads it to a fixed `<channel>-channel` release.
- **«Рукопис» model move:** the model moves from `_internal` to `{app}\models`, so a program-only
  installer can replace `_internal` without touching it.

**Tech Stack:**
- Python 3.12 standard library (`urllib.request`, `http.server` in tests), `cryptography` (Ed25519).
- PySide6, pytest-qt.
- PyInstaller, Inno Setup 6.5.2+, GitHub Actions (windows-latest), `gh`.

**Spec:** `docs/superpowers/specs/2026-12-17-update-button-design.md`

## Global Constraints

- **Repo and URLs.**
  - Repo: `vadimkalaida/zvirka` (public). Manifest URLs:
    `https://github.com/vadimkalaida/zvirka/releases/download/<channel>-channel/latest.json` and
    `…/latest.json.sig`.
  - Channels: `passport` («Звірка», program id `zvirka`) and `handwriting` («Рукопис», program id
    `rukopys`).
  - Versioned release tags stay `passport-installer-<ver>` / `handwriting-installer-<ver>`. No tag
    may match the `passport-v*` / `handwriting-v*` workflow triggers.
- **Network.**
  - Standard library only. `requests`, `httpx`, `urllib3` and `aiohttp` stay unused (the privacy
    tests forbid them).
  - HTTPS only. Allowed hosts: `github.com`, `objects.githubusercontent.com`,
    `release-assets.githubusercontent.com`, on every redirect hop too.
  - Timeouts: 15 s for the manifest; 30 s per read for downloads.
- **Signing.**
  - Ed25519 via `cryptography`. Signature file = lowercase hex of the 64-byte signature over the
    exact bytes of `latest.json`.
  - Public key = 64 lowercase hex chars in `packages/core/src/zvirka_core/data/update_public_key.txt`.
  - Private key = 64 hex chars in the repo secret `UPDATE_SIGNING_KEY`, never on disk in the repo.
- **Downloads.**
  - Folder: `%TEMP%\zvirka-update\<program>\<version>\`; the updater writes nowhere else.
  - Resume with HTTP `Range`, up to 10 attempts per part.
- **Installer start.**
  - Flags: `/SILENT /SUPPRESSMSGBOXES /NORESTART /NOCANCEL /CLOSEAPPLICATIONS /RELAUNCH`.
  - `/RELAUNCH` is our own flag: only with it does a silent install reopen the program.
- **«Рукопис» model.**
  - `model_id` = first 12 hex chars of
    `sha256("".join(f["sha256"] for f in vlm_assets["model"]["files"]))`.
  - The full installer writes it to `{app}\models\model_id.txt`.
- **Release.**
  - Releases are no longer pre-releases.
  - Publishing refuses a version ≤ the channel's current one unless forced.
- **Strings.** All Ukrainian user text goes in `strings_uk.py`. Exact texts are in Task 4.
- **Client data.** Tests and fixtures use fictional data only (`IVANENKO OLENA`, etc.). The repo
  is public.
- **Commands.**
  - Tests: `uv run pytest -o addopts="--import-mode=importlib" -q <paths>`.
  - Lint: `uv run ruff check . && uv run ruff format --check .`.

## Review Focus

1. **Stale partial file from a different version.** A download was cancelled for 0.5.1 and the
   next click finds 0.5.2. The 0.5.1 bytes must never be resumed into the 0.5.2 file. Pinned by
   the per-version folder test in Task 3.
2. **The channel release doesn't exist yet** (HTTP 404, the first build after this change).
   Expect "no updates yet", not an error dialog. Pinned in Task 2.
3. **Disk full or the temp folder isn't writable** mid-download. Expect a clean error, nothing
   started, partial files removed. Pinned in Task 3.
4. **Running from source (not frozen).** The button must not go online or try to run an
   installer. Pinned in Task 4.
5. **The user closes the window during a download.** The download thread stops and no installer
   starts. Pinned in Task 4.

---

## File Structure

| File | Responsibility |
|---|---|
| `packages/core/src/zvirka_core/update_target.py` (new) | Offline: `UpdateTarget`, version parsing, download folder and cleanup, installed `model_id` |
| `packages/core/src/zvirka_core/updater.py` (new) | Network, imported lazily: fetch and verify the manifest, pick the package, download, launch the installer |
| `packages/core/src/zvirka_core/ui/update_bar.py` (new) | Bottom line: version + button. Imports the dialog only on click |
| `packages/core/src/zvirka_core/ui/update_dialog.py` (new) | Check, offer, progress and errors; worker thread |
| `packages/core/src/zvirka_core/ui/tool_window.py` | Hosts the `UpdateBar`; cleans old downloads on start |
| `packages/core/src/zvirka_core/strings_uk.py` | Update texts; new `OFFLINE_NOTE` |
| `packages/core/src/zvirka_core/data/update_public_key.txt` (new) | Real public key (Task 8) |
| `packages/{passport,handwriting}/src/*/ui/main_window.py` | Pass each program's `UpdateTarget` |
| `packages/{passport,handwriting}/src/*/ui/*_page.py` | `is_busy()` |
| `packages/handwriting/src/rukopys/vlm.py` | Model and runtime looked up separately; model in `{exe dir}\models` |
| `packages/handwriting/packaging/rukopys.spec`, `installer.iss` | No `.gguf` in `_internal`; full/update variants |
| `packages/passport/packaging/installer.iss` | `/RELAUNCH` reopen |
| `scripts/publish_release.py` (new; deletes `publish_release.sh`) | model-id, make-key, build+sign manifest, newer-check, publish via `gh` |
| `.github/workflows/build-{passport,handwriting}.yml` | New publish, `force` input, «Рукопис» second installer and over-install smoke test |
| `packages/{passport,handwriting}/CHANGES_uk.txt` (new) | "What's new" text per version |

---

### Task 1: Offline update helpers (`update_target`)

**Files:**
- Create: `packages/core/src/zvirka_core/update_target.py`
- Modify: `packages/core/pyproject.toml` (add `"cryptography>=42"`), `uv.lock` (`uv lock`)
- Test: `packages/core/tests/test_update_target.py`

**Interfaces:**
- Produces:
  - `REPO = "vadimkalaida/zvirka"`
  - `@dataclass(frozen=True) UpdateTarget(program: str, channel: str, version: str, model_files: tuple[str, ...] = ())`
  - `manifest_urls(channel: str) -> tuple[str, str]`
  - `parse_version(v: str) -> tuple[int, ...]`; raises `ValueError` on anything but dotted integers
  - `install_dir() -> Path | None`: `Path(sys.executable).parent` when `sys.frozen`, else `None`
  - `download_dir(program: str, version: str | None = None) -> Path`: `Path(tempfile.gettempdir()) / "zvirka-update" / program [/ version]`
  - `cleanup_downloads(program: str) -> None`: removes `download_dir(program)`; ignores errors
  - `installed_model_id(app_dir: Path, model_files: tuple[str, ...]) -> str | None`: the stripped
    text of `app_dir/"models"/"model_id.txt"`, only if that file and every model file exist;
    else `None`

- [ ] **Step 1: Write the failing tests**

```python
def test_manifest_urls_point_at_the_channel_release():
    assert manifest_urls("handwriting") == (
        "https://github.com/vadimkalaida/zvirka/releases/download/handwriting-channel/latest.json",
        "https://github.com/vadimkalaida/zvirka/releases/download/handwriting-channel/latest.json.sig",
    )

@pytest.mark.parametrize("a,b", [("0.5.0", "0.4.0"), ("0.10.0", "0.9.9"), ("1.0", "0.99.99")])
def test_versions_compare_numerically(a, b):
    assert parse_version(a) > parse_version(b)

@pytest.mark.parametrize("bad", ["", "v0.5", "0.5.0-beta", "0..1"])
def test_bad_version_is_rejected(bad):
    with pytest.raises(ValueError):
        parse_version(bad)

def test_installed_model_id_needs_the_id_file_and_every_model_file(tmp_path):
    files = ("a.gguf", "b.gguf")
    m = tmp_path / "models"; m.mkdir()
    (m / "model_id.txt").write_text("66358cb18bb6\n")
    (m / "a.gguf").write_bytes(b"x")
    assert installed_model_id(tmp_path, files) is None          # b.gguf missing
    (m / "b.gguf").write_bytes(b"x")
    assert installed_model_id(tmp_path, files) == "66358cb18bb6"

def test_download_dir_is_per_program_and_version(tmp_path, monkeypatch):
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    assert download_dir("rukopys", "0.5.1") == tmp_path / "zvirka-update" / "rukopys" / "0.5.1"

def test_cleanup_removes_old_downloads_and_tolerates_none(tmp_path, monkeypatch):
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    cleanup_downloads("zvirka")                                  # nothing there: no error
    d = download_dir("zvirka", "0.5.0"); d.mkdir(parents=True); (d / "x.exe").write_bytes(b"1")
    cleanup_downloads("zvirka")
    assert not download_dir("zvirka").exists()

def test_install_dir_only_when_frozen(monkeypatch):
    monkeypatch.delattr(sys, "frozen", raising=False)
    assert install_dir() is None
```

- [ ] **Step 2:** Run `uv run pytest -o addopts="--import-mode=importlib" -q packages/core/tests/test_update_target.py`.
  Expected: FAIL (module missing).
- [ ] **Step 3:** Implement the interfaces above. Add `cryptography>=42` to the core dependencies
  and run `uv lock`.
- [ ] **Step 4:** Run the tests again. Expected: PASS.
- [ ] **Step 5: Commit** `feat(update): offline update helpers (version, download folder, installed model id)`

---

### Task 2: Manifest check and package choice (`updater`, part 1)

**Files:**
- Create: `packages/core/src/zvirka_core/updater.py`
- Test: `packages/core/tests/test_updater.py`, plus a shared helper `packages/core/tests/update_fixtures.py`:
  - a test key pair `PRIV`/`PUB`;
  - `make_manifest(**overrides) -> bytes` (zvirka by default), `make_rukopys_manifest(**o)`,
    `sign(data, priv) -> str`;
  - `serve(data, sig=None)`, a fake `fetch` that returns the manifest or its signature by URL
    suffix;
  - `write_models(app_dir, model_id)`;
  - the targets `ZV_050 = UpdateTarget("zvirka", "passport", "0.5.0")` and `RK_050` (rukopys,
    with two model file names).

**Interfaces:**
- Consumes: Task 1.
- Produces:
  - `class UpdateError(Exception)` with attribute `kind: str`, one of `"offline"`,
    `"bad_signature"`, `"bad_manifest"`, `"bad_download"`, `"disk"`, `"cancelled"`.
  - `@dataclass(frozen=True) Part(url: str, size: int)`
  - `@dataclass(frozen=True) Package(parts: tuple[Part, ...], sha256: str, size: int, name: str)`.
    `name` is the joined exe's file name, the last path segment of the first part's URL with any
    `.part-NN` suffix removed.
  - `@dataclass(frozen=True) Manifest(program, version, notes, model_id: str | None, full: Package, update: Package | None)`
  - `public_key_hex() -> str`: reads `bundled("zvirka_core", "data", "update_public_key.txt")`
  - `verify_signature(data: bytes, sig_hex: str, key_hex: str) -> bool`
  - `parse_manifest(data: bytes, program: str) -> Manifest`. Raises `UpdateError("bad_manifest")`
    on bad JSON, missing keys, a program mismatch, a non-HTTPS part URL, sizes that don't add up,
    or a SHA-256 that isn't 64 hex chars.
  - `check(target: UpdateTarget, fetch=None) -> Manifest | None`. `fetch(url) -> bytes | None`
    defaults to the real HTTPS GET from Task 3 (`None` means HTTP 404). It fetches the `.sig`
    first, then the manifest, and verifies before it parses. It returns `None` when the channel is
    missing or the remote isn't newer. Connection failure raises `UpdateError("offline")`.
  - `choose_package(manifest: Manifest, target: UpdateTarget, app_dir: Path | None) -> Package`:
    `update` only if `manifest.update` exists, `target.model_files` is non-empty, `app_dir` isn't
    `None`, and `installed_model_id(app_dir, target.model_files) == manifest.model_id`.
    Otherwise `full`.

- [ ] **Step 1: Write the failing tests** (every test signs with the test key and monkeypatches
  `updater.public_key_hex`)

```python
def test_newer_signed_manifest_is_offered():
    m = check(ZV_050, fetch=serve(make_manifest(version="0.5.1")))
    assert m.version == "0.5.1" and m.full.name == "zvirka-setup-0.5.1.exe"

def test_same_or_older_version_is_not_offered():
    assert check(ZV_050, fetch=serve(make_manifest(version="0.5.0"))) is None

def test_missing_channel_means_no_updates_yet():           # Review Focus 2
    assert check(ZV_050, fetch=lambda url: None) is None

def test_tampered_manifest_is_refused():
    data = make_manifest(version="0.5.1"); sig = sign(data, PRIV)
    with pytest.raises(UpdateError) as e:
        check(ZV_050, fetch=serve(data.replace(b"0.5.1", b"0.5.2"), sig))
    assert e.value.kind == "bad_signature"

def test_manifest_for_the_other_program_is_refused():
    with pytest.raises(UpdateError) as e:
        check(ZV_050, fetch=serve(make_manifest(program="rukopys", version="0.5.1")))
    assert e.value.kind == "bad_manifest"

def test_plain_http_part_url_is_refused():
    with pytest.raises(UpdateError):
        parse_manifest(make_manifest(full_url="http://github.com/x.exe"), "zvirka")

def test_small_update_only_when_installed_model_matches(tmp_path):
    m = parse_manifest(make_rukopys_manifest(model_id="66358cb18bb6"), "rukopys")
    assert choose_package(m, RK_050, None) is m.full                     # not installed (dev)
    write_models(tmp_path, model_id="66358cb18bb6")
    assert choose_package(m, RK_050, tmp_path) is m.update
    write_models(tmp_path, model_id="000000000000")
    assert choose_package(m, RK_050, tmp_path) is m.full                 # model changed

def test_zvirka_always_gets_the_full_installer(tmp_path):
    m = parse_manifest(make_manifest(version="0.5.1"), "zvirka")
    assert choose_package(m, ZV_050, tmp_path) is m.full
```

- [ ] **Step 2:** Run `uv run pytest -o addopts="--import-mode=importlib" -q packages/core/tests/test_updater.py`.
  Expected: FAIL.
- [ ] **Step 3:** Implement the Produces list. Keep `import urllib.request` and
  `from cryptography…` at module level: the whole module is network-side and lazily imported.
- [ ] **Step 4:** Run the tests again. Expected: PASS.
- [ ] **Step 5: Commit** `feat(update): signed manifest check and installer choice`

---

### Task 3: Download with resume, host policy and verification (`updater`, part 2)

**Files:**
- Modify: `packages/core/src/zvirka_core/updater.py`
- Test: `packages/core/tests/test_updater_download.py`, using a local fake server fixture in
  `packages/core/tests/update_fixtures.py`. The fixture is a `ThreadingHTTPServer` on 127.0.0.1
  that honours `Range`, can drop the connection after N bytes on the first M requests, and records
  every request.

**Interfaces:**
- Consumes: Tasks 1–2.
- Produces:
  - `ALLOWED_HOSTS: frozenset[str]` (Global Constraints) and `REQUIRE_HTTPS = True`. Tests
    monkeypatch these to `{"127.0.0.1"}` / `False`.
  - `fetch(url: str) -> bytes | None`: the default `check()` fetcher. 404 → `None`; other HTTP or
    URL errors → `UpdateError("offline")`.
  - `download(package: Package, dest: Path, progress: Callable[[int, int], None], cancel: threading.Event) -> Path`:
    - downloads every part into `dest` with resume: send `Range: bytes=<have>-`; a 206 reply
      appends, a 200 reply restarts the file;
    - up to 10 attempts per part;
    - joins multiple parts into `dest/package.name`, checks size and SHA-256, deletes the parts,
      and returns the exe path;
    - errors: a wrong hash → `UpdateError("bad_download")` with the files deleted; an `OSError`
      while writing → `UpdateError("disk")` with partial files deleted; `cancel` set →
      `UpdateError("cancelled")`.
  - Every request goes through one opener whose redirect handler rejects any hop outside
    `ALLOWED_HOSTS` or not HTTPS, as `UpdateError("bad_download")`.

- [ ] **Step 1: Write the failing tests**

```python
def test_download_resumes_after_dropped_connections(server, tmp_path):
    server.drop_after(bytes_=300_000, times=3)
    exe = download(server.package(size=1_000_000, parts=2), tmp_path, noop, Event())
    assert exe.read_bytes() == server.payload
    assert any(r.headers.get("Range") for r in server.requests)          # resumed, not restarted

def test_wrong_hash_installs_nothing_and_leaves_no_files(server, tmp_path):
    pkg = replace(server.package(size=50_000), sha256="0" * 64)
    with pytest.raises(UpdateError) as e: download(pkg, tmp_path, noop, Event())
    assert e.value.kind == "bad_download" and list(tmp_path.iterdir()) == []

def test_unwritable_folder_is_a_clean_disk_error(server, tmp_path):    # Review Focus 3
    ro = tmp_path / "ro"; ro.mkdir(); ro.chmod(0o500)
    with pytest.raises(UpdateError) as e: download(server.package(size=10_000), ro, noop, Event())
    assert e.value.kind == "disk"

def test_cancel_stops_the_download(server, tmp_path):
    ev = Event(); ev.set()
    with pytest.raises(UpdateError) as e: download(server.package(size=10_000), tmp_path, noop, ev)
    assert e.value.kind == "cancelled"

def test_other_version_partial_files_are_never_resumed(server, tmp_path, monkeypatch):  # RF 1
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    old = download_dir("zvirka", "0.5.1"); old.mkdir(parents=True)
    (old / "zvirka-setup-0.5.2.exe").write_bytes(b"GARBAGE")   # name collision, wrong folder
    exe = download(server.package(size=20_000, name="zvirka-setup-0.5.2.exe"),
                   download_dir("zvirka", "0.5.2"), noop, Event())
    assert exe.read_bytes() == server.payload

def test_defaults_refuse_plain_http_and_foreign_hosts(no_network):
    for url in ("http://github.com/a", "https://example.com/a"):
        with pytest.raises(UpdateError): fetch(url)               # refused before any socket

def test_redirect_to_a_foreign_host_is_refused(server, tmp_path):
    server.redirect_to("http://127.0.0.2/evil")
    with pytest.raises(UpdateError): download(server.package(size=1000), tmp_path, noop, Event())
```

(`noop = lambda done, total: None`. `server.package(...)` builds a `Package` whose part URLs point
at the fake server.) Mark the chmod test `skipif(sys.platform == "win32")`.

- [ ] **Step 2:** Run the tests. Expected: FAIL.
- [ ] **Step 3:** Implement. Read in 1 MiB chunks; call `progress(done, package.size)` after each.
  Log (`logging`, module logger) only versions, byte counts and outcomes: no paths, no URLs with
  user names.
- [ ] **Step 4:** Run the tests again. Expected: PASS. Also run the whole core suite.
- [ ] **Step 5: Commit** `feat(update): resumable, verified download limited to GitHub hosts`

---

### Task 4: Button, dialog and installer launch (UI)

**Files:**
- Create: `packages/core/src/zvirka_core/ui/update_bar.py`, `packages/core/src/zvirka_core/ui/update_dialog.py`
- Modify:
  - `packages/core/src/zvirka_core/ui/tool_window.py`, `packages/core/src/zvirka_core/strings_uk.py`,
    `packages/core/src/zvirka_core/updater.py` (`launch_installer`)
  - `packages/passport/src/passcheck/ui/main_window.py`, `packages/passport/src/passcheck/ui/passport_page.py`
  - `packages/handwriting/src/rukopys/ui/main_window.py`, `packages/handwriting/src/rukopys/ui/handwriting_page.py`
  - both programs' `strings_uk.py` re-exports
- Test: `packages/core/tests/test_update_ui.py`, plus one test in each program's `test_ui.py`

**Interfaces:**
- Consumes: Tasks 1–3.
- Produces:
  - `updater.launch_installer(exe: Path) -> None`. It runs `subprocess.Popen([str(exe), *INSTALLER_FLAGS])`
    with `DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP` on Windows, where
    `INSTALLER_FLAGS = ("/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/NOCANCEL", "/CLOSEAPPLICATIONS", "/RELAUNCH")`.
  - `ToolWindow(page, title, engine=None, update_target: UpdateTarget | None = None)`. With a
    target it adds `UpdateBar` as a permanent widget of the status bar and calls
    `cleanup_downloads(target.program)` once at startup.
  - `UpdateBar(target, is_busy: Callable[[], bool], parent)` shows `S.UPDATE_VERSION.format(version=…)`
    and a `QPushButton(S.UPDATE_BUTTON)` named `UpdateButton`. On click:
    - busy → `QMessageBox.information(S.UPDATE_BUSY)`;
    - `install_dir() is None` → `information(S.UPDATE_DEV_ONLY)`, with no import of `updater`;
    - otherwise it lazily imports `zvirka_core.ui.update_dialog` and runs
      `UpdateDialog(target, install_dir(), parent).exec()`.
  - `UpdateDialog`, a QDialog with a QThread worker:
    - Check states: not newer → `S.UPDATE_LATEST`; error kinds map to `S.UPDATE_ERR_<KIND>`.
    - Offer: `S.UPDATE_OFFER` + [`S.UPDATE_YES`] [`S.UPDATE_LATER`].
    - Download: progress bar + [`S.UPDATE_CANCEL`]; closing the dialog = cancel.
    - Success: `launch_installer(exe)`, then `QApplication.quit()`.
  - Pages gain `is_busy() -> bool` (a worker is running).
  - Ruling vs spec §5 ("button disabled while a recognition runs"): the button stays enabled
    and a click while busy shows `S.UPDATE_BUSY`. Same effect (no update during a recognition),
    no signal wiring from both pages. The modal dialog blocks starting a recognition during an
    update.
  - Main windows pass:
    - `UpdateTarget("zvirka", "passport", passcheck.__version__)`;
    - `UpdateTarget("rukopys", "handwriting", rukopys.__version__, (vlm.MODEL_FILE, vlm.MMPROJ_FILE))`.
- Exact strings (core `strings_uk.py`):
  ```python
  OFFLINE_NOTE = "Працює без інтернету. Дані нікуди не надсилаються і не зберігаються. Інтернет потрібен лише для кнопки оновлення."
  UPDATE_BUTTON = "Перевірити оновлення"
  UPDATE_VERSION = "Версія {version}"
  UPDATE_CHECKING = "Перевіряю наявність оновлень…"
  UPDATE_LATEST = "У вас найновіша версія ({version})."
  UPDATE_OFFER = "Є нова версія {new} (зараз {current}).\n\nЩо нового:\n{notes}\n\nЗавантажити (≈{size_mb} МБ) і встановити?"
  UPDATE_YES = "Оновити"
  UPDATE_LATER = "Пізніше"
  UPDATE_CANCEL = "Скасувати"
  UPDATE_DOWNLOADING = "Завантаження: {done_mb} з {total_mb} МБ"
  UPDATE_INSTALLING = "Встановлюю оновлення — програма закриється і відкриється знову."
  UPDATE_BUSY = "Зачекайте, поки завершиться поточна перевірка, і спробуйте ще раз."
  UPDATE_DEV_ONLY = "Оновлення працює лише у встановленій програмі."
  UPDATE_ERR_OFFLINE = "Немає з'єднання з інтернетом. Спробуйте пізніше."
  UPDATE_ERR_BAD_SIGNATURE = "Оновлення не пройшло перевірку безпеки. Нічого не змінено."
  UPDATE_ERR_BAD_MANIFEST = UPDATE_ERR_BAD_SIGNATURE
  UPDATE_ERR_BAD_DOWNLOAD = "Завантажений файл пошкоджений. Нічого не змінено — спробуйте ще раз."
  UPDATE_ERR_DISK = "Не вдалося зберегти оновлення (немає місця на диску?). Нічого не змінено."
  UPDATE_ERR_CANCELLED = "Оновлення скасовано. Нічого не змінено."
  ```

- [ ] **Step 1: Write the failing tests** (qtbot; `updater.check`, `download` and
  `launch_installer` are monkeypatched; no network)

```python
def test_status_bar_shows_version_and_button(qtbot):
    win = make_window(qtbot, ZV_050)
    assert win.findChild(QPushButton, "UpdateButton").text() == S.UPDATE_BUTTON
    assert S.UPDATE_VERSION.format(version="0.5.0") in all_label_texts(win)

def test_running_from_source_never_loads_the_updater(qtbot, monkeypatch):   # Review Focus 4
    sys.modules.pop("zvirka_core.updater", None)
    shown = capture_message_boxes(monkeypatch)
    click_update(make_window(qtbot, ZV_050))                  # not frozen
    assert shown == [S.UPDATE_DEV_ONLY] and "zvirka_core.updater" not in sys.modules

def test_busy_page_refuses_to_update(qtbot, monkeypatch): ...  # shown == [S.UPDATE_BUSY]

def test_closing_during_download_cancels_and_installs_nothing(qtbot, monkeypatch):  # RF 5
    frozen(monkeypatch); slow_download(monkeypatch); launched = record_launch(monkeypatch)
    dlg = start_update_and_accept(qtbot, ZV_050, new="0.5.1")
    dlg.close(); qtbot.waitUntil(lambda: not dlg.worker.isRunning())
    assert launched == []

def test_successful_update_launches_installer_and_quits(qtbot, monkeypatch):
    ...; assert launched == [tmp_exe] and quit_called

def test_installer_flags():
    assert INSTALLER_FLAGS == ("/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/NOCANCEL",
                               "/CLOSEAPPLICATIONS", "/RELAUNCH")
```

Plus one test per program in its `test_ui.py`: the main window has an `UpdateButton`, and its
target has the right `program`/`channel` (and, for «Рукопис», the two model files).

- [ ] **Step 2:** Run `uv run pytest -o addopts="--import-mode=importlib" -q packages/core/tests/test_update_ui.py`.
  Expected: FAIL.
- [ ] **Step 3:** Implement. `update_bar.py` must not import `updater` or `update_dialog` at
  module level.
- [ ] **Step 4:** Run the core, passport and handwriting suites. Expected: all PASS. The existing
  UI tests still pass with the status bar added.
- [ ] **Step 5: Commit** `feat(update): «Перевірити оновлення» button and update dialog in both programs`

---

### Task 5: Privacy guarantees for the update path

**Files:**
- Modify: `packages/passport/tests/test_privacy.py`, `packages/handwriting/tests/test_privacy.py`

**Interfaces:**
- Consumes: Task 4 (`zvirka_core.updater`, `zvirka_core.ui.update_dialog`).

- [ ] **Step 1: Write the failing-if-broken tests.** Each test runs in a clean subprocess, because
  the in-process `sys.modules` already holds the updater from Task 2–4 tests.

```python
def test_check_and_window_never_load_update_code():
    code = (
        "import os, sys; os.environ['QT_QPA_PLATFORM']='offscreen';"
        "from passcheck.cli import main; main(['--self-test']);"
        "from PySide6.QtWidgets import QApplication; app=QApplication([]);"
        "from passcheck.ui.main_window import MainWindow; MainWindow().close();"
        "bad=[m for m in ('zvirka_core.updater','zvirka_core.ui.update_dialog') if m in sys.modules];"
        "print('LOADED', bad)"
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=600)
    assert "LOADED []" in out.stdout, out.stdout + out.stderr
```

The «Рукопис» twin uses `rukopys.cli` and `rukopys.ui.main_window`. Its self-test exits non-zero
without the model; ignore the return code and assert only on the `LOADED` line.

- [ ] **Step 2:** Run it, then temporarily add `import zvirka_core.updater` at the top of
  `update_bar.py` and run it again. Expected: FAIL (proves the test bites). Revert.
- [ ] **Step 3:** Run both privacy files. Expected: PASS, along with all existing privacy tests.
- [ ] **Step 4: Commit** `test(privacy): checks and windows never load the update code`

---

### Task 6: «Рукопис» model lives in `{app}\models`

**Files:**
- Modify: `packages/handwriting/src/rukopys/vlm.py`, `packages/handwriting/packaging/rukopys.spec`
- Test: `packages/handwriting/tests/test_vlm.py`. Replace the three `_candidate_dirs` tests and
  update `test_locate_returns_none_without_model`.

**Interfaces:**
- Produces:
  - `_model_dirs() -> list[Path]`:
    - frozen: `[Path(sys.executable).parent / "models"]`, then `$ZVIRKA_VLM_DIR` and
      `$ZVIRKA_VLM_DIR/models`;
    - dev: `packaging/vlm/models`, then `.models`.
  - `_runtime_dirs() -> list[Path]`:
    - frozen: `[bundled("rukopys", "vlm", "bin")]`, then `$ZVIRKA_VLM_DIR/bin`;
    - dev: `packaging/vlm/bin`, then `PATH` via `shutil.which`.
  - `locate()`: the first dir with both model files, plus the first runtime binary; `None` if
    either is missing.

- [ ] **Step 1: Write the failing tests**

```python
def test_built_app_finds_model_next_to_the_exe_and_runtime_in_the_bundle(monkeypatch, tmp_path):
    app = tmp_path / "Rukopys"; meipass = app / "_internal"
    (app / "models").mkdir(parents=True)
    for f in (vlm.MODEL_FILE, vlm.MMPROJ_FILE): (app / "models" / f).write_bytes(b"x")
    exe = meipass / "rukopys" / "vlm" / "bin" / ("llama-mtmd-cli.exe" if sys.platform == "win32" else "llama-mtmd-cli")
    exe.parent.mkdir(parents=True); exe.write_bytes(b"x")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(meipass), raising=False)
    monkeypatch.setattr(sys, "executable", str(app / "Rukopys.exe"))
    monkeypatch.delenv("ZVIRKA_VLM_DIR", raising=False)
    rt = vlm.locate()
    assert rt.model == app / "models" / vlm.MODEL_FILE and rt.binary == exe

def test_built_app_without_models_folder_has_no_ai(monkeypatch, tmp_path): ...   # locate() is None

def test_dev_model_folder_is_where_the_fetch_script_writes(monkeypatch):
    ...; assert package_root / "packaging" / "vlm" / "models" in vlm._model_dirs()
```

- [ ] **Step 2:** Run the tests. Expected: FAIL.
- [ ] **Step 3:** Implement the split lookup. In `rukopys.spec`, drop the `VLM / "models"`
  `datas` entry and keep `bin`.
- [ ] **Step 4:** Run the handwriting suite. Expected: PASS.
- [ ] **Step 5: Commit** `refactor(rukopys): AI model next to the program, runtime in the bundle`

---

### Task 7: Installers: «Рукопис» full and program-only variants, silent relaunch for both

**Files:**
- Modify: `packages/handwriting/packaging/installer.iss`, `packages/passport/packaging/installer.iss`
- Test: `packages/handwriting/tests/test_packaging.py`, `packages/passport/tests/test_packaging.py`

**Interfaces:**
- Consumes: Task 6 layout. The workflow (Task 9) copies the models to `build\dist\rukopys\models\`
  before the installer step.
- Produces (ISCC defines):
  - `/DModelId=<12 hex>` (required, `#error` if missing).
  - `/DUpdateOnly` selects the program-only variant.
- Both `.iss` files:
  - `[Run]` gains `Filename: "{app}\{#AppExe}"; Flags: nowait; Check: WizardSilent and ShouldRelaunch`;
  - `[Code]` defines `ShouldRelaunch` = any `ParamStr(i)` equals `/RELAUNCH` (case-insensitive);
  - the existing `postinstall skipifsilent` entry stays.
- «Рукопис» full (default):
  - `OutputBaseFilename=rukopys-setup-{#AppVersion}`;
  - `[InstallDelete]` adds `{app}\models`;
  - `[Files]`: `build\dist\rukopys\*` excluding `models\*`, plus `build\dist\rukopys\models\*.gguf`
    → `{app}\models` with `nocompression`;
  - `CurStepChanged(ssPostInstall)` writes `{#ModelId}` to `{app}\models\model_id.txt`.
- «Рукопис» update (`UpdateOnly`):
  - `OutputBaseFilename=rukopys-update-{#AppVersion}`;
  - no `.gguf` files and no `{app}\models` in `[InstallDelete]`;
  - `InitializeSetup` reads the installed app dir from
    `HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\{#AppIdBare}_is1` value
    `Inno Setup: App Path`. It requires `<dir>\models\model_id.txt` = `{#ModelId}` and both
    `.gguf` files. On failure it reopens `<dir>\Rukopys.exe` if present (`Exec`, no wait) and
    returns `False`, without touching anything.
  - `AppIdBare` is the AppId GUID without the doubled leading `{`.

- [ ] **Step 1: Write the failing tests** (text checks, as the existing packaging tests do)

```python
def test_update_only_installer_never_touches_the_model():
    iss = HANDWRITING_ISS.read_text(encoding="utf-8")
    upd = ifdef_block(iss, "UpdateOnly")                       # helper: text under #ifdef UpdateOnly
    assert "rukopys-update-" in upd and "gguf" not in upd and r"{app}\models" not in deletes(upd)
    assert "InitializeSetup" in iss and "model_id.txt" in iss and "Inno Setup: App Path" in iss

def test_full_installer_replaces_the_model_and_records_its_id():
    full = ifndef_block(HANDWRITING_ISS.read_text(encoding="utf-8"), "UpdateOnly")
    assert r'Name: "{app}\models"' in full and "model_id.txt" in full and "nocompression" in full

@pytest.mark.parametrize("iss", [PASSPORT_ISS, HANDWRITING_ISS])
def test_silent_update_reopens_the_program_only_when_asked(iss):
    t = iss.read_text(encoding="utf-8")
    assert "Check: WizardSilent and ShouldRelaunch" in t and "/RELAUNCH" in t
    assert "skipifsilent" in t                                 # manual installs unchanged
```

- [ ] **Step 2:** Run the tests. Expected: FAIL.
- [ ] **Step 3:** Implement the `.iss` changes. Compile-checking happens on Windows CI (Task 9);
  locally only the text tests run.
- [ ] **Step 4:** Run the tests again. Expected: PASS.
- [ ] **Step 5: Commit** `feat(installer): «Рукопис» program-only installer; silent updates reopen the program`

---

### Task 8: Release tooling in Python (`scripts/publish_release.py`) and the real signing key

**Files:**
- Create: `scripts/publish_release.py`, `packages/core/src/zvirka_core/data/update_public_key.txt`
- Delete: `scripts/publish_release.sh`
- Test: `packages/core/tests/test_release_script.py` (loads the script with
  `importlib.util.spec_from_file_location`). Move the two publish tests out of
  `packages/passport/tests/test_packaging.py`; they run on Windows too now, so drop `posix_only`.

**Interfaces:**
- Consumes: Task 2's manifest format (`parse_manifest` must accept what this builds).
- Produces (functions plus an argparse CLI):
  - `model_id(vlm_assets_path: Path) -> str` (CLI `model-id <json>`, prints it)
  - `make_key() -> tuple[str, str]` (private hex, public hex). The CLI `make-key` writes the
    public key file, prints nothing secret, and pipes the private key to
    `gh secret set UPDATE_SIGNING_KEY`.
  - `split_if_needed(exe: Path, part_bytes: int) -> list[Path]` (≤ limit: `[exe]`; else
    `exe.part-00…`)
  - `top_changes(changes_path: Path, version: str) -> str`: the text under the first `## <ver>`
    heading. Raises `SystemExit` if the first heading isn't `version`.
  - `build_manifest(program, version, tag, repo, sha, notes, full: list[Path], update: list[Path] | None, model_id: str | None) -> bytes`
    (sorted keys, UTF-8, `ensure_ascii=False`)
  - `sign(data: bytes, private_hex: str) -> str`
  - `is_publishable(current_manifest: bytes | None, version: str, force: bool) -> bool`
  - `publish(args, run=subprocess.run)`. CLI:
    `publish --program zvirka|rukopys --channel passport|handwriting --tag-prefix passport-installer|handwriting-installer --title «Звірка» --changes <path> [--model-id ID] [--force]`,
    run in `build/installer`, with `GITHUB_SHA`, `GH_REPO` and `UPDATE_SIGNING_KEY` from the
    environment. It runs these steps in order:
    1. fetch the current channel manifest (`gh release download <channel>-channel -p latest.json`;
       missing → `None`);
    2. `is_publishable` (refuses with exit code 1 and a clear message);
    3. split;
    4. `gh release delete <tag> --yes --cleanup-tag` (ignore failure), then
       `gh release create <tag> <files> --target <sha> --title … --notes …` (no `--prerelease`);
    5. build and sign `latest.json`;
    6. ensure the `<channel>-channel` release exists (`gh release view`, else create it with
       `--latest=false`);
    7. `gh release upload <channel>-channel latest.json latest.json.sig --clobber`.
  - The part size is 1900 MiB (override with env `PUBLISH_PART_BYTES` in tests only).

- [ ] **Step 1: Write the failing tests**

```python
def test_model_id_matches_the_spec():
    expected = hashlib.sha256("".join(f["sha256"] for f in ASSETS["model"]["files"]).encode()).hexdigest()[:12]
    assert script.model_id(VLM_ASSETS) == expected

def test_built_manifest_round_trips_through_the_app(tmp_path):
    full = script.split_if_needed(sparse(tmp_path / "rukopys-setup-0.5.0.exe", 3000), 2000)
    upd = [sparse(tmp_path / "rukopys-update-0.5.0.exe", 500)]
    data = script.build_manifest("rukopys", "0.5.0", "handwriting-installer-0.5.0", "vadimkalaida/zvirka",
                                 "abc", "Що нового", full, upd, "66358cb18bb6")
    priv, pub = script.make_key()
    assert updater.verify_signature(data, script.sign(data, priv), pub)
    m = updater.parse_manifest(data, "rukopys")
    assert [p.url.rsplit("/", 1)[1] for p in m.full.parts] == ["rukopys-setup-0.5.0.exe.part-00",
                                                               "rukopys-setup-0.5.0.exe.part-01"]
    assert m.full.size == 3000 and m.update.size == 500 and m.model_id == "66358cb18bb6"

def test_same_or_older_version_is_not_published_unless_forced():
    cur = manifest_bytes(version="0.5.0")
    assert not script.is_publishable(cur, "0.5.0", force=False)
    assert script.is_publishable(cur, "0.5.0", force=True)
    assert script.is_publishable(None, "0.5.0", force=False)

def test_changes_file_must_start_with_this_version(tmp_path): ...

def test_publish_creates_a_normal_release_and_updates_the_channel(tmp_path):
    calls = run_publish(tmp_path, recorder)                    # fake `run`, no real gh
    create = next(c for c in calls if c[:3] == ["gh", "release", "create"])
    assert "--prerelease" not in create
    assert ["gh", "release", "upload", "passport-channel", "latest.json", "latest.json.sig", "--clobber"] in calls

def test_small_installer_is_published_as_a_plain_exe(tmp_path): ...       # moved, adapted
def test_installer_over_the_release_file_limit_is_split(tmp_path): ...    # moved, adapted
def test_public_key_is_a_real_key():
    key = (CORE_DATA / "update_public_key.txt").read_text().strip()
    assert re.fullmatch(r"[0-9a-f]{64}", key)
```

- [ ] **Step 2:** Run `uv run pytest -o addopts="--import-mode=importlib" -q packages/core/tests/test_release_script.py`.
  Expected: FAIL.
- [ ] **Step 3:** Implement the script and delete `publish_release.sh`.
- [ ] **Step 4: Owner gate.** Ask the owner before the next step, because it writes a secret to
  GitHub: "Generate the update signing key, commit the public key, and store the private key as
  the GitHub secret UPDATE_SIGNING_KEY?" Then run
  `uv run python scripts/publish_release.py make-key`. Check with `gh secret list` that
  `UPDATE_SIGNING_KEY` is listed, and with `git status` that no private key file exists.
- [ ] **Step 5:** Run the core and passport suites. Expected: PASS.
- [ ] **Step 6: Commit** `feat(release): signed update manifest; publish in Python; real update key`
  (the public key file only)

---

### Task 9: Workflows

**Files:**
- Modify: `.github/workflows/build-passport.yml`, `.github/workflows/build-handwriting.yml`
- Test: `packages/passport/tests/test_packaging.py`, `packages/handwriting/tests/test_packaging.py`

**Interfaces:**
- Consumes: Tasks 6–8.
- **Both workflows:**
  - `workflow_dispatch.inputs.force` (boolean, default false; description: "Republish the same
    version").
  - Publish step: `uv run python ../../scripts/publish_release.py publish …` with
    `UPDATE_SIGNING_KEY: ${{ secrets.UPDATE_SIGNING_KEY }}` and `--force` when
    `inputs.force == true`.
  - A new step "Signing key present" fails early if the secret is empty.
- **`build-handwriting.yml` only:**
  - after PyInstaller: copy `packages/handwriting/packaging/vlm/models/*.gguf` to
    `build/dist/rukopys/models/`. The built-app self-test and AI smoke test then exercise the new
    layout.
  - `MODEL_ID=$(uv run python scripts/publish_release.py model-id packages/handwriting/packaging/vlm_assets.json)`
    goes into `$GITHUB_ENV`.
  - ISCC runs twice: `/DModelId=$env:MODEL_ID`, then `/DModelId=$env:MODEL_ID /DUpdateOnly`.
  - New step "Program-only installer over a full install" (pwsh):
    1. `rukopys-setup-*.exe /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /DIR=C:\rk`, waiting for it
       to finish;
    2. `rukopys-update-*.exe /VERYSILENT /SUPPRESSMSGBOXES /NORESTART`, waiting;
    3. `C:\rk\rukopys-cli.exe --self-test` must print `AI model: OK` and `self-test: OK`;
    4. `Test-Path C:\rk\models\model_id.txt` must be true.

    No `/RELAUNCH` here, so no GUI starts on the runner.
  - Publish with `--model-id $MODEL_ID`.

- [ ] **Step 1: Write the failing tests** (text checks on the YAML: the `force` input exists, the
  publish step calls `publish_release.py` with the secret, no `--prerelease` anywhere, the
  handwriting workflow runs ISCC with `/DUpdateOnly`, the over-install step runs `--self-test`,
  and `.sh` is no longer referenced)
- [ ] **Step 2:** Run the tests. Expected: FAIL.
- [ ] **Step 3:** Edit both workflows.
- [ ] **Step 4:** Run the tests and `uv run ruff check . && uv run ruff format --check .`.
  Expected: PASS.
- [ ] **Step 5: Commit** `ci: publish signed update channels; build and test the «Рукопис» program-only installer`

---

### Task 10: Version 0.5.0, "what's new", docs

**Files:**
- Modify:
  - the version in `packages/{core,passport,handwriting}/pyproject.toml`, the three
    `__init__.py`, and both `installer.iss` (`AppVersion`);
  - `README.md`, `packages/passport/README.md`, `packages/handwriting/README.md`: how updates
    work, the one manual install of 0.5.0, `force`.
- Create: `packages/passport/CHANGES_uk.txt`, `packages/handwriting/CHANGES_uk.txt`, each
  starting with `## 0.5.0` and a two-line Ukrainian summary (update button; for «Рукопис» also
  "smaller updates").
- Test: `packages/core/tests/test_versions.py`

- [ ] **Step 1: Write the failing test**

```python
@pytest.mark.parametrize("pkg,mod,iss,changes", [...passport..., ...handwriting...])
def test_versions_agree_everywhere(pkg, mod, iss, changes):
    v = importlib.import_module(mod).__version__
    assert f'version = "{v}"' in (PKG / pkg / "pyproject.toml").read_text()
    assert f'#define AppVersion "{v}"' in iss.read_text(encoding="utf-8")
    assert changes.read_text(encoding="utf-8").startswith(f"## {v}\n")
```

- [ ] **Step 2:** Run it. Expected: FAIL (no CHANGES files yet).
- [ ] **Step 3:** Bump to 0.5.0 everywhere and write the CHANGES files and READMEs.
- [ ] **Step 4:** Run the full suite and the lint. Expected: PASS.
- [ ] **Step 5: Commit** `chore: release 0.5.0 (update button)`

---

### Task 11: Release and acceptance (with the owner)

Not code. Every push and dispatch needs the owner's go-ahead.

- [ ] Grep the branch diff for real client data before pushing (standing rule). Ask the owner to
  push.
- [ ] The owner dispatches `build-passport.yml` and `build-handwriting.yml`. Verify:
  - both green;
  - releases `passport-installer-0.5.0` / `handwriting-installer-0.5.0` are non-pre-releases;
  - `passport-channel` / `handwriting-channel` hold `latest.json` + `.sig`;
  - `latest.json` verifies with the committed public key (a local one-liner using `updater.verify_signature`).
- [ ] The owner installs both 0.5.0 installers manually on the father's PC.
- [ ] **Acceptance:**
  1. Bump to 0.5.1 with a one-line CHANGES entry; the owner builds both.
  2. On the father's PC, click «Перевірити оновлення» in each program.
  3. Expect: «Звірка» downloads about 110 MB; «Рукопис» downloads the program-only installer
     (about 200 MB, not 3 GB). Each closes, installs and reopens showing «Версія 0.5.1».
  4. A second click says «У вас найновіша версія (0.5.1).»
