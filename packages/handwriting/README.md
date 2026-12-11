# «Рукопис» — рукописний текст → .docx / .txt

*Internal Python package name: `rukopys`. Shared code: `packages/core` (`zvirka_core`).*

Офлайн-програма, яка перетворює фото рукописних сторінок на текст, який можна виправити і
зберегти як документ Word (.docx) або .txt. Працює без інтернету.

*Offline desktop app: photos of handwritten pages → editable text (.docx / .txt), with an
optional local AI model for cursive. No network access, ever.*

## Як користуватися (для тата)

1. Відкрийте програму **«Рукопис»** (ярлик на робочому столі).
2. Перетягніть фото сторінок з рукописним текстом (ручка, олівець або друк) — можна кілька.
3. Натисніть **«Розпізнати текст»** (кілька секунд на сторінку).
4. Текст з'явиться праворуч — його можна виправити. **Жовтим** позначено рядки, де програма
   не впевнена: перевірте їх. Типові помилки розпізнавання (і/и, є/е) виправляються
   автоматично, але лише коли виправлене слово справді існує в українській мові.
5. **«Зберегти .docx»** (Word), **«Зберегти .txt»** або **«Копіювати»**.

Чіткий почерк друкованими літерами розпізнається добре. Для **скоропису** натисніть
**«🤖 Точне розпізнавання (ШІ, довше)»**: штучний інтелект на цьому комп'ютері (без інтернету)
читає почерк значно краще, але повільніше — приблизно 2–4 хвилини на сторінку; текст
з'являється поступово, можна скасувати. Цифри та e-mail звіряються зі звичайним
розпізнаванням: якщо вони розходяться, показуються **обидва варіанти** `… [або …?]` —
залиште правильний (подивіться на фото). Результат — чернетка, яку треба перевірити.

## Встановлення на Windows

1. Запустіть `rukopys-setup-0.4.0.exe` (~3 ГБ — разом з моделлю ШІ). Права адміністратора не
   потрібні. «Рукопис» встановлюється окремо від «Звірки» і її не змінює.
2. Якщо Windows покаже «Windows захистив ваш ПК» — натисніть **«Докладніше» → «Виконати
   все одно»** (так буває з програмами без платного цифрового підпису; це один раз).
3. Перевірка встановлення: меню Пуск → «Рукопис» → «Перевірити встановлення (самоперевірка)» —
   має з'явитися `self-test: OK` (кілька секунд: розпізнає зразок сторінки і перевіряє, що модель
   ШІ на місці). Це працює і без інтернету.

## Developer commands

```bash
uv run pytest packages/core/tests packages/handwriting/tests
uv run python -m rukopys         # GUI
uv run python -m rukopys --self-test
uv run python -m rukopys page1.jpg page2.jpg --out text.docx [--ai]
uv run python packages/handwriting/scripts/fetch_vlm_assets.py --from-dir .models   # stage AI model for a build
```

The AI model is looked up in the built app's bundle, then `$ZVIRKA_VLM_DIR`, then
`packages/handwriting/packaging/vlm` and `.models/` at the repository root (development).

## Building

- **macOS (local smoke test):**
  `uv run pyinstaller packages/handwriting/packaging/rukopys.spec --noconfirm --distpath build/dist --workpath build/work`
  then `build/dist/rukopys/rukopys-cli --self-test` (reports the AI model as missing unless it
  was staged into `packages/handwriting/packaging/vlm/models` first).
- **Windows installer:** must be built on Windows (PyInstaller does not cross-compile).
  - GitHub Actions: run the `build-handwriting` workflow
    (`gh workflow run build-handwriting.yml --ref main`). It runs the shared and «Рукопис» tests,
    fetches the AI model and llama.cpp (checksum-verified, cached), builds the app, runs the
    built app's `--self-test` and an AI recognition smoke test, and publishes the installer as the
    pre-release `handwriting-installer-<version>`, split into parts under 2 GiB.
  - **Download the installer** (joins the parts and verifies the result):
    ```
    gh release download handwriting-installer-0.4.0 -D rukopys-installer && cd rukopys-installer \
      && cat rukopys-setup-0.4.0.exe.part-* > rukopys-setup-0.4.0.exe \
      && shasum -a 256 -c rukopys-setup-0.4.0.exe.sha256
    ```
  - Or on any Windows PC with Python 3.12 + uv + Inno Setup 6.5.2+: `uv sync --all-packages`,
    `uv run python packages/handwriting/scripts/fetch_vlm_assets.py --windows-runtime`, the
    PyInstaller command above, then `iscc packages\handwriting\packaging\installer.iss`.

## Data sources and licences

- **Ukrainian word list** (`src/rukopys/data/uk_words.tsv.gz`, the і/и spell-fix): built by
  `scripts/build_uk_words.py` from [hermitdave/FrequencyWords](https://github.com/hermitdave/FrequencyWords)
  (uk, OpenSubtitles 2018; data **CC BY-SA 4.0**, code MIT) plus КАТОТТГ place names and common
  Ukrainian given names / patronymics.
- **Offline AI handwriting model:** Qwen3-VL-4B-Instruct (Q4_K_M GGUF, **Apache-2.0**, Alibaba
  Qwen), run by [llama.cpp](https://github.com/ggml-org/llama.cpp) b12774 (**MIT**) with
  `--offline`. Not stored in git: `scripts/fetch_vlm_assets.py` downloads the files at build time
  from the official sources pinned in `packaging/vlm_assets.json` and verifies their SHA-256.
- **Handwriting sample** (tests and the built app's self-test): rendered with the Caveat font
  (SIL OFL), fictional text.
