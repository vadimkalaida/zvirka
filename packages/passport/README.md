# «Звірка» — перевірка DS-160 ↔ паспорт

*Internal Python package name: `passcheck`. Shared code: `packages/core` (`zvirka_core`).*

Офлайн-програма, яка порівнює дані з DS-160 (скріншоти або скопійований текст) з фото
паспорта / ID-картки і показує, де вони не збігаються. Працює без інтернету — дані клієнтів
нікуди не передаються.

*Offline desktop app that compares DS-160 review-page data against a passport/ID photo and
shows mismatches. No network access, ever.*

Рукописний текст → документ тепер окрема програма: **«Рукопис»** (`packages/handwriting`).

## Як користуватися (для тата)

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

## Встановлення на Windows

1. Запустіть `zvirka-setup-0.4.0.exe`. Права адміністратора не потрібні.
   Якщо вже встановлена стара «Звірка» (0.3.x, з меню «Паспорт / Рукопис»), нова встановиться
   **замість неї** і звільнить ~2,7 ГБ: розпізнавання рукописів тепер у програмі **«Рукопис»** —
   встановіть і її (`rukopys-setup-0.4.0.exe`).
2. Якщо Windows покаже «Windows захистив ваш ПК» — натисніть **«Докладніше» → «Виконати
   все одно»** (так буває з програмами без платного цифрового підпису; це один раз).
3. Перевірка встановлення: меню Пуск → «Звірка» → «Перевірити встановлення (самоперевірка)» — має
   з'явитися `self-test: OK`. Це працює і без інтернету.

## Developer commands

```bash
uv run pytest packages/core/tests packages/passport/tests
uv run python -m passcheck       # GUI
uv run python -m passcheck --self-test
uv run python -m passcheck check --passport P.jpg --ds160 page1.png page2.png
uv run python packages/passport/scripts/make_fixtures.py   # re-render synthetic fixtures (macOS fonts)
```

## Building

- **macOS (local smoke test):**
  `uv run pyinstaller packages/passport/packaging/passcheck.spec --noconfirm --distpath build/dist --workpath build/work`
  then `build/dist/zvirka/zvirka-cli --self-test`.
- **Windows installer:** must be built on Windows (PyInstaller does not cross-compile).
  - GitHub Actions: run the `build-passport` workflow
    (`gh workflow run build-passport.yml --ref main`). It runs the shared and «Звірка» tests,
    builds the app, runs the built app's `--self-test`, and publishes the installer as the
    pre-release `passport-installer-<version>`. It never downloads the AI model.
    First run (0.4.0, 2026-12-11): **6 min 26 s**, installer **~105 MB** (the 0.3.x program with
    the AI model took ~13 min and ~3 GB).
  - **Download the installer** — a single `.exe` (verify it with the `.sha256` next to it):
    ```
    gh release download passport-installer-0.4.0 -D zvirka-installer && cd zvirka-installer \
      && shasum -a 256 -c zvirka-setup-0.4.0.exe.sha256
    ```
    Installing it over the old 0.3.x program upgrades it in place and removes the old AI model.
  - Or on any Windows PC with Python 3.12 + uv + Inno Setup 6: `uv sync --all-packages`, the
    PyInstaller command above, then `iscc packages\passport\packaging\installer.iss`.

## Accuracy evaluation (synthetic passports)

`packages/passport/scripts/synth_eval.py` generates fictional Ukrainian passports on the
public-domain specimen template (values re-printed, MRZ regenerated with valid check digits),
damages them like phone photos (blur, JPEG, tilt, glare, perspective, low resolution,
combinations), pairs each with a DS-160 — half with ONE planted error — and runs the real pipeline:

```bash
uv run python packages/passport/scripts/synth_eval.py 96 --seed 99
```

Result on 96 unseen passports (2026-11-30): **0 planted errors missed** (38/50 shown ❌, 12/50
⚠️), **0 false alarms**, 94% of correct fields confirmed ✅ automatically (rest ⚠️). Official
specimens from 8 countries are covered by `packages/passport/tests/test_specimens.py`.

Harsh real-world set (dim light, shadows, motion blur, passport on a desk at an angle,
messenger compression, all combined) —
`uv run python packages/passport/scripts/synth_eval.py 48 --seed 31 --harsh [--deep]`: normal
check 85% ✅, «Ретельне сканування» (`--deep`) **91%** ✅; both with 0 missed errors and 0 false
alarms.

## Test data

- **Test passport specimen:** public domain, Wikimedia Commons
  ("Ukrainian biometric passport data page.jpg").
