# Звірка (Zvirka) — перевірка DS-160 ↔ паспорт

*«Звірка» — звірити дані DS-160 з паспортом. Internal Python package name: `passcheck`.*

Офлайн-програма, яка порівнює дані з DS-160 (скріншоти або скопійований текст) з фото
паспорта / ID-картки і показує, де вони не збігаються. Працює без інтернету — дані клієнтів
нікуди не передаються.

*Offline desktop app that compares DS-160 review-page data against a passport/ID photo and
shows mismatches. No network access, ever.*

- Requirements: `docs/brainstorms/2026-11-30-passport-ds160-checker-requirements.md`
- Plan: `docs/plans/2026-11-30-001-feat-passport-ds160-checker-plan.md`

## Як користуватися (для тата)

Після запуску відкривається меню з двома інструментами:
**«Паспорт ↔ DS-160»** і **«Рукопис → текст»**. Кнопка «← Меню» повертає назад.

### Рукопис → текст

1. Перетягніть фото сторінок з рукописним текстом (ручка, олівець або друк) — можна кілька.
2. Натисніть **«Розпізнати текст»** (кілька секунд на сторінку).
3. Текст з'явиться праворуч — його можна виправити. **Жовтим** позначено рядки, де програма
   не впевнена: перевірте їх. Типові помилки розпізнавання (і/и, є/е) виправляються
   автоматично, але лише коли виправлене слово справді існує в українській мові.
4. **«Зберегти .docx»** (Word), **«Зберегти .txt»** або **«Копіювати»**.

Чіткий почерк друкованими літерами розпізнається добре. Для **скоропису** натисніть
**«🤖 Точне розпізнавання (ШІ, довше)»**: штучний інтелект на цьому комп'ютері (без інтернету)
читає почерк значно краще, але повільніше — приблизно 2–4 хвилини на сторінку; текст
з'являється поступово, можна скасувати. Цифри та e-mail звіряються зі звичайним
розпізнаванням: якщо вони розходяться, показуються **обидва варіанти** `… [або …?]` —
залиште правильний (подивіться на фото). Результат — чернетка, яку треба перевірити.

### Паспорт ↔ DS-160

1. Відкрийте програму **«Звірка»** (ярлик на робочому столі).
2. **Ліворуч — DS-160.** Перетягніть туди скріншоти сторінки перегляду DS-160 (зазвичай два:
   особисті дані і дані паспорта) або клацніть по полю і натисніть **Ctrl+V**.
   Можна також на вкладці «Вставити текст» вставити текст, скопійований зі сторінки DS-160
   (Ctrl+A, Ctrl+C у браузері) — тоді помилок читання з боку DS-160 не буде взагалі.
3. **Праворуч — паспорт.** Перетягніть фото/скан паспорта або клацніть і **Ctrl+V**.
4. Натисніть **«Перевірити»**. Через кілька секунд з'явиться таблиця:
   - ✅ **Збігається**
   - ❌ **НЕ збігається** — виправте в DS-160
   - ⚠️ **Перевірте вручну** — програма не впевнена (погане фото, поле не читається тощо).
     Подивіться на паспорт самі. Програма ніколи не ставить ✅, якщо не впевнена.
5. **«Новий клієнт»** — очищає все. Програма нічого не зберігає і не надсилає в інтернет.
6. Якщо фото погане і багато полів ⚠️ — натисніть **«🔍 Ретельне сканування паспорта (довше)»**
   під фото паспорта. Програма вирівняє сторінку, освітлить, збільшить і перечитає паспорт
   кілька разів (до ~30 с). Правила ті самі: ✅ лише тоді, коли дані надійно підтверджені.

Порада: фото паспорта — рівно, без відблисків, щоб було видно всю сторінку з фото і два рядки
з символами `<<<` внизу.

### Встановлення на Windows

1. Запустіть `zvirka-setup-0.3.3.exe` (~3 ГБ — разом з моделлю ШІ). Права адміністратора не потрібні.
2. Якщо Windows покаже «Windows захистив ваш ПК» — натисніть **«Докладніше» → «Виконати
   все одно»** (так буває з програмами без платного цифрового підпису; це один раз).
3. Перевірка встановлення: меню Пуск → «Перевірити встановлення (самоперевірка)» — має
   з'явитися `self-test: OK`. Це працює і без інтернету.

## Developer setup (macOS)

```bash
uv sync                          # installs Python deps into .venv
uv run pytest                    # full test suite (~45 s)
uv run python -m passcheck       # launch the GUI
uv run python -m passcheck --self-test
uv run python -m passcheck check --passport P.jpg --ds160 page1.png page2.png
uv run python -m passcheck handwriting page1.jpg page2.jpg --out text.docx [--ai]
uv run python scripts/fetch_vlm_assets.py --from-dir .models   # stage AI model for a build
uv run python scripts/make_fixtures.py   # re-render synthetic test fixtures (uses macOS fonts)
```

## Building

- **macOS (local smoke test):**
  `uv run pyinstaller packaging/passcheck.spec --noconfirm --distpath build/dist --workpath build/work`
  then `build/dist/zvirka/zvirka-cli --self-test`.
- **Windows installer:** must be built on Windows (PyInstaller does not cross-compile).
  - GitHub Actions: push this repo to a **private** GitHub repository, then run the
    `build-windows` workflow (Actions tab → Run workflow). It runs the tests, builds the app,
    runs the built app's `--self-test`, and publishes the installer as the pre-release
    `installer-<version>`, split into parts under GitHub's 2 GiB per-file limit (release files
    don't count toward the Actions storage quota, which one ~3 GB artifact exhausts).
  - **Download the installer** (joins the parts and verifies the result):
    ```
    gh release download installer-0.3.3 -D zvirka-installer && cd zvirka-installer \
      && cat zvirka-setup-0.3.3.exe.part-* > zvirka-setup-0.3.3.exe \
      && shasum -a 256 -c zvirka-setup-0.3.3.exe.sha256
    ```
  - Or on any Windows PC with Python 3.12 + uv + Inno Setup 6: `uv sync`, the PyInstaller command
    above, then `iscc packaging\installer.iss`.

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

## Data sources and licences

- **OCR models:** PaddleOCR PP-OCRv5 (Apache-2.0), official PaddlePaddle ONNX exports — see
  `src/passcheck/ocr/models/MANIFEST.txt`.
- **Ukrainian places gazetteer** (`src/passcheck/data/places_ua.tsv.gz`, place-of-birth check):
  built by `scripts/build_places.py` from the КАТОТТГ codifier as published in
  [mykhailoklimnyk/ua-administrative-codes](https://github.com/mykhailoklimnyk/ua-administrative-codes)
  release 0.1.0, licensed **CC BY 4.0**. Region names and the city-rename table are hand-written
  in `src/passcheck/places.py`.
- **Ukrainian word list** (`src/passcheck/data/uk_words.tsv.gz`, handwriting spell-fix): built by
  `scripts/build_uk_words.py` from [hermitdave/FrequencyWords](https://github.com/hermitdave/FrequencyWords)
  (uk, OpenSubtitles 2018; data **CC BY-SA 4.0**, code MIT) plus КАТОТТГ place names and common
  Ukrainian given names / patronymics.
- **Offline AI handwriting model:** Qwen3-VL-4B-Instruct (Q4_K_M GGUF, **Apache-2.0**, Alibaba Qwen),
  run by [llama.cpp](https://github.com/ggml-org/llama.cpp) b12774 (**MIT**) with `--offline`.
  Not stored in git: `scripts/fetch_vlm_assets.py` downloads the files at build time from the
  official sources pinned in `packaging/vlm_assets.json` and verifies their SHA-256.
- **Handwriting test sample:** rendered with the Caveat font (SIL OFL), fictional text.
- **Test passport specimen:** public domain, Wikimedia Commons
  ("Ukrainian biometric passport data page.jpg").

## Accuracy evaluation (synthetic passports)

`scripts/synth_eval.py` generates fictional Ukrainian passports on the public-domain specimen
template (values re-printed, MRZ regenerated with valid check digits), damages them like phone
photos (blur, JPEG, tilt, glare, perspective, low resolution, combinations), pairs each with a
DS-160 — half with ONE planted error — and runs the real pipeline:

```bash
uv run python scripts/synth_eval.py 96 --seed 99
```

Result on 96 unseen passports (2026-11-30): **0 planted errors missed** (38/50 shown ❌, 12/50
⚠️), **0 false alarms**, 94% of correct fields confirmed ✅ automatically (rest ⚠️). Official
specimens from 8 countries are covered by `tests/test_specimens.py`.

Harsh real-world set (dim light, shadows, motion blur, passport on a desk at an angle,
messenger compression, all combined) — `uv run python scripts/synth_eval.py 48 --seed 31 --harsh
[--deep]`: normal check 85% ✅, «Ретельне сканування» (`--deep`) **91%** ✅; both with 0 missed
errors and 0 false alarms.
