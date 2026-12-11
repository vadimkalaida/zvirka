"""All Ukrainian user-facing text (R18). Nothing user-visible is hardcoded elsewhere."""

from .models import FieldId, Reason, Status, Verdict

APP_NAME = "Звірка"
APP_TITLE = "Звірка — перевірка DS-160 ↔ паспорт"

FIELD_LABELS = {
    FieldId.SURNAME: "Прізвище (латиницею)",
    FieldId.GIVEN_NAMES: "Ім'я (латиницею)",
    FieldId.NATIVE_NAME: "ПІБ кирилицею",
    FieldId.SEX: "Стать",
    FieldId.BIRTH_DATE: "Дата народження",
    FieldId.PLACE_OF_BIRTH: "Місце народження",
    FieldId.NATIONALITY: "Громадянство",
    FieldId.DOC_NUMBER: "Номер паспорта",
    FieldId.ISSUING_COUNTRY: "Країна, що видала паспорт",
    FieldId.AUTHORITY: "Орган, що видав (код)",
    FieldId.ISSUE_DATE: "Дата видачі",
    FieldId.EXPIRY_DATE: "Дійсний до",
}

STATUS_LABELS = {
    Status.MATCH: "Збігається",
    Status.MISMATCH: "НЕ збігається",
    Status.CHECK: "Перевірте вручну",
}

STATUS_ICONS = {Status.MATCH: "✅", Status.MISMATCH: "❌", Status.CHECK: "⚠️"}

REASONS = {
    Reason.NOT_IN_DS160: "Не знайдено в DS-160 (додайте скріншот цієї сторінки)",
    Reason.DS160_CONFLICT: "На різних скріншотах DS-160 різні значення",
    Reason.UNREADABLE: "Не вдалося надійно прочитати з паспорта",
    Reason.CHECK_DIGIT_FAILED: "Контрольна цифра в MRZ не збіглася — можлива помилка читання",
    Reason.NOT_ON_DOCUMENT: "Цього поля немає в машинозчитуваній зоні цього документа",
    Reason.NAME_TRUNCATED: "Ім'я обрізане в MRZ (занадто довге) — звірте з паспортом",
    Reason.PLACE_REGION_MATCH: "У паспорті вказана лише область — вона збігається з DS-160",
    Reason.PLACE_DS160_REGION: "Місто збігається, але область у DS-160 не відповідає цьому місту",
    Reason.PLACE_UNKNOWN: "Населений пункт не знайдено в довіднику — звірте вручну",
    Reason.UNPARSEABLE_DS160: "Не вдалося розпізнати значення в DS-160",
}

VERDICTS = {
    Verdict.ALL_MATCH: "Все збігається",
    Verdict.HAS_MISMATCH: "Є розбіжності!",
    Verdict.NEEDS_REVIEW: "Розбіжностей не знайдено, але деякі поля перевірте вручну",
    Verdict.PASSPORT_UNREADABLE: (
        "Не вдалося прочитати паспорт. Спробуйте чіткіше фото: рівно, без відблисків, "
        "щоб було видно всю сторінку з фото і два рядки з символами <<< внизу."
    ),
    Verdict.NO_DS160_FIELDS: (
        "Не знайдено полів DS-160. Додайте скріншоти сторінки перегляду DS-160 "
        "(Review) або вставте скопійований з неї текст."
    ),
}

# --- UI (main window)
DS160_ZONE_TITLE = "1. DS-160"
DS160_ZONE_HINT = "Перетягніть скріншоти DS-160 сюди або клацніть тут і натисніть Ctrl+V"
DS160_TEXT_TAB = "Вставити текст"
DS160_IMAGES_TAB = "Скріншоти"
DS160_TEXT_PLACEHOLDER = (
    "Скопіюйте текст зі сторінки перегляду DS-160 (Ctrl+A, Ctrl+C) і вставте сюди"
)
PASSPORT_ZONE_TITLE = "2. Паспорт / ID-картка"
PASSPORT_ZONE_HINT = "Перетягніть фото паспорта сюди або клацніть тут і натисніть Ctrl+V"
CHECK_BUTTON = "Перевірити"
CHECK_BUTTON_LOADING = "Завантаження…"
CHECK_BUTTON_RUNNING = "Перевіряю…"
NEW_CLIENT_BUTTON = "Новий клієнт"
DEEP_SCAN_BUTTON = "🔍 Ретельне сканування паспорта (довше)"
DEEP_SCAN_RUNNING = "Ретельне сканування… (до 30 с)"
DEEP_SCAN_TOOLTIP = (
    "Для поганих фото: програма вирівнює сторінку, освітлює, збільшує і перечитує паспорт "
    "кілька разів. Працює довше (до ~30 секунд), але правила перевірки ті самі — "
    "✅ ставиться лише тоді, коли дані надійно підтверджені."
)
REMOVE_IMAGE = "Видалити"
BROWSE_BUTTON = "Вибрати файл…"
COL_FIELD = "Поле"
COL_DS160 = "DS-160"
COL_PASSPORT = "Паспорт"
COL_STATUS = "Результат"
COL_NOTE = "Примітка"
PASTE_TARGET_HINT = "Ctrl+V вставить сюди"
OPEN_IMAGES_DIALOG = "Виберіть зображення"
IMAGE_FILTER = "Зображення (*.png *.jpg *.jpeg *.bmp *.webp *.tif *.tiff)"
ERROR_IMAGE_LOAD = "Не вдалося відкрити зображення"
ERROR_UNEXPECTED = "Сталася неочікувана помилка під час перевірки"
OFFLINE_NOTE = "Працює без інтернету. Дані нікуди не надсилаються і не зберігаються."

# --- hub (start screen)
HUB_SUBTITLE = "Офлайн-помічник для оформлення віз"
HUB_PASSPORT_TITLE = "🛂  Паспорт ↔ DS-160"
HUB_PASSPORT_DESC = "Звірити дані анкети DS-160\nз фото паспорта чи ID-картки"
HUB_HW_TITLE = "✍️  Рукопис → текст"
HUB_HW_DESC = "Перетворити фото рукописного тексту\nу документ .docx або .txt"
BACK_TO_MENU = "← Меню"
TOOL_PASSPORT_TITLE = "Паспорт ↔ DS-160"
TOOL_HANDWRITING_TITLE = "Рукопис → текст"

# --- handwriting tool
HW_PHOTOS_TITLE = "1. Фото сторінок"
HW_ZONE_HINT = (
    "Перетягніть сюди фото сторінок з рукописним текстом (ручка, олівець, друк) "
    "або клацніть тут і натисніть Ctrl+V. Можна кілька сторінок."
)
HW_SPELLFIX = "Виправляти типові помилки розпізнавання (і/и, є/е)"
HW_SPELLFIX_TOOLTIP = (
    "Слово змінюється лише тоді, коли виправлений варіант є справжнім українським словом, "
    "а розпізнаний — ні. Імена й рідкісні слова не чіпаються."
)
HW_RUN = "Розпізнати текст"
HW_RUN_AI = "🤖 Точне розпізнавання (ШІ, довше)"
HW_RUN_AI_TOOLTIP = (
    "Для скоропису: штучний інтелект на цьому комп'ютері (без інтернету) читає почерк значно "
    "краще, але повільніше — приблизно 2–4 хвилини на сторінку. Цифри та e-mail додатково "
    "звіряються зі звичайним розпізнаванням: якщо вони розходяться, показуються обидва варіанти."
)
HW_CANCEL = "Скасувати"
HW_AI_NOT_INSTALLED = "Модель ШІ не встановлена в цій копії програми."
HW_INFO_RUNNING_AI_START = "ШІ готується… (перші ~30–60 с аналізує зображення)"
HW_INFO_RUNNING_AI = "ШІ розпізнає сторінку {page} з {pages} (2–4 хв на сторінку, без інтернету)"
HW_INFO_CANCELLING = "Скасовую…"
HW_INFO_CANCELLED = "Розпізнавання скасовано."
HW_RUNNING = "Розпізнаю…"
HW_TEXT_TITLE = "2. Текст (можна редагувати)"
HW_EDITOR_PLACEHOLDER = "Тут з'явиться розпізнаний текст. Його можна виправити перед збереженням."
HW_INFO_IDLE = "Додайте фото і натисніть «Розпізнати текст». Працює без інтернету."
HW_INFO_RUNNING = "Розпізнаю текст… Зазвичай кілька секунд на сторінку."
HW_INFO_DONE = (
    "Готово: {rows} рядків. Жовтим позначено рядків, де програма не впевнена: {uncertain} — "
    "перевірте їх. Автоматично виправлено слів: {fixed}. «[або …?]» — два варіанти цифр/e-mail: "
    "залиште правильний."
)
HW_INFO_EMPTY = "Текст не знайдено. Спробуйте чіткіше фото: рівно, при доброму освітленні."
HW_INFO_SAVED = "Збережено: {path}"
HW_INFO_COPIED = "Текст скопійовано — можна вставити в Word чи інший документ (Ctrl+V)."
HW_SAVE_DOCX = "💾 Зберегти .docx"
HW_SAVE_TXT = "💾 Зберегти .txt"
HW_COPY = "📋 Копіювати"
HW_CLEAR = "Очистити"
HW_SAVE_DIALOG = "Зберегти текст"
HW_DEFAULT_NAME = "рукопис"
HW_FILTER_DOCX = "Документ Word (*.docx)"
HW_FILTER_TXT = "Текстовий файл (*.txt)"
HW_SAVE_ERROR = "Не вдалося зберегти файл"
