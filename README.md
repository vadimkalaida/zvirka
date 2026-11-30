# passcheck — Перевірка DS-160 ↔ паспорт

Офлайн-програма, яка порівнює дані з DS-160 (скріншоти або скопійований текст) з фото
паспорта / ID-картки і показує, де вони не збігаються. Працює без інтернету — дані клієнтів
нікуди не передаються.

*Offline desktop app that compares DS-160 review-page data against a passport/ID photo and
shows mismatches. No network access, ever.*

- Requirements: `docs/brainstorms/2026-11-30-passport-ds160-checker-requirements.md`
- Plan: `docs/plans/2026-11-30-001-feat-passport-ds160-checker-plan.md`

## Developer setup (macOS)

```bash
uv sync                 # installs Python deps into .venv
uv run pytest           # run the test suite
uv run python -m passcheck   # launch the app (once the UI exists)
```

## Private samples policy

Real client screenshots and passports go **only** in `samples/private/` (gitignored). Never commit
them, paste them into issues, or upload them anywhere. Committed fixtures in `tests/fixtures/` are
synthetic or public-domain specimens with fictional people only.

## OCR engine (spike result, 2026-11-30)

Bundled PaddleOCR **PP-OCRv5 mobile** models, official PaddlePaddle ONNX exports, run directly on
ONNX Runtime (CPU) by `src/passcheck/ocr/engine.py`. No OCR library that could download models at
runtime is used. Provenance and SHA-256 checksums: `src/passcheck/ocr/models/MANIFEST.txt`.

Spike (`scripts/spike_ocr.py`, Apple M2 Pro):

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
