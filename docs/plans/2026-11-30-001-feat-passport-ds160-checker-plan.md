---
title: "feat: Offline passport ↔ DS-160 checker (v1)"
type: feat
status: completed
date: 2026-11-30
origin: docs/brainstorms/2026-11-30-passport-ds160-checker-requirements.md
---

# feat: Offline passport ↔ DS-160 checker (v1)

## Summary

Build a Python + Qt (PySide6) desktop app whose OCR runs entirely on bundled PaddleOCR PP-OCRv5 ONNX models (East Slavic recognizer for Ukrainian+English, plus an English/Latin recognizer for the MRZ if the spike shows it reads better), so Windows and macOS behave identically. All decision logic — DS-160 field extraction, MRZ parsing with check digits, Ukrainian passport data-page reading, format normalization, and match / mismatch / check-by-eye comparison — is a UI-free core package with its own tests. Work starts with an OCR validation spike on the real sample screenshots and a passport specimen, gated before feature code is built.

---

## Problem Frame

The father checks DS-160 identity data against client passports by sending screenshots and passport photos to Gemini, which uploads client data to the internet. He needs the same check fully offline on his Windows PC (16 GB RAM, 4-core CPU, no GPU). See origin for the full narrative.

---

## Requirements

Carried from origin (see origin: docs/brainstorms/2026-11-30-passport-ds160-checker-requirements.md).

**Inputs**
- R1. Accept DS-160 review-page screenshots (one or more).
- R2. Accept plain text copied from the DS-160 review page as an alternative.
- R3. Accept one passport/ID image per check (scan, phone photo, screenshot; tolerate mild tilt, uneven light, some glare).
- R4. Every image input via clipboard paste, drag-and-drop, or file picker.

**Fields checked**
- R5. Ukrainian international passports: surname, given name(s), native-alphabet (Cyrillic) full name, sex, date of birth, nationality, passport number, issuance date, expiration date, issuing authority code; place of birth best-effort. Plan adds issuing country (MRZ-covered, already a DS-160 field).
- R6. Other countries' passports/IDs: MRZ-covered fields only; others marked check-by-eye.
- R7. Support TD3 (2-line passport) and TD1 (3-line ID card) MRZ.
- R8. DS-160 fields the passport can't confirm are not compared or shown.

**Comparison rules**
- R9. Same information in different formats counts as a match (dates, `SURNAME, GIVEN`, country names vs codes, `FEMALE`/`F`).
- R10. Any differing letter or digit in names, numbers, or dates is a mismatch — no fuzzy forgiveness.
- R11. MRZ check digits detect reading errors; a field with a failed check digit is never a match.
- R12. Never show match unless confident in both values; otherwise check-by-eye.

**Results**
- R13. Table: one row per field, DS-160 value, passport value, status; mismatch/check rows prominent; overall verdict at a glance.
- R14. Unreadable passport → clear "try a sharper photo" message, no table.
- R15. A check completes in seconds on the father's PC.

**Privacy, platform, delivery**
- R16. No network calls at all; data never leaves the computer.
- R17. No history, no saved images, no logs containing client data.
- R18. Ukrainian UI.
- R19. Same behavior on Windows (target) and macOS (dev testing).
- R20. Normal installer; nothing to download after install.

**Origin actors:** A1 (visa assistant — the father, runs checks), A2 (developer — builds/tests on Mac, ships Windows installer)
**Origin flows:** F1 (check a client's DS-160 against their passport)
**Origin acceptance examples:** AE1 (covers R9), AE2 (R10, R13), AE3 (R11, R12), AE4 (R6, R7), AE5 (R14), AE6 (R2), AE7 (R16)

---

## Scope Boundaries

- Handwriting photo → .docx/.txt (deferred to v2 per origin). v1 keeps the OCR engine wrapper generic enough that a v2 recognizer can plug in, but builds nothing for it.
- Comparing handwriting against the Word questionnaire; DS-160 fields the passport can't confirm; DS-160 auto-fill or transliteration; translation work; cloud fallback, accounts, sync, telemetry; client history; mobile apps (all per origin).
- Automatic classification of a pasted image as "DS-160" vs "passport" — paste goes to the last-selected zone instead.
- Detailed data-page (VIZ) reading for non-Ukrainian documents beyond the MRZ.

### Deferred to Follow-Up Work

- Windows code signing certificate (removes the SmartScreen "unknown publisher" prompt): only if the one-time "More info → Run anyway" proves confusing for A1.
- Signed/notarized macOS app bundle: not needed while macOS is only a dev-testing target.
- Cropped passport snippets beside each check-by-eye row (origin deferred question): revisit after A1 uses v1; the full passport image is shown beside the results in v1 instead.

---

## Context & Research

### Relevant Code and Patterns

- Greenfield: the repo contains only `docs/brainstorms/2026-11-30-passport-ds160-checker-requirements.md`. No existing code, conventions, `AGENTS.md`, `CLAUDE.md`, `STRATEGY.md`, or `docs/solutions/`.
- Real sample inputs observed during brainstorming: two DS-160 review-page screenshots (personal-info page and passport-info page) and two of A1's filled Word questionnaires in the parent folder. These contain real client data and must stay out of the repo (see U1 and Risks).

### Observed DS-160 review-page shape (from the sample screenshots)

- Two-column table: grey label text on the left ("Name Provided:", "Full Name in Native Alphabet:", "Sex:", "Date of Birth:", "Country/Region of Birth:", "Country/Region of Origin (Nationality):", "Passport/Travel Document Number:", "Country/Authority that Issued Passport/Travel Document:", "City where issued:", "Issuance Date:", "Expiration Date:", …), black uppercase values on the right.
- Labels and values can wrap onto multiple lines (e.g., place of birth value wraps; long question labels wrap to 3–4 lines).
- Formats: name `SURNAME, GIVEN`; native name `SURNAME GIVEN` in Cyrillic; dates `DD MONTHNAME YYYY` (full English month); sex `FEMALE`/`MALE`; countries as English names (`UKRAINE`); "City where issued" holds A1's 4-digit authority code.

### Domain facts used by the plan

- ICAO 9303 MRZ: TD3 = 2×44 chars (passports), TD1 = 3×30 chars (ID cards). Fields: document type, issuing state (alpha-3), name (`SURNAME<<GIVEN<NAMES`), document number + check digit, nationality, birth date YYMMDD + check digit, sex, expiry YYMMDD + check digit, optional data, composite check digit. Check digit = weighted (7,3,1) mod 10 with `<`=0, A–Z=10–35. ICAO's public specimen MRZs (the "UTO / ERIKSSON ANNA MARIA" examples) are safe test vectors.
- Ukrainian international passport data page: bilingual labels (`Прізвище/Surname`, `Дата видачі/Date of issue`, `Орган, що видав/Authority`, …), Cyrillic name printed above Latin name, dates as `DD МІС/MON YY` with Ukrainian month abbreviations (СІЧ/JAN, ЛЮТ/FEB, БЕР/MAR, КВІ/APR, ТРА/MAY, ЧЕР/JUN, ЛИП/JUL, СЕР/AUG, ВЕР/SEP, ЖОВ/OCT, ЛИС/NOV, ГРУ/DEC), authority as a 4-digit code, place of birth usually as region + country code (e.g., `<REGION> ОБЛ./UKR`), not city. Adult passports are valid exactly 10 years from issue — the sample DS-160 shows issue `13 MARCH 2026`, expiry `13 MARCH 2036` — usable as a consistency signal, never to invent a value.
- Ukrainian text contains apostrophes in several Unicode forms (U+0027, U+2019, U+02BC); Cyrillic and Latin share homoglyphs (А/A, В/B, Е/E, К/K, М/M, Н/H, О/O, Р/P, С/C, Т/T, Х/X, І/I) that OCR may mix within one word.

### External References

- PaddleOCR PP-OCRv5 multilingual recognizers — `eslav_PP-OCRv5_mobile_rec` covers Russian, Belarusian, Ukrainian, English; reported accuracy ~82–86% on mixed benchmarks: https://paddlepaddle.github.io/PaddleOCR/main/en/version3.x/algorithm/PP-OCRv5/PP-OCRv5_multi_languages.html
- Community ONNX conversions incl. eslav recognizer + dictionary, with RapidOCR custom-model usage: https://huggingface.co/monkt/paddleocr-onnx , https://huggingface.co/snowfluke/ppu-paddle-ocr-models
- ICAO Doc 9303 Part 3/4/5 (MRZ structure, check digits, TD1/TD3).

---

## Key Technical Decisions

- **Python 3.12 + PySide6 (Qt) desktop app**: strongest offline image/OCR ecosystem (OpenCV, ONNX Runtime, RapidOCR) with first-class Windows and macOS support; Qt gives native clipboard-image paste and drag-and-drop. Electron/Tauri rejected — weak image processing and OCR would need WASM ports.
- **One bundled OCR engine on both OSes (PaddleOCR PP-OCRv5 via ONNX Runtime)**, not Apple Vision / Windows.Media.Ocr: platform OCR would make Mac test results unrepresentative of the father's Windows behavior (R19). Models ship inside the app with explicit local paths so nothing downloads at runtime (R16, R20).
- **Two recognizers, chosen by the spike**: East Slavic recognizer for Ukrainian/English text everywhere; the Latin/English recognizer additionally for the MRZ band if it reads OCR-B `<` fillers better. Tesseract (`ukr`+`eng`+an MRZ traineddata) is the fallback engine if the spike fails.
- **Own MRZ parser** (no MRZ library): it is small and spec-defined, and we need control over per-field check status and character-class confusion repair (O↔0, I↔1, B↔8, S↔5, Z↔2 based on whether a position must be a digit or a letter) before validating check digits.
- **Rule-based, UI-free core with a typed result model**: every field produces a result with field id, Ukrainian label, DS-160 value, passport value, status (match / mismatch / check), and a short Ukrainian reason. Status rules are explicit and testable; the UI only renders.
- **Source-of-truth per field**: Latin names, document number, nationality, issuing country, birth date, sex, expiry come from the MRZ (check-digit protected); Cyrillic name, issue date, authority code, place of birth come from the Ukrainian data page (no check digits → stricter confidence thresholds, more likely check-by-eye).
- **Comparison normalizes formats, never content**: dates compare as calendar dates; names compare after case/whitespace/apostrophe/homoglyph folding and MRZ-filler conversion; countries compare via ISO alpha-3 ↔ English-name table (offline `pycountry` data plus a small override map for DS-160 spellings). After normalization, comparison is exact (R10).
- **Paste routing**: Ctrl/Cmd+V pastes into the last-clicked input zone, which is visibly highlighted; DS-160 zone accepts several images or a text tab.
- **No persistence by construction**: images live in memory only (clipboard → in-memory image → array), no temp files, logging at warning level with no field values, no crash reporting. A test blocks sockets during an end-to-end check to prove R16.
- **Packaging**: PyInstaller one-folder build (faster startup than one-file) wrapped by an Inno Setup installer on Windows, built on a Windows machine (GitHub Actions `windows-latest` once the project is in a GitHub repo, or the father's PC). macOS runs from source via `uv` for A2's testing. Unsigned in v1.
- **Test data policy**: committed fixtures are synthetic only (ICAO specimen MRZs, rendered DS-160-style images, typed text samples). Real client images live in a gitignored private folder; tests that need them skip when it's absent.

---

## Open Questions

### Resolved During Planning

- Which OCR engine and how it behaves cross-platform: PaddleOCR PP-OCRv5 ONNX models bundled, identical on both OSes; verified-in-spike before feature work (U1).
- Cross-platform stack and installer: Python + PySide6, PyInstaller + Inno Setup; unsigned v1 (SmartScreen accepted).
- Image cleanup scope: EXIF orientation, downscale large photos, rotation search only when no MRZ found, MRZ band crop + upscale; no heavy dewarping in v1.
- Snippets beside check-by-eye rows: deferred; full passport image shown beside results instead.
- DS-160 "National Identification Number": not compared (R8) — it may hold non-passport IDs (e.g., a foreign resident number).

### Deferred to Implementation

- Exact shape of text copied from the DS-160 review page in Chrome/Edge on Windows (tabs vs newlines between label and value): capture a redacted real sample during U4 and make it a fixture. Parser is designed label-dictionary-driven to tolerate either.
- Whether the East Slavic recognizer alone reads the MRZ reliably or the Latin recognizer is needed: decided by the U1 spike numbers.
- Confidence thresholds for data-page fields: tune against the spike and private samples; start conservative (favor check-by-eye).
- Older (pre-biometric) Ukrainian passport data-page layouts: handle if private samples include them; otherwise those fields fall to check-by-eye via the generic path.
- Whether ONNX Runtime + models load fast enough at startup on the father's PC to avoid a visible wait; the UI already loads the engine in the background (U7).

---

## Output Structure

    pyproject.toml
    README.md
    .gitignore                      # ignores samples/private/, build/, dist/
    src/passcheck/
      __init__.py
      __main__.py                   # GUI entry; dev CLI subcommands
      models.py                     # Ds160Record, PassportRecord, FieldResult, Verdict
      normalize.py                  # dates, names, sex, apostrophes, homoglyphs
      countries.py                  # alpha-3 <-> English names + DS-160 overrides
      imaging.py                    # load, EXIF, downscale, rotate, MRZ band crop
      ocr/
        engine.py                   # bundled-model OCR wrapper -> lines with boxes + confidence
        models/                     # bundled ONNX models + dictionaries
      ds160.py                      # extraction from OCR lines and from pasted text
      mrz.py                        # MRZ locate/repair/parse, TD1 + TD3, check digits
      passport_ua.py                # Ukrainian data-page reader
      passport.py                   # orchestrates MRZ + data page -> PassportRecord
      compare.py                    # per-field rules -> FieldResults + Verdict
      cli.py                        # dev CLI: check images, print table; --self-test
      strings_uk.py                 # all Ukrainian user-facing strings (field labels, reasons, UI text)
      ui/
        main_window.py
        input_zone.py               # paste/drop/file zone (images or text)
        results_view.py
        worker.py                   # background OCR + check
    tests/
      fixtures/                     # synthetic only
      test_normalize.py
      test_countries.py
      test_mrz.py
      test_ds160_text.py
      test_ds160_ocr.py
      test_passport_ua.py
      test_compare.py
      test_pipeline.py              # end-to-end on synthetic images, sockets blocked
      test_private_samples.py       # skips unless samples/private/ exists
    scripts/
      spike_ocr.py
    packaging/
      passcheck.spec
      installer.iss
    .github/workflows/build-windows.yml
    samples/private/                # gitignored, real images for local runs only

---

## High-Level Technical Design

> *This illustrates the intended approach and is directional guidance for review, not implementation specification. The implementing agent should treat it as context, not code to reproduce.*

```mermaid
flowchart LR
  subgraph Inputs
    S[DS-160 screenshots] 
    T[DS-160 pasted text]
    P[Passport / ID image]
  end
  S --> OCR1[OCR engine<br/>lines + boxes + confidence]
  OCR1 --> DX[DS-160 extractor<br/>label dictionary + row geometry]
  T --> DT[DS-160 text parser<br/>same label dictionary]
  DX --> DR[Ds160Record]
  DT --> DR
  P --> IMG[imaging: EXIF, downscale,<br/>rotation search]
  IMG --> MRZ[MRZ locate + repair + parse<br/>check digits]
  IMG --> OCR2[OCR engine] --> VIZ[Ukrainian data-page reader<br/>label anchors]
  MRZ --> PR[PassportRecord<br/>value + confidence per field]
  VIZ --> PR
  DR --> CMP[compare: normalize formats,<br/>exact compare, status rules]
  PR --> CMP
  CMP --> RES[FieldResults + Verdict]
  RES --> UI[Ukrainian results table]
```

Status decision per field (directional):

| DS-160 value | Passport value | Outcome |
|---|---|---|
| missing (field not found in any input) | any | check — "not found in DS-160" |
| present | unreadable, or MRZ check digit failed, or data-page confidence below threshold | check — "couldn't read reliably" |
| present | confident, equal after format normalization | match |
| present | confident, differs after normalization | mismatch |
| present | field not available for this document type (non-UA data-page field) | check — "verify by eye" |

Verdict: any mismatch → red "Є розбіжності"; else any check → amber "Перевірте вручну"; else green "Все збігається". Passport with neither a valid MRZ nor readable core data-page fields → error state (R14), no table.

---

## Implementation Units

### U1. Project scaffold and OCR validation spike

**Goal:** Stand up the Python project and prove, on representative images, that the bundled OCR reads DS-160 screenshots, Ukrainian passport data pages, and MRZ well enough — before building features.

**Requirements:** R15, R16, R19 (gate for R1, R3, R5)

**Dependencies:** None

**Files:**
- Create: `pyproject.toml`, `README.md`, `.gitignore`, `src/passcheck/__init__.py`, `src/passcheck/ocr/engine.py`, `src/passcheck/ocr/models/` (model files + dictionaries + a small manifest recording source URL and SHA-256 of each), `scripts/spike_ocr.py`
- Test: `tests/test_ocr_engine.py`

**Approach:**
- `uv`-managed project, Python 3.12, pytest, ruff. `.gitignore` excludes `samples/private/`.
- OCR wrapper returns, per image, a list of text lines with bounding box, text, and confidence — the only interface the rest of the core sees. It loads models from the bundled folder by explicit path and must never trigger a model download.
- Obtain the PP-OCRv5 detector, East Slavic recognizer (+ dictionary), and Latin/English recognizer as ONNX; record provenance and checksums in the manifest (third-party conversions — verify against official Paddle exports where possible, or convert official Paddle models with paddle2onnx).
- Spike script runs both recognizers over: the two DS-160 sample screenshots (copied into `samples/private/`), a Ukrainian passport specimen image, and any real passport photos A2 can get with permission; it prints recognized lines, per-line confidence, and timing.
- **Gate:** proceed only if DS-160 labels/values read essentially perfectly, MRZ lines read with ≤1–2 character errors per line on clean images, and Ukrainian data-page labels/values are mostly correct, with total time per image of a few seconds on a 4-core CPU. If not, evaluate Tesseract as the fallback and record the decision in the README.

**Patterns to follow:** None (greenfield).

**Test scenarios:**
- Happy path: OCR on a committed synthetic image containing the text "DATE OF BIRTH" and "ДАТА ВИДАЧІ" returns lines including both strings with confidence above a floor.
- Edge case: a blank white image returns an empty line list, not an error.
- Error path: a missing model file raises a clear startup error naming the missing file (no download attempt).
- Integration: the wrapper initializes and runs with sockets blocked (guards against runtime model downloads).

**Verification:**
- Spike output recorded in README (engine choice, MRZ recognizer choice, timings); gate decision explicit.

---

### U2. Domain model and normalization

**Goal:** Define the records/results types and the format-normalization rules that make "same info, different format" comparable while keeping real differences visible.

**Requirements:** R9, R10, R5

**Dependencies:** U1 (project only)

**Files:**
- Create: `src/passcheck/models.py`, `src/passcheck/normalize.py`, `src/passcheck/countries.py`
- Test: `tests/test_normalize.py`, `tests/test_countries.py`

**Approach:**
- Records hold, per field, the raw text, normalized value, source (MRZ / data page / DS-160 screenshot / DS-160 text), and confidence. Results hold field id, Ukrainian label, both display values, status, reason.
- Dates: parse DS-160 long form (`17 MAY 1988`), Ukrainian passport form (`17 ТРА/MAY 88`, either half alone), MRZ `YYMMDD`; resolve two-digit years with field-aware rules (birth: not in the future; expiry: 20xx; issue: not in the future and not before expiry − 10 years when expiry is known).
- Names: uppercase, trim, collapse whitespace, unify apostrophe variants, fold Cyrillic/Latin homoglyphs toward the expected script of the field; provide MRZ-form conversion (spaces/hyphens/apostrophes → `<`) for comparing DS-160 Latin names to MRZ names.
- Sex: `FEMALE`/`MALE`/`F`/`M`/`Ж`/`Ч` → canonical.
- Countries: ISO alpha-3 (incl. ICAO specials like `D` for Germany, `UTO` for tests) ↔ English names; DS-160 override map for spellings that differ from ISO.

**Patterns to follow:** None (greenfield).

**Test scenarios:**
- Happy path: `17 MAY 1988`, `17 ТРА/MAY 88`, and MRZ `880517` (birth) all normalize to the same date. Covers AE1.
- Happy path: `13 БЕР/MAR 26` as issue date with known expiry `13 MARCH 2036` resolves to 2026-03-13.
- Edge case: birth `YYMMDD` with YY greater than current two-digit year resolves to 19xx; expiry `YYMMDD` always resolves to 20xx.
- Edge case: Cyrillic surname OCR'd with Latin homoglyphs (e.g., Latin `O` and `A` inside a Cyrillic word) folds to the same value as the pure-Cyrillic DS-160 entry.
- Edge case: names with `ʼ`, `’`, and `'` normalize identically; double spaces and trailing commas removed.
- Edge case: hyphenated surname `KOVAL-SHEVCHENKO` converts to MRZ form `KOVAL<SHEVCHENKO`.
- Error path: `31 FEBRUARY 1990` and unparseable strings return "unparseable", not an exception or a guessed date.
- Happy path: `UKRAINE` ↔ `UKR`, `POLAND` ↔ `POL`, `GERMANY` ↔ `D`.
- Error path: unknown country name returns "unknown", which comparison will treat as check-by-eye.

**Verification:**
- All normalization behaviors above pass; no normalization ever changes a letter or digit's identity beyond the documented folds.

---

### U3. Passport image preparation and MRZ reader

**Goal:** From a passport/ID image, locate and read the MRZ (TD3 or TD1), repair common OCR confusions by position type, validate all check digits, and return MRZ-sourced fields with per-field confidence.

**Requirements:** R3, R6, R7, R11, R12, R14 (MRZ part), R15

**Dependencies:** U1, U2

**Files:**
- Create: `src/passcheck/imaging.py`, `src/passcheck/mrz.py`
- Test: `tests/test_mrz.py`, `tests/fixtures/` (synthetic MRZ images rendered from ICAO specimen strings, plus rotated/noisy variants)

**Approach:**
- Imaging: apply EXIF orientation, downscale very large photos to a working size, keep originals in memory only. If no MRZ is found at 0°, retry at 180°, 90°, 270°.
- MRZ location: from OCR lines, select candidate lines dominated by `[A-Z0-9<]` and of near-MRZ length clustered at the bottom of the document; if candidates are weak, crop the lower band, upscale, and re-OCR with the MRZ recognizer.
- Repair: pad/trim to exact line length, then for each position apply digit-vs-letter repair according to the field definition (numeric positions map O→0, I→1, B→8, S→5, Z→2, etc.; alpha positions map the reverse). Never repair in a way that is then not confirmed by a check digit — if a repaired field still fails its check digit, its confidence is "failed".
- Parse TD3 and TD1 into fields; names split on `<<`; flag a name as possibly truncated when the name field is filled to the end.
- Composite check digit failing while individual digits pass lowers confidence of all fields to "uncertain".

**Patterns to follow:** ICAO 9303 field tables.

**Test scenarios:**
- Happy path: ICAO TD3 specimen lines parse to surname `ERIKSSON`, given `ANNA MARIA`, number `L898902C3`, nationality `UTO`, birth 1974-08-12, sex F, expiry 2012-04-15; all check digits valid.
- Happy path: ICAO TD1 specimen (3 lines) parses with document number `D23145890` and valid check digits. Covers AE4 (MRZ part).
- Edge case: OCR returns `O` instead of `0` in the birth-date field → repaired, check digit passes, confidence high.
- Error path: a digit in the document number substituted so the check digit fails → document number confidence "failed" (comparison must not yield match). Covers AE3.
- Edge case: name field filled to line end → truncation flag set.
- Edge case: synthetic passport image rotated 180° → MRZ found after rotation search.
- Error path: image with no MRZ (e.g., blank or a DS-160 screenshot) → "no MRZ found", no exception.
- Integration: rendered synthetic TD3 passport image → full image→fields path produces the specimen values.

**Verification:**
- Specimen-based tests pass; a failed check digit never produces a high-confidence field.

---

### U4. DS-160 extraction (screenshots and pasted text)

**Goal:** Turn one or more DS-160 review-page screenshots, or pasted review-page text, into a single DS-160 record of the fields the passport can confirm.

**Requirements:** R1, R2, R8

**Dependencies:** U1, U2

**Files:**
- Create: `src/passcheck/ds160.py`
- Test: `tests/test_ds160_ocr.py`, `tests/test_ds160_text.py`, `tests/fixtures/` (synthetic DS-160-style rendered screenshots with fictional data; typed pasted-text samples)

**Approach:**
- One label dictionary maps DS-160 review-page labels (English, as seen on the sample screenshots) to field ids: name provided, full name in native alphabet, sex, date of birth, country/region of birth (place of birth), nationality, passport/travel document number, country/authority that issued, city where issued (authority code), issuance date, expiration date. Labels for non-compared fields (marital status, national ID, SSN, etc.) are recognized only so their values aren't mistaken for neighbors, then dropped (R8).
- Screenshots: identify label lines in the left column by fuzzy match against the dictionary (allowing multi-line labels to be joined); a field's value is the right-column text vertically between its label's top and the next label's top, joined across wrapped lines.
- Pasted text: walk lines, match labels (with or without trailing colon, tab- or newline-separated values), take the following value text up to the next known label.
- Merge multiple screenshots/text into one record; if the same field appears with different values across inputs, mark it conflicting (comparison → check).
- `Name Provided` splits on the first comma into surname and given names.

**Patterns to follow:** Observed DS-160 review-page shape (Context & Research).

**Test scenarios:**
- Happy path: synthetic personal-info screenshot (fictional `IVANENKO, OLENA`, `ІВАНЕНКО ОЛЕНА`, `FEMALE`, `05 APRIL 1988`, `UKRAINE`) extracts all compared fields exactly.
- Happy path: synthetic passport-info screenshot extracts document number, issuing country, authority code (`City where issued` = 4 digits), issuance and expiration dates.
- Happy path: two screenshots merged produce one complete record.
- Edge case: value wrapped onto two lines (place of birth) is joined with a single space.
- Edge case: long multi-line label ("Do you hold or have you held any nationality…") does not swallow or shift adjacent values.
- Edge case: pasted text with tab separators and pasted text with label and value on separate lines yield the same record. Covers AE6.
- Edge case: same field with different values in two inputs → conflict flagged.
- Error path: an image with no DS-160 labels (e.g., a passport photo in the wrong zone) → "no DS-160 fields found", no exception.
- Integration: screenshot path and text path on equivalent content produce identical records. Covers AE6.

**Verification:**
- Both sample screenshots in `samples/private/` extract correctly in a local run (not committed); synthetic fixtures pass in CI.

---

### U5. Ukrainian passport data-page reader and passport assembly

**Goal:** Read the fields that only the printed data page carries on Ukrainian passports (Cyrillic name, issue date, authority code, place of birth), and assemble MRZ + data-page results into one passport record with per-field confidence and a readability verdict.

**Requirements:** R5, R6, R12, R14

**Dependencies:** U2, U3

**Files:**
- Create: `src/passcheck/passport_ua.py`, `src/passcheck/passport.py`
- Test: `tests/test_passport_ua.py`, `tests/fixtures/` (synthetic Ukrainian-style data-page OCR line sets and rendered images with fictional data)

**Approach:**
- Use the document's issuing state from the MRZ to decide whether the Ukrainian reader applies; otherwise only MRZ fields populate and data-page fields are marked "not available for this document".
- Locate values by bilingual label anchors (`Прізвище/Surname`, `Ім'я/Given names`, `Дата видачі/Date of issue`, `Орган, що видав/Authority`, `Місце народження/Place of birth`), tolerant to OCR noise; the value is the nearest text below/right of the anchor. Cyrillic surname/given name are the Cyrillic lines paired with the MRZ Latin names.
- Confidence: OCR line confidence plus validation (issue date parses and is consistent with expiry − 10 years for adults; authority is exactly 4 digits; Cyrillic name transliterates plausibly to the MRZ Latin name). Inconsistency lowers confidence; it never substitutes a value.
- Readability verdict: unreadable if no valid MRZ and no core data-page fields (R14).

**Patterns to follow:** U3's confidence model.

**Test scenarios:**
- Happy path: synthetic Ukrainian data-page lines yield Cyrillic name `ІВАНЕНКО ОЛЕНА`, issue date 2026-03-13 from `13 БЕР/MAR 26`, authority `8012`.
- Edge case: issue date read as `13 БЕР/MAR 26` with MRZ expiry 2036-03-13 → high confidence; with expiry 2034-07-25 → lowered confidence (not 10 years), value still shown.
- Edge case: authority read as `8O12` (letter O) → repaired to digits only if unambiguous; otherwise low confidence.
- Edge case: place of birth reads region form (`<REGION> ОБЛ./UKR`) → value captured, flagged as region-only for comparison.
- Edge case: Polish ID (MRZ issuing state `POL`) → data-page fields marked "not available for this document". Covers AE4.
- Error path: blurry image with no MRZ and no anchors found → readability verdict "unreadable". Covers AE5.
- Integration: rendered synthetic Ukrainian passport image → full passport record with MRZ and data-page fields populated and correctly sourced.

**Verification:**
- Synthetic fixtures pass; private real samples (if present) produce sensible fields in a local run with low-confidence fields clearly marked.

---

### U6. Comparison engine, verdict, and dev CLI

**Goal:** Compare a DS-160 record against a passport record field by field using the status rules, produce the overall verdict, and expose the whole pipeline via a dev CLI for testing without the GUI.

**Requirements:** R5, R6, R8, R9, R10, R11, R12, R13 (data), R14

**Dependencies:** U2, U3, U4, U5

**Files:**
- Create: `src/passcheck/compare.py`, `src/passcheck/cli.py`, `src/passcheck/__main__.py`, `src/passcheck/strings_uk.py`
- Test: `tests/test_compare.py`, `tests/test_pipeline.py`

**Approach:**
- Fixed field order matching the DS-160 page order; Ukrainian field labels and reason texts live in `strings_uk` (created here, extended by the UI in U7).
- Per-field rules from the status table in High-Level Technical Design. Latin names compare DS-160 (MRZ-form converted) vs MRZ names; if the MRZ name is flagged truncated and the DS-160 name matches as a prefix → check ("name truncated in MRZ"), not match. Place of birth: match only on exact normalized equality; otherwise check with both values shown.
- Verdict: mismatch > check > all match; plus a distinct error result for unreadable passport or no DS-160 fields.
- Dev CLI: run a check on image/text files and print the table; `--self-test` runs the pipeline on a bundled synthetic fixture so an installed build can be verified offline on the father's PC.

**Patterns to follow:** U2 normalization; status table.

**Test scenarios:**
- Happy path: DS-160 `17 MAY 1988` vs passport birth 1988-05-17 (MRZ valid) → match. Covers AE1.
- Error path: DS-160 passport number `AB123457` vs MRZ `AB123456` (valid check digit) → mismatch with both values; verdict red. Covers AE2.
- Error path: MRZ document number with failed check digit vs any DS-160 value → check, never match. Covers AE3.
- Edge case: DS-160 `VOLKOV, IVAN` vs MRZ `VOLKOV<<IVAN` → match; DS-160 `VOLKOV, IWAN` → mismatch (no fuzzy forgiveness).
- Edge case: MRZ name truncated, DS-160 longer name with matching prefix → check with truncation reason.
- Edge case: DS-160 lacks the passport-info page (fields missing) → those rows are check "not found in DS-160"; verdict amber, not green.
- Edge case: non-Ukrainian document → issue date/authority/Cyrillic rows are check "verify by eye". Covers AE4.
- Edge case: `FEMALE` vs `F` → match; `UKRAINE` vs `UKR` → match.
- Error path: passport readability verdict unreadable → error result, no field results. Covers AE5.
- Integration: end-to-end on synthetic DS-160 screenshots + synthetic Ukrainian passport image produces the expected full table, with sockets blocked for the whole run. Covers AE7.
- Integration: same pipeline with pasted DS-160 text instead of screenshots yields an identical table. Covers AE6.

**Verification:**
- CLI run on the two private sample screenshots plus a matching passport sample produces a correct table locally; full suite green.

---

### U7. Ukrainian desktop UI

**Goal:** A single-window Ukrainian interface implementing F1: add DS-160 inputs and a passport image by paste/drop/file, run the check without freezing, show the results table and verdict, and clear for the next client.

**Requirements:** R4, R13, R14, R15, R17, R18, F1

**Dependencies:** U6

**Files:**
- Create: `src/passcheck/ui/main_window.py`, `src/passcheck/ui/input_zone.py`, `src/passcheck/ui/results_view.py`, `src/passcheck/ui/worker.py`
- Modify: `src/passcheck/__main__.py` (launch GUI by default), `src/passcheck/strings_uk.py` (UI strings)
- Test: `tests/test_ui.py` (pytest-qt)

**Approach:**
- Layout: left — DS-160 zone (image thumbnails list + "Вставити текст" tab) and passport zone (single image preview); center — "Перевірити" button; right/bottom — verdict banner and results table; the passport image stays visible beside results for by-eye checks.
- Each zone accepts drag-and-drop and a file picker; Ctrl/Cmd+V pastes into the last-clicked zone, which shows a highlighted border. DS-160 zone accepts multiple images; passport zone replaces its single image.
- OCR engine warms up in a background thread at launch; the check button shows a loading state until ready. Checks run in a worker thread; the window stays responsive.
- Results: rows colored and iconed by status (✅ / ❌ / ⚠️) with the reason text; verdict banner red/amber/green. Error states (unreadable passport, no DS-160 fields) replace the table with a clear Ukrainian message and suggestion.
- "Новий клієнт" clears all inputs and results from memory.
- All strings in `strings_uk.py`; no hardcoded user-facing text elsewhere.

**Patterns to follow:** Status/verdict model from U6.

**Test scenarios:**
- Happy path: pasting an image while the passport zone is selected places it in the passport zone, not the DS-160 zone.
- Happy path: dropping two image files on the DS-160 zone adds two thumbnails.
- Happy path: running a check on synthetic fixtures renders one row per field and the matching verdict color.
- Edge case: check button disabled until both a DS-160 input and a passport image are present and the engine is ready.
- Error path: unreadable passport fixture → error message shown, no table.
- Edge case: "Новий клієнт" empties both zones and the results.
- Integration: UI remains responsive (event loop processes events) while a check runs in the worker.

**Verification:**
- A2 can run F1 end to end on the Mac with the private samples; every user-facing string is Ukrainian.

---

### U8. Packaging, offline and privacy guarantees

**Goal:** Ship a Windows installer the father can install normally, with everything bundled, provably no network use, and no persisted client data; keep macOS runnable from source for testing.

**Requirements:** R16, R17, R19, R20, R15

**Dependencies:** U7

**Files:**
- Create: `packaging/passcheck.spec`, `packaging/installer.iss`, `.github/workflows/build-windows.yml`
- Modify: `README.md` (Mac dev setup, Windows build, father's install steps incl. one-time SmartScreen "More info → Run anyway", `--self-test`)
- Test: `tests/test_privacy.py`

**Approach:**
- PyInstaller one-folder build including ONNX models, dictionaries, Qt plugins (incl. image format plugins for JPEG/PNG/HEIC-if-available), and country data; Inno Setup wraps it into a setup.exe with Start menu/desktop shortcut and Ukrainian app name.
- Windows build runs on a Windows machine (GitHub Actions `windows-latest` once the project is pushed to a private GitHub repo, or locally on any Windows PC); the workflow runs the test suite and the built app's `--self-test` before producing the installer artifact.
- Privacy enforcement: configure logging to warnings-only without field values; verify no temp files are written during a check; no update checks or telemetry dependencies in the dependency tree.
- Smoke on the father's PC: install, disconnect Wi-Fi, run `--self-test` and one real check; time it (R15).

**Patterns to follow:** None (greenfield).

**Test scenarios:**
- Integration: full pipeline check with sockets blocked passes (any attempted connection fails the test). Covers AE7.
- Integration: a check run in a fresh temp working directory with a patched temp dir leaves no new files anywhere it can observe.
- Happy path: log output captured during a check contains no DS-160 or passport field values from the fixture.
- Test expectation for packaging config itself: none -- verified by the CI build producing an installer whose `--self-test` passes.

**Verification:**
- CI produces a setup.exe; on a Windows machine with networking disabled, install → `--self-test` passes → a real check completes in seconds.

---

## System-Wide Impact

- **Interaction graph:** UI → worker → core pipeline (imaging → OCR → extractors → compare). Core has no UI or I/O dependencies beyond the OCR engine, so CLI, tests, and GUI share one path.
- **Error propagation:** extractors and readers return "not found / unreadable / failed check" states instead of raising for bad input; only programming/setup errors (missing model) raise. The UI maps states to Ukrainian messages.
- **State lifecycle risks:** all inputs and results held in memory for the current client only; "Новий клієнт" and window close discard them. No disk writes beyond the app's own install folder.
- **API surface parity:** CLI and GUI must produce identical results for the same inputs (both call the same pipeline function).
- **Integration coverage:** end-to-end synthetic pipeline test, offline socket-block test, screenshot-vs-text parity test, private-sample local runs.
- **Unchanged invariants:** none — greenfield.

---

## Risks & Dependencies

| Risk | Mitigation |
|------|------------|
| OCR quality on phone photos (glare from passport holograms, blur) is worse than on the spike's clean images | Spike includes realistic photos; conservative confidence thresholds; MRZ check digits; check-by-eye status and "retake photo" message instead of guessing |
| East Slavic recognizer misreads MRZ `<` fillers | Spike evaluates the Latin recognizer for the MRZ band; positional repair; check digits |
| OCR library silently downloads models at runtime (some RapidOCR versions fetch models on first use) | Explicit local model paths; socket-blocked tests in CI and the built app's `--self-test` |
| Third-party ONNX model conversions are wrong or tampered | Prefer converting official Paddle models; record SHA-256 in a manifest; spike validates outputs |
| DS-160 site layout or wording changes | Label dictionary in one place; fuzzy label matching; unreadable DS-160 shows an error rather than wrong comparisons |
| Real client data leaking into the repo | `samples/private/` gitignored from the first commit; committed fixtures are synthetic with fictional names; README states the policy |
| Building the Windows installer from a Mac | Build on Windows (GitHub Actions runner or a Windows PC); the project isn't yet a git repo — it must be initialized and pushed to a private GitHub repo to use CI |
| SmartScreen warning confuses the father | README install steps with a screenshot of "More info → Run anyway"; code signing deferred but available |
| Startup time on a 4-core CPU | Background engine warm-up; one-folder build; mobile (not server) PP-OCRv5 models |

---

## Documentation / Operational Notes

- README sections: what the app does (Ukrainian summary for A1), Mac dev setup with `uv`, running the spike and tests, private-samples policy, Windows build, installation on the father's PC, `--self-test`.
- Delivery to A1: hand over the setup.exe (USB or any transfer); after install, the app never needs the internet.

---

## Sources & References

- **Origin document:** [docs/brainstorms/2026-11-30-passport-ds160-checker-requirements.md](../brainstorms/2026-11-30-passport-ds160-checker-requirements.md)
- PaddleOCR PP-OCRv5 multilingual: https://paddlepaddle.github.io/PaddleOCR/main/en/version3.x/algorithm/PP-OCRv5/PP-OCRv5_multi_languages.html
- ONNX conversions: https://huggingface.co/monkt/paddleocr-onnx , https://huggingface.co/snowfluke/ppu-paddle-ocr-models
- ICAO Doc 9303 (Machine Readable Travel Documents), Parts 3–5
