# Update button for «Звірка» and «Рукопис» — design

Status: draft for the owner's approval (2026-12-17).

## Why

The owner's father uses both programs on one Windows PC. Today every new version means the owner
downloads an installer (for «Рукопис» two 2 GB/1 GB parts that must be joined), copies it to the
father's PC, and the father runs it. The owner wants a button inside each program that fetches and
installs the newest version by itself.

## Goals

- A button **«Перевірити оновлення»** in both programs. One click: check, show what is new, and on
  "Так" download, verify, install and reopen the program.
- **Only this button may use the internet.** Everything else stays offline, as today: OCR, DS-160
  checks, the AI model, the self-test.
- **Free**: no paid hosting, no paid certificates, no paid services.
- «Рукопис» program updates download about **200 MB**, not 3 GB. The 3 GB installer is downloaded
  only when the AI model itself changes (approach B, chosen by the owner).
- An update can never install something the owner's build did not produce (signature check).

## Non-goals

- No automatic or background checks, no "update available" nag at startup, no telemetry.
- No delta or patch updates (byte-level diffs). Approach C was rejected.
- No code-signing certificate. The "Windows protected your PC" warning on a *manual* first
  install stays.
- No update of the father's Windows, Python or anything outside the two programs.
- Each program updates only itself; the button in «Звірка» never touches «Рукопис».

## Anti-goals (would be a failure even if it works)

- Any network access outside the button's own code path, or the button's code being loaded
  during a check or a recognition.
- Any client data (images, recognized text, DS-160 values, file names) leaving the PC.
- An update that leaves the program broken with no way back except a manual reinstall in the
  common case of a failed download (a failed download must change nothing).
- Shipping any token or secret inside the programs.

## Constraints

- The repo `vadimkalaida/zvirka` is **public** (made public by the owner's decision on
  2026-12-17, after a history scan found no client data). Installers, update manifests and the
  source all live in this one repo; there is no separate releases repo.
- GitHub release files must be under 2 GiB, so the «Рукопис» full installer stays split into
  parts (as `scripts/publish_release.sh` already does).
- Both installers are per-user (`PrivilegesRequired=lowest`, `{localappdata}\Programs\…`): a
  silent install needs no administrator prompt.
- The installers already upgrade in place (fixed AppId; `[InstallDelete] {app}\_internal`).
- Windows, 16 GB RAM, 4 cores, no GPU; the connection may be slow or drop (a GOAWAY drop was seen
  on 2026-12-15 while downloading the 3 GB parts).
- Network code uses the Python standard library (`urllib.request`, HTTPS); no `requests` or
  `httpx`. The existing privacy tests forbid those libraries.

## Approaches considered

- **A. Always download the full installer.** Simplest. «Рукопис» would download 3 GB for every
  change.
- **B. Full installer for «Звірка»; for «Рукопис» a small program-only installer, and the full
  one only when the AI model changes.** **Chosen by the owner.** It costs a second installer
  recipe and moving the model out of `_internal`.
- **C. A ready-made patch framework (only changed bytes).** Smallest downloads, but an outside
  dependency, a more complex release process and more failure points for one user on one PC.
  Rejected.

## Design

### 1. Where updates live

- **Repository.** The public repo `vadimkalaida/zvirka` itself.
- **Versioned releases.** Each build publishes a regular, non-pre-release release there: tags
  `passport-installer-<version>` and `handwriting-installer-<version>`. These are the tag names
  in use today; they must not match the workflows' own `passport-v*` / `handwriting-v*`
  triggers.
- **Manifest.** Each program has a fixed release, `passport-channel` and `handwriting-channel`,
  that holds two files, overwritten on each build:
  - `latest.json`: the manifest.
  - `latest.json.sig`: its signature.
- **Fixed URLs.** The button reads exactly these two URLs:
  ```
  https://github.com/vadimkalaida/zvirka/releases/download/<program>-channel/latest.json
  https://github.com/vadimkalaida/zvirka/releases/download/<program>-channel/latest.json.sig
  ```
  No GitHub API call, so no rate limit to worry about.
- **Publishing.** The workflows' own `GITHUB_TOKEN` (`contents: write`, as today). No personal
  access token is needed.
- **Channel tags.** `passport-channel` and `handwriting-channel` must not match any workflow
  trigger either.

### 2. Manifest format

```json
{
  "program": "rukopys",
  "version": "0.5.0",
  "built_from": "<git sha>",
  "notes": "Що нового: …",
  "model_id": "66358cb18bb6",
  "full":   {"parts": [{"url": "…part-00", "size": 1992294400}, {"url": "…part-01", "size": 1089050518}],
             "sha256": "<sha256 of the joined exe>", "size": 3081344918},
  "update": {"parts": [{"url": "…rukopys-update-0.5.0.exe", "size": 210000000}],
             "sha256": "…", "size": 210000000}
}
```

- **«Звірка»** has `full` only, and no `model_id`.
- **«Рукопис»** has both `full` and `update`.
- **`model_id`.** The first 12 hex characters of the SHA-256 of the model files' SHA-256 values
  from `packages/handwriting/packaging/vlm_assets.json`, joined in file order. It is baked into
  the app at build time; the builder chooses how.
- **`notes`.** A short Ukrainian "what's new" text that the dialog shows. Each program gets a
  small `CHANGES_uk.txt` the owner can edit; the workflow takes its top entry.

### 3. Signing (free)

- **Key pair.** One Ed25519 key pair. Claude generates it locally once:
  - The **private key** goes straight into the secret `UPDATE_SIGNING_KEY` with `gh secret set`.
    It is never written into the repo or kept on disk after that.
  - The **public key** is committed in `packages/core` and baked into both apps.
- **Signing.** The workflow signs `latest.json`. The manifest holds the SHA-256 of every
  installer, so the signature covers the installers.
- **Checking.** The app checks the signature first, then each downloaded file's SHA-256 against
  the signed manifest. Any mismatch means: discard the file, show an error, change nothing.
- **Library.** Verification uses the `cryptography` package, imported only inside the updater.
  The builder may choose PyNaCl instead if it is smaller in the PyInstaller bundle.
- **Key loss.** If the private key is ever lost or leaked, make a new key. The apps with the old
  public key can't verify new updates, so that costs one manual reinstall.

### 4. «Рукопис»: two installers

- **Move the model out of `_internal`.** It goes from `{app}\_internal\rukopys\vlm\models\` to
  **`{app}\models\`**. The program-only installer's `[InstallDelete] {app}\_internal` no longer
  touches it. The llama.cpp runtime (`bin`) stays in `_internal`: it is part of the program and
  small.
- **Code changes for the move.** `rukopys.spec` stops bundling the `.gguf` files into
  `_internal`; the installer copies them into `{app}\models`. `vlm.locate()` must change too:
  today it needs the model and `bin\llama-mtmd-cli.exe` in the **same** candidate folder.
  It will look up the model and the runtime separately:
  - the model in `Path(sys.executable).parent / "models"` (frozen), then the existing places;
  - the runtime in `_internal\rukopys\vlm\bin`, as now.
- **Full installer** (`rukopys-setup-<ver>.exe`, about 3 GB, split into parts as today):
  - installs everything;
  - first deletes `{app}\models` (`[InstallDelete]`), so an old model never stays next to a new
    one.
- **Program-only installer** (`rukopys-update-<ver>.exe`, about 200 MB):
  - same AppId, everything except `*.gguf`;
  - the full installer writes `{app}\models\model_id.txt`.
- **Which one the button picks.** The **app itself** decides, before it closes. It reads
  `{app}\models\model_id.txt` and checks that both `.gguf` files are there.
  - The installed `model_id` equals the manifest's `model_id`, and the program-only installer is
    present: download `update`.
  - Otherwise: download `full`, joining the parts after download.
- **Safety net in the program-only installer.** It repeats the same check in `InitializeSetup`,
  *before* it deletes or copies anything. If the check fails, it reopens the installed (old)
  program and exits without changing anything. Then the next click on the button picks `full`,
  because the app's own check now fails too.
- **No cancel half-way.** The button runs the installer with `/NOCANCEL`. A silent install can't
  be cancelled after `[InstallDelete]` has already removed `_internal`.
- **A crash during the install itself** (power cut, disk full) is accepted as "reinstall
  manually". It is rare, and recovering automatically would need a helper process that watches
  the installer. Owner may overrule.
- **Recipe.** The builder may make the two installers from one `.iss` with a preprocessor switch
  or from two files.

### 5. The button and the dialog (shared, in `packages/core`)

**Where.** A line at the bottom of `ToolWindow`, next to the existing privacy note, so both
programs get it from the shared code. My call; the owner may move it.

```
🔒 Працює без інтернету. Дані нікуди не надсилаються.      Версія 0.5.0 · [Перевірити оновлення]
```

The privacy note gets one change: **«…Інтернет потрібен лише для кнопки оновлення.»** It stays
true and doesn't surprise him.

**Flow** (all network work in a background thread; the window stays responsive):

1. **Check.** Fetch `latest.json` and `.sig`, with a 15 s timeout.
   - No internet: «Немає з'єднання з інтернетом. Спробуйте пізніше.» Nothing changes.
   - Bad signature: «Оновлення не пройшло перевірку безпеки.» Nothing changes.
   - Not newer: «У вас найновіша версія (0.5.0).»
2. **Offer.** «Є нова версія 0.5.1 (зараз 0.5.0). Що нового: … Завантажити (≈210 МБ)?»
   [Оновити] [Пізніше].
3. **Download** with a progress bar and a [Скасувати] button.
   - Each part resumes after a dropped connection (HTTP `Range`), up to 10 attempts per part,
     as in the 2026-12-15 manual fix.
   - Files go to `%TEMP%\zvirka-update\<program>\`. The downloader may write only there.
4. **Verify** the SHA-256 against the signed manifest (after joining parts).
5. **Install.**
   - Start the installer detached with `/SILENT /SUPPRESSMSGBOXES /NORESTART /NOCANCEL
     /CLOSEAPPLICATIONS`,
     then close the program. `/SILENT` shows Inno's small progress window, so the father sees
     something happening; `/VERYSILENT` would show nothing.
   - The installer reopens the program at the end: a `[Run]` entry for silent mode replaces
     today's `skipifsilent`.
6. **Clean up.** On the next start the program deletes `%TEMP%\zvirka-update\<program>\`.

**Refusals.** The button is disabled while a check or a recognition is running. A recognition is
never interrupted by an update.

### 6. Keeping everything else offline

- **Module.** All network code lives in one module, `zvirka_core.updater`, imported only by the
  button's click handler (a lazy import).
- **Allowed hosts.** The module's single download function refuses any host other than
  `github.com` and the GitHub release download hosts that the release URLs redirect to (the
  builder confirms the exact host names). It refuses anything not HTTPS.
- **New privacy tests** (in core and in both programs):
  - after a full check or recognition, `zvirka_core.updater` is not in `sys.modules`;
  - the existing "network blocked" tests still pass;
  - the updater refuses a non-GitHub URL and a non-HTTPS URL;
  - a test with a local fake server serves a manifest with a bad signature, a file with a wrong
    SHA-256 and a dropped connection mid-file. It checks that nothing is installed and that the
    download resumes;
  - the existing "writes no files" and "no client data in logs" tests stay unchanged.
- **Logging.** The updater logs only versions, sizes and outcomes; no paths with user names.

### 7. Build and release workflow changes

- **Both workflows.** After the build, `scripts/publish_release.sh` publishes the versioned
  release in this repo, as today. It then writes, signs and uploads `latest.json` and `.sig` to
  the `<program>-channel` release.
- **Releases are no longer pre-releases.** The channel release is what the apps read.
- **«Рукопис» builds** produce both installers. The program-only one has its own smoke check: it
  installs over a full install on the runner, runs `rukopys-cli --self-test`, and finds the model
  in `{app}\models`.
- **Version bump.** The workflow refuses to publish if `latest.json` on the channel already has
  the same or a higher version. A rebuild of the same version then can't silently replace what
  the father already has. Rebuilding the same version stays possible with a manual input flag.
- **Tests stay first.** Tests and the built-app self-test still run before anything is published.

### 8. Rollout

- **Versions.** 0.4.0 (now on the father's PC) has no button. The next version (0.5.0) of each
  program must be installed **manually once**. From then on the button works.
- **«Рукопис» 0.5.0** is a full install anyway, because the model moves to `{app}\models`.

## Decided by the owner

- Approach B (chosen 2026-12-17).
- One public repo: `vadimkalaida/zvirka` was made public on 2026-12-17 instead of a separate
  releases repo. The owner is fine with the code, the history and the commit author email
  being public.
- Only the button uses the internet; free.
- No code hardening (e.g. Nuitka) is needed: anyone may read and use the code (2026-12-17).

## My calls (owner may correct)

- **URLs:** the fixed `<program>-channel` manifest URLs.
- **Signing:** Ed25519 with `cryptography`.
- **UI:** the button's place at the bottom line, the wording, and the extra sentence in the
  privacy note.
- **Installer:** `/SILENT` (a visible progress window) rather than `/VERYSILENT`.
- **Release safety:**
  - no pre-releases anymore;
  - the publish step refuses a same-or-lower version unless forced.
- **«Що нового»:** the text comes from a `CHANGES_uk.txt` per program.

## Left to the builder

- **Model ID:** how to bake `model_id` and the public key into the app (generated module vs.
  bundled data file).
- **Installer recipe:** one `.iss` with a switch, or two files.
- **Download hosts:** the exact redirect host names for release downloads.
- **Tests:** the fake-server test setup.
- **Strings:** the exact Ukrainian text of the messages, in the existing `strings_uk.py` style.
