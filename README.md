# Звірка і Рукопис — офлайн-помічники для оформлення віз

Two separate offline Windows programs that share one codebase:

| Program | What it does | Package | Read more |
|---|---|---|---|
| **«Звірка»** | compares DS-160 data (screenshots or copied text) with a passport / ID photo and shows mismatches | `packages/passport` (import `passcheck`) | [packages/passport/README.md](packages/passport/README.md) |
| **«Рукопис»** | turns photos of handwritten pages into editable text (.docx / .txt), with an optional local AI model | `packages/handwriting` (import `rukopys`) | [packages/handwriting/README.md](packages/handwriting/README.md) |
| shared code | OCR engine and models, image and text helpers, places gazetteer, the shared window and drop zone | `packages/core` (import `zvirka_core`) | this file |

Neither program ever uses the network. Client data is never sent anywhere or saved.

Each program has its own version, build workflow, installer and GitHub release, so one can be
released without the other. «Звірка» carries no AI model: its installer is small and builds quickly.

- Split design: `docs/superpowers/specs/2026-12-11-split-into-two-programs-design.md`
- Original requirements: `docs/brainstorms/2026-11-30-passport-ds160-checker-requirements.md`

## Developer setup (macOS)

```bash
uv sync --all-packages           # one .venv with all three packages (uv workspace)
uv run pytest                    # every package's tests
uv run python -m passcheck       # «Звірка» GUI
uv run python -m rukopys         # «Рукопис» GUI
```

Per-program commands are in each program's README.

## Working on both programs at once (two Claude sessions)

Each session works in its own folder (a git worktree of this repository) and on its own branch:

- **This folder** — «Звірка» (`packages/passport`).
- **`../application-handwriting`** — «Рукопис» (`packages/handwriting`). Created with
  `git worktree add ../application-handwriting -b handwriting`; run `uv sync --all-packages`
  there once.

Each session commits on its own branch and merges into `main` when done.

Rule for tests before a commit:

- A change under **`packages/core/`** affects both programs: run **`uv run pytest`** (everything).
- Otherwise run the shared tests plus the program's own:
  `uv run pytest packages/core/tests packages/passport/tests` or
  `uv run pytest packages/core/tests packages/handwriting/tests`.

## Private samples policy

Real client screenshots and passports go **only** in `samples/private/` (gitignored). Never commit
them, paste them into issues, or upload them anywhere. Committed fixtures in
`packages/*/tests/fixtures/` are synthetic or public-domain specimens with fictional people only.

## OCR engine (spike result, 2026-11-30)

Bundled PaddleOCR **PP-OCRv5 mobile** models, official PaddlePaddle ONNX exports, run directly on
ONNX Runtime (CPU) by `packages/core/src/zvirka_core/ocr/engine.py`. No OCR library that could
download models at runtime is used. Provenance and SHA-256 checksums:
`packages/core/src/zvirka_core/ocr/models/MANIFEST.txt`.

Spike (`packages/passport/scripts/spike_ocr.py`, Apple M2 Pro):

| Input | Result | Time |
|---|---|---|
| 2 real DS-160 review-page screenshots | every label and value correct, incl. Cyrillic native name | ~1 s each |
| Public-domain Ukrainian passport specimen (original + tilt, blur, JPEG-35, glare, perspective, half-res) | both MRZ lines exact in **all 7 variants** with the East Slavic recognizer; dates and authority read in all variants | 0.6–1.0 s each |

Decisions from the spike:

- **East Slavic recognizer (`eslav`) is primary everywhere, including the MRZ.** The English
  recognizer misread `MARIANA` as `MARZANA` on the specimen MRZ; it is kept only as a fallback
  when MRZ check digits fail.
- **Cyrillic text on mixed-script lines is the weak spot**: Latin homoglyphs (`TKAЧЕНКО`),
  occasional real misreads (`МАР'ЯНА` → `MAP'AHA`, `Ч` → `4`). Mitigation: homoglyph folding plus a
  transliteration cross-check against the check-digit-protected MRZ name; if they disagree the field
  is shown as "check by eye", never as a mismatch.
- Dates on the data page are taken from the Latin month after the slash (`25 BEP/SEP 13`).
- Gate: **passed**. Tesseract fallback not needed.

## Data sources and licences (shared code)

- **OCR models:** PaddleOCR PP-OCRv5 (Apache-2.0), official PaddlePaddle ONNX exports — see
  `packages/core/src/zvirka_core/ocr/models/MANIFEST.txt`.
- **Ukrainian places gazetteer** (`packages/core/src/zvirka_core/data/places_ua.tsv.gz`, the
  place-of-birth check and the oblast-name fix): built by `packages/core/scripts/build_places.py`
  from the КАТОТТГ codifier as published in
  [mykhailoklimnyk/ua-administrative-codes](https://github.com/mykhailoklimnyk/ua-administrative-codes)
  release 0.1.0, licensed **CC BY 4.0**. Region names and the city-rename table are hand-written
  in `packages/core/src/zvirka_core/places.py`.
- **App icons:** drawn by `packages/core/scripts/make_icon.py`.

## Releases and updates

Both workflows are started by hand (Actions tab → Run workflow, or
`gh workflow run build-passport.yml --ref main` / `gh workflow run build-handwriting.yml --ref main`)
or by pushing a `passport-v*` / `handwriting-v*` tag. Each (`scripts/publish_release.py`):

1. refuses a version that is not newer than the published one (tick **force** when starting the
   workflow to republish the same version);
2. publishes release `passport-installer-<version>` / `handwriting-installer-<version>` with a
   SHA-256. An installer that fits in one release file (≤ 1900 MiB, like «Звірка») is the `.exe`
   itself; a bigger one («Рукопис» with its AI model) is split into parts under GitHub's 2 GiB
   per-file limit. «Рукопис» also gets a small program-only installer, `rukopys-update-<version>.exe`;
3. signs a manifest (`latest.json` + `latest.json.sig`, Ed25519) and uploads it to the fixed release
   `passport-channel` / `handwriting-channel`.

**The «Перевірити оновлення» button** in each program reads that manifest (the only network
access either program has; it loads only when the button is clicked), checks the signature
against the public key in `packages/core/src/zvirka_core/data/update_public_key.txt`, downloads
the installer, verifies its SHA-256 and runs it silently. «Рукопис» downloads the small installer
(~200 MB) when the installed AI model (`models/model_id.txt`) is the one the new version needs,
and the full ~3 GB one otherwise. The private signing key exists only as the GitHub secret
`UPDATE_SIGNING_KEY`; if it is lost, make a new one (`publish_release.py make-key`) — programs
with the old public key then need one manual reinstall.

To ship an update: bump the version (`pyproject.toml`, `__init__.py`, `installer.iss`), add a
`## <version>` entry at the top of the program's `CHANGES_uk.txt` (its text is what the update
dialog shows), push, and start the build. Version 0.5.0 is the first with the button; 0.4.x must be
installed by hand once. Release files don't count toward the Actions storage quota. The old
combined program's releases (`installer-0.3.x`) and the 0.4.0 pre-releases are kept.
