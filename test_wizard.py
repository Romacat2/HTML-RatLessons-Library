#!/usr/bin/env python3
"""
Майстер створення уроків для RatLessons.

Інтерактивний запуск:  python3 test_wizard.py
Пакетний запуск:       python3 test_wizard.py --from-file test.json
                       (або просто python3 test_wizard.py і ввести шлях,
                        коли скрипт запитає "Пакетний файл чи вручну?")
Пакетний запуск (папка): python3 test_wizard.py --from-folder presets/
                       (бере кожен *.json у папці і обробляє його так само,
                        як --from-file; файл з помилкою не зупиняє решту)

Що робить (інтерактивний режим):
  1. Питає, для яких мов цей урок рідний (матриця визначає, які мови вони вчать).
  2. Питає кількість слів (за замовчуванням 10) і назву уроку кожною мовою,
     яку вчать.
  3. Для кожного слова питає URL картинки АБО емодзі (один з двох, або
     жодного -- тоді вправа 1 використовує нерідне слово замість
     візуального стимулу), короткий опис (для attribution.html, лише якщо
     є картинка), автора та ліцензію (лише якщо є картинка) -- один раз,
     бо стимул спільний для всіх мов -- а потім переклад слова на кожній
     мові, яку вчать.
  4. Генерує JSON-файл уроку для кожної пари (рідна мова -> мова, яку
     вчать), питає, у яку папку його покласти (папка визначається рідною
     мовою учня), та оновлює manifest.json у цій папці.
  5. Оновлює єдиний attribution.html у корені проєкту (лише для слів із
     картинкою -- емодзі та слова без стимулу атрибуції не потребують).

Пакетний режим (--from-file) робить те саме, але всі дані бере з одного
JSON-файлу замість інтерактивних питань -- зручно для переробки старих
уроків чи масового створення нових, коли дані вже десь підготовані
(наприклад, згенеровані іншою програмою чи мною самим у текстовому
редакторі). Дивіться example_test_input.json поряд із цим скриптом --
то приклад такого файлу з описом усіх полів.

Скрипт лежить у корені проєкту, поряд з attribution.html.
"""

import argparse
import hashlib
import json
import os
import random
import re
import sys
from dataclasses import dataclass, field

# --------------------------------------------------------------------------
# Налаштування мов
# --------------------------------------------------------------------------

# Назви мов для показу у меню вибору.
LANGUAGE_NAMES = {
    "uk": "Українська",
    "en": "Англійська",
    "de": "Німецька",
    "fr": "Французька",
    "es": "Іспанська",
    "it": "Італійська",
    "pl": "Польська",
    "pt": "Португальська",
}

ALL_LANGS = list(LANGUAGE_NAMES.keys())

# Емодзі-прапори для кожної мови, що вивчається -- додаються до назви
# уроку (title) через пробіл після тексту.
LANGUAGE_FLAGS = {
    "uk": "🇺🇦",
    "en": "🇬🇧",
    "de": "🇩🇪",
    "fr": "🇫🇷",
    "es": "🇪🇸",
    "it": "🇮🇹",
    "pl": "🇵🇱",
    "pt": "🇵🇹",
}

# Коди TTS (поле "lang" в аудіо-вправах). Якщо коду немає -- скрипт запитає
# його вручну під час роботи і більше не питатиме в межах цього запуску.
TTS_CODES = {
    "uk": "uk-ua",
    "en": "en-us",
    "de": "de-de",
    "fr": "fr-fr",
    "es": "es-es",
    "it": "it-it",
    "pl": "pl-pl",
    "pt": "pt-pt",
}


# Матриця "хто кого вчить": кожна мова вчить усі інші мови.
def languages_taught_by(native: str) -> list:
    return [l for l in ALL_LANGS if l != native]


# --------------------------------------------------------------------------
# Допоміжні функції
# --------------------------------------------------------------------------


def slugify(name: str) -> str:
    """Перетворює англійську назву уроку в slug для імені файлу/теми.

    "Animals (Simple)" -> "animals-simple"
    """
    s = name.lower()
    # Прибираємо все, що не літера/цифра/пробіл/дефіс.
    s = re.sub(r"[^a-z0-9\s-]", "", s)
    # Пробіли (у т.ч. послідовності) -> дефіс.
    s = re.sub(r"\s+", "-", s.strip())
    # Прибираємо повторні дефіси.
    s = re.sub(r"-+", "-", s).strip("-")
    return s


def test_title_with_flag(title: str, learn_lang: str) -> str:
    """Додає до назви уроку (title) прапор мови, яку ВИВЧАЮТЬ, через
    пробіл після тексту. Якщо прапора для цієї мови немає в
    LANGUAGE_FLAGS -- повертає назву без змін."""
    flag = LANGUAGE_FLAGS.get(learn_lang)
    if not flag:
        return title
    return f"{title} {flag}"


def ask(prompt: str, default: str = None) -> str:
    suffix = f" [{default}]" if default is not None else ""
    while True:
        answer = input(f"{prompt}{suffix}: ").strip()
        if not answer and default is not None:
            return default
        if answer:
            return answer
        print("  Це поле обов'язкове, спробуйте ще раз.")


def ask_optional(prompt: str) -> str:
    """Як ask(), але порожня відповідь -- це валідна відповідь (повертає '')."""
    return input(f"{prompt} (Enter, щоб пропустити): ").strip()


def ask_int(prompt: str, default: int) -> int:
    while True:
        raw = input(f"{prompt} [{default}]: ").strip()
        if not raw:
            return default
        try:
            value = int(raw)
            if value > 0:
                return value
        except ValueError:
            pass
        print("  Введіть додатне ціле число.")


def ask_yes_no(prompt: str, default: bool = True) -> bool:
    suffix = " [Y/n]" if default else " [y/N]"
    while True:
        raw = input(f"{prompt}{suffix}: ").strip().lower()
        if not raw:
            return default
        if raw in ("y", "yes", "т", "так", "y"):
            return True
        if raw in ("n", "no", "н", "ні"):
            return False
        print("  Відповідь y/n, будь ласка.")


def choose_languages() -> list:
    """Питає, для яких мов цей урок є рідним."""
    print("\nДля яких мов цей урок РІДНИЙ? (мовою, якою вже володіє учень)")
    for i, code in enumerate(ALL_LANGS, 1):
        print(f"  {i}. {LANGUAGE_NAMES[code]} ({code})")
    print(f"  0. Усі мови")
    while True:
        raw = input("Введіть номери через кому (напр. 1,3,5) або 0 для всіх: ").strip()
        if raw == "0":
            return list(ALL_LANGS)
        try:
            indices = [int(x.strip()) for x in raw.split(",") if x.strip()]
            codes = []
            for idx in indices:
                if not (1 <= idx <= len(ALL_LANGS)):
                    raise ValueError
                codes.append(ALL_LANGS[idx - 1])
            if codes:
                return codes
        except ValueError:
            pass
        print("  Невірний ввід, спробуйте ще раз.")


def get_tts_code(lang: str) -> str:
    if lang in TTS_CODES:
        return TTS_CODES[lang]
    code = ask(
        f"  Код TTS (lang) для '{LANGUAGE_NAMES.get(lang, lang)}' "
        f"не заданий, введіть (напр. xx-xx)"
    )
    TTS_CODES[lang] = code
    return code


# --------------------------------------------------------------------------
# Моделі даних
# --------------------------------------------------------------------------


@dataclass
class WordEntry:
    """Одне слово уроку: візуальний стимул (картинка АБО емодзі АБО нічого)
    + переклади на кожній learner-мові.

    Рівно одне з image_url / emoji заповнене, або обидва порожні -- тоді
    вправа 1 використовує нерідне (learn_lang) слово замість стимулу, так
    само як вправа 2, тільки без аудіо-підказки.

    photo_description/author/license стосуються лише image_url і при
    emoji/no-visual не використовуються (і не потрапляють в
    attribution.html).
    """

    image_url: str = ""
    emoji: str = ""
    photo_description: str = ""
    author: str = ""
    license: str = ""
    # lang_code -> слово цією мовою (мовою, яку вчать)
    translations: dict = field(default_factory=dict)

    @property
    def has_image(self) -> bool:
        return bool(self.image_url)

    @property
    def has_emoji(self) -> bool:
        return bool(self.emoji)

    @property
    def stimulus_kind(self) -> str:
        if self.has_image:
            return "image"
        if self.has_emoji:
            return "emoji"
        return "word"


# --------------------------------------------------------------------------
# Генерація вправ уроку
# --------------------------------------------------------------------------


def build_test_json(
    test_id_title: str,
    words: list,
    learn_lang: str,
    native_lang: str,
) -> dict:
    """Будує структуру уроку для пари (learn_lang -> native_lang)."""

    tts_code = get_tts_code(learn_lang)
    n = len(words)

    exercises = []
    for i, word in enumerate(words):
        learn_word = word.translations[learn_lang]
        native_word = word.translations[native_lang]

        # Індекси інших слів для хибних варіантів.
        other_indices = [j for j in range(n) if j != i]

        def wrong_pair(count):
            chosen = random.sample(other_indices, min(count, len(other_indices)))
            return chosen

        # Вправа 1: стимул -> вибір слова мовою, яку вчать.
        #   - є картинка: question = URL картинки (як раніше), audio=False.
        #   - немає картинки, є емодзі: question = емодзі-символ, audio=False.
        #   - немає жодного стимулу: question = саме нерідне (learn_lang)
        #     слово, без аудіо -- учень впізнає написане слово, а не вимову
        #     (аудіо-варіант уже є у вправі 2).
        wrong_idx_1 = wrong_pair(2)

        if word.has_image:
            question_1 = word.image_url
            correct_answer_1 = learn_word
            wrong_lang_for_options_1 = learn_lang
        elif word.has_emoji:
            question_1 = word.emoji
            correct_answer_1 = learn_word
            wrong_lang_for_options_1 = learn_lang
        else:
            # Немає візуального стимулу: вправа 1 має бути перекладом,
            # а не "впізнай те саме слово тією ж мовою". Напрямок
            # (рідна->нерідна чи нерідна->рідна) обираємо детерміновано
            # на основі самого слова, щоб перезапуск генератора з тими ж
            # вхідними даними не давав зайвих diff-ів.
            seed_key = f"{learn_lang}:{native_lang}:{learn_word}:{native_word}:{i}"
            native_is_question = (
                int(hashlib.sha256(seed_key.encode("utf-8")).hexdigest(), 16) % 2 == 0
            )
            if native_is_question:
                question_1 = native_word
                correct_answer_1 = learn_word
                wrong_lang_for_options_1 = learn_lang
            else:
                question_1 = learn_word
                correct_answer_1 = native_word
                wrong_lang_for_options_1 = native_lang

        options_1 = [{"value": correct_answer_1, "correct": True}]
        for j in wrong_idx_1:
            options_1.append(
                {
                    "value": words[j].translations[wrong_lang_for_options_1],
                    "correct": False,
                }
            )
        random.shuffle(options_1)

        exercises.append(
            {
                "question": question_1,
                "audio": False,
                "lang": None,
                "options": options_1,
            }
        )

        # Вправа 2: слово мовою, яку вчать (+ аудіо) -> переклад рідною.
        wrong_idx_2 = wrong_pair(2)
        options_2 = [{"value": native_word, "correct": True}]
        for j in wrong_idx_2:
            options_2.append(
                {"value": words[j].translations[native_lang], "correct": False}
            )
        random.shuffle(options_2)

        exercises.append(
            {
                "question": learn_word,
                "audio": True,
                "lang": tts_code,
                "options": options_2,
            }
        )

    test_id = f"test_{random.randint(10**12, 10**13 - 1)}_{os.urandom(3).hex()}"

    return {
        "id": test_id,
        "title": test_title_with_flag(test_id_title, learn_lang),
        "exercises": exercises,
        "type": "tests",
    }


# --------------------------------------------------------------------------
# Робота з файлами (manifest, test json, attribution.html)
# --------------------------------------------------------------------------


def write_test_file(folder: str, filename: str, data: dict):
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, filename)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print(f"  Записано урок: {path}")
    return path


def update_manifest(folder: str, filename: str):
    manifest_path = os.path.join(folder, "manifest.json")
    manifest = []
    if os.path.exists(manifest_path):
        with open(manifest_path, "r", encoding="utf-8") as f:
            try:
                manifest = json.load(f)
            except json.JSONDecodeError:
                manifest = []
    if filename not in manifest:
        manifest.append(filename)
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
    print(f"  Оновлено manifest: {manifest_path}")


def update_parent_manifests(base_folder: str, leaf_folder: str):
    """Реєструє кожну проміжну папку теми у manifest.json її батьківської
    папки, від base_folder (tests/data/{мова}, не чіпається) до
    leaf_folder (папка, де реально лежать файли уроків) включно.

    Приклад: base_folder="tests/data/uk",
             leaf_folder="tests/data/uk/Тварини/Саванна"
    -> у tests/data/uk/manifest.json з'явиться "Тварини" (якщо нема),
       у tests/data/uk/Тварини/manifest.json з'явиться "Саванна" (якщо нема).
    Якщо leaf_folder == base_folder (тема лежить прямо в мовній папці без
    вкладеності) -- робити нічого, оновлювати нема що.
    Імена папок у manifest.json не дублюються.
    """
    base_folder = os.path.normpath(base_folder)
    leaf_folder = os.path.normpath(leaf_folder)

    if leaf_folder == base_folder:
        return

    # Збираємо ланцюжок проміжних папок від base_folder до leaf_folder.
    rel = os.path.relpath(leaf_folder, base_folder)
    if rel.startswith(".."):
        # leaf_folder не є нащадком base_folder (напр. абсолютний шлях
        # поза стандартною структурою проєкту) -- піднімати батьківські
        # manifest.json нема сенсу, пропускаємо без помилки.
        return

    parts = [p for p in rel.split(os.sep) if p]

    current = base_folder
    for part in parts:
        os.makedirs(current, exist_ok=True)
        manifest_path = os.path.join(current, "manifest.json")
        manifest = []
        if os.path.exists(manifest_path):
            with open(manifest_path, "r", encoding="utf-8") as f:
                try:
                    manifest = json.load(f)
                except json.JSONDecodeError:
                    manifest = []
        if part not in manifest:
            manifest.append(part)
            with open(manifest_path, "w", encoding="utf-8") as f:
                json.dump(manifest, f, ensure_ascii=False, indent=2)
            print(f"  Оновлено manifest теми: {manifest_path} (+{part})")
        current = os.path.join(current, part)


ATTRIBUTION_MARKER_END = "<!-- LESSON_WIZARD_TOPICS_END -->"
ATTRIBUTION_MARKER_START = "<!-- LESSON_WIZARD_TOPICS_START -->"


def update_attribution_html(path: str, topic_title_en: str, words: list):
    """Додає/оновлює блок теми в attribution.html.

    Бере до уваги лише слова з картинкою (word.has_image) -- емодзі та
    слова без візуального стимулу не потребують атрибуції фото. Якщо
    жодне слово теми не має картинки, блок теми не створюється/видаляється
    (якщо раніше існував з картинками, а тепер усі прибрали -- старий блок
    лишиться; це свідомий компроміс, щоб не видаляти дані мовчки).

    Якщо файл не існує -- створює мінімальний каркас зі списком тем.
    Якщо блок з такою назвою теми вже є -- замінює його повністю.
    """
    image_words = [w for w in words if w.has_image]
    if not image_words:
        print("  (Жодне слово теми не має картинки -- attribution.html не змінюється.)")
        return

    items_html = []
    for w in image_words:
        # "Опис фото — слово" (англійською)
        en_word = w.translations.get("en", "")
        title = w.photo_description
        if en_word:
            title = f"{w.photo_description} — {en_word}"
        items_html.append(
            '\t\t\t\t\t\t\t<li class="attribution-item">\n'
            f'\t\t\t\t\t\t\t\t<p class="item-title">{escape_html(title)}</p>\n'
            f'\t\t\t\t\t\t\t\t<p class="item-meta">{escape_html(w.author)} '
            f"<span>—</span> {escape_html(w.license)}</p>\n"
            "\t\t\t\t\t\t\t</li>"
        )

    topic_block = (
        '\t\t\t\t\t<div class="attribution-topic" data-topic="'
        f'{escape_html(topic_title_en)}">\n'
        f"\t\t\t\t\t\t<h2>{escape_html(topic_title_en)}</h2>\n"
        '\t\t\t\t\t\t<ul class="attribution-list">\n'
        + "\n".join(items_html)
        + "\n\t\t\t\t\t\t</ul>\n"
        "\t\t\t\t\t</div>"
    )

    if not os.path.exists(path):
        html = _attribution_skeleton(topic_block)
        with open(path, "w", encoding="utf-8") as f:
            f.write(html)
        print(f"  Створено attribution.html: {path}")
        return

    with open(path, "r", encoding="utf-8") as f:
        html = f.read()

    topic_pattern = re.compile(
        r'\t*<div class="attribution-topic" data-topic="'
        + re.escape(topic_title_en)
        + r'">.*?</div>',
        re.DOTALL,
    )

    if topic_pattern.search(html):
        html = topic_pattern.sub(topic_block, html)
    else:
        if ATTRIBUTION_MARKER_END in html:
            html = html.replace(
                ATTRIBUTION_MARKER_END,
                topic_block + "\n\t\t\t\t" + ATTRIBUTION_MARKER_END,
            )
        else:
            # Немає маркера (ручний файл) -- додаємо перед закриттям
            # останнього .policy-doc div, якщо знайдемо; інакше перед </body>.
            insertion = topic_block + "\n"
            idx = html.rfind("</body>")
            if idx != -1:
                html = html[:idx] + insertion + html[idx:]
            else:
                html += insertion

    with open(path, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"  Оновлено attribution.html: {path}")


def escape_html(s: str) -> str:
    return (
        s.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def _attribution_skeleton(topic_block: str) -> str:
    return f"""<!DOCTYPE html>
<html lang="uk">
\t<head>
\t\t<meta charset="UTF-8">
\t\t<meta name="viewport" content="width=device-width, initial-scale=1.0, viewport-fit=cover">
\t\t<title data-i18n="library.attribution.title">Авторство зображень — Roma's Rat Games</title>
\t\t<link rel="icon" href="icons/favicon.png">
\t\t<link rel="apple-touch-icon" href="icons/apple-touch-icon.png">
\t\t<link rel="stylesheet" href="style.css">
\t\t<meta name="theme-color" content="#121212">
\t\t<script src="locales/uk.js"></script>
<script src="locales/fr.js"></script>
<script src="locales/es.js"></script>
<script src="locales/it.js"></script>
<script src="locales/pl.js"></script>
<script src="locales/pt.js"></script>
\t\t<script src="locales/en.js"></script>
\t\t<script src="locales/de.js"></script>
\t\t<script src="i18n.js"></script>
\t\t<script>I18N.detectAndLoad();</script>
\t\t<script src="nav.js"></script>
\t</head>
\t<body>
\t\t<nav>
\t\t\t<div></div>
\t\t\t<app-nav></app-nav>
\t\t</nav>
\t\t<div class="main-content">
\t\t\t<div class="hero">
\t\t\t\t<p class="hero-text" data-i18n="library.attribution.heroText">🐀 Roma's Rat Games</p>
\t\t\t\t<h1 class="page-title" data-i18n="library.attribution.pageTitle">Авторство зображень</h1>
\t\t\t\t<div class="policy-doc">
\t\t\t\t\t<p class="policy-intro" data-i18n="library.attribution.intro">
\t\t\t\t\t\tRatLessons використовує фотографії з Wikimedia Commons для ілюстрування слів в уроках. Нижче наведено перелік цих зображень із зазначенням автора та ліцензії для кожного з них, згрупований за темами уроків.
\t\t\t\t\t</p>
\t\t\t\t\t{ATTRIBUTION_MARKER_START}
\t\t\t\t\t{topic_block}
\t\t\t\t\t{ATTRIBUTION_MARKER_END}
\t\t\t\t</div>
\t\t\t</div>
\t\t</div>
\t\t<script>I18N.init();</script>
\t</body>
</html>
"""


# --------------------------------------------------------------------------
# Основний потік майстра
# --------------------------------------------------------------------------


class LessonInputError(Exception):
    """Помилка валідації пакетного (--from-file) вхідного файлу."""


def generate_test_files(
    native_langs: list,
    titles: dict,
    words: list,
    project_root: str,
    attribution_path: str,
    folders: dict = None,
    interactive: bool = True,
):
    """Спільна логіка генерації для інтерактивного та пакетного режимів.

    native_langs -- список кодів мов, для яких урок рідний.
    titles       -- {lang_code: назва уроку цією мовою}; повинна містити
                     принаймні 'en' (для attribution.html) і кожну мову,
                     яку вчитимуть у цьому запуску.
    words        -- список WordEntry з уже заповненими translations на
                     усіх потрібних мовах.
    folders      -- опціональний {native_lang_code: шлях до папки}, де
                     ключ -- РІДНА мова (та, для якої призначений урок),
                     бо папка визначається саме рідною мовою учня. Якщо
                     мови немає в словнику, береться дефолт
                     "tests/data/{native_lang_code}". В інтерактивному
                     режимі (interactive=True) відсутня папка означає, що
                     скрипт запитає її в користувача; у пакетному режимі
                     (False) завжди використовується дефолт без питань.
    """
    folders = folders or {}

    print("\n" + "=" * 60)
    print("  Генерація файлів уроків")
    print("=" * 60)

    topic_slug = slugify(titles["en"])
    print(f"  slug теми: {topic_slug}")

    for native in native_langs:
        taught = languages_taught_by(native)
        for learn in taught:
            if learn == native:
                continue
            print(f"\n[{LANGUAGE_NAMES[learn]} -> рідна {LANGUAGE_NAMES[native]}]")
            test_title = titles.get(learn, titles["en"])
            test_data = build_test_json(
                test_title, words, learn_lang=learn, native_lang=native
            )

            # Ім'я файлу: {тема}-{рідна}-{вчать}.json -- спочатку РІДНА
            # мова, потім та, яку вчать. Папка -- за рідною мовою (бо
            # урок призначений саме для носіїв цієї мови).
            filename = f"{topic_slug}-{native}-{learn}.json"
            default_folder = f"tests/data/{native}"

            if native in folders:
                folder = folders[native]
            elif interactive:
                folder = ask(
                    f"  Папка для {filename} "
                    f"(відносно кореня проєкту або абсолютний шлях)",
                    default=default_folder,
                )
            else:
                folder = default_folder

            if not os.path.isabs(folder):
                folder = os.path.join(project_root, folder)

            write_test_file(folder, filename, test_data)
            update_manifest(folder, filename)

            # Якщо тема лежить у вкладеній папці (напр.
            # tests/data/uk/Тварини/Саванна), реєструємо кожен рівень
            # вкладеності у manifest.json його батьківської папки, щоб не
            # доводилось дописувати це вручну.
            base_folder = os.path.join(project_root, "tests", "data", native)
            update_parent_manifests(base_folder, folder)

    # Оновити attribution.html (спільний, одна тема = одне фото-набір;
    # слова без картинки пропускаються всередині функції).
    update_attribution_html(attribution_path, titles["en"], words)

    print("\nГотово! Усі уроки та attribution.html оновлено.")


def run_interactive():
    print("=" * 60)
    print("  Майстер створення уроків — RatLessons (ручний режим)")
    print("=" * 60)

    project_root = os.path.dirname(os.path.abspath(__file__))
    attribution_path = os.path.join(project_root, "attribution.html")

    # 1. Для яких мов урок рідний -> зібрати набір мов, що вчать.
    native_langs = choose_languages()
    learn_langs = set()
    for native in native_langs:
        learn_langs.update(languages_taught_by(native))
    learn_langs = sorted(learn_langs)

    print(f"\nРідні мови: {', '.join(LANGUAGE_NAMES[c] for c in native_langs)}")
    print(f"Мови, які вчитимуться: {', '.join(LANGUAGE_NAMES[c] for c in learn_langs)}")

    # Потрібні переклади і для мов, що вчать (learn_langs), і для самих
    # рідних мов (native_langs) -- бо в кожній парі (native -> learn)
    # відповіді даються рідною мовою, яка не завжди входить у learn_langs
    # (напр. якщо рідна лише 'de', а вчить лише 'en', то 'de' теж треба
    # для перекладу). Також гарантуємо 'en', бо attribution.html завжди
    # англійською.
    translation_langs = sorted(set(learn_langs) | set(native_langs) | {"en"})

    # 2. Кількість слів.
    word_count = ask_int("\nКількість слів в уроці", 10)

    # 3. Назва уроку кожною мовою, яку вчать (+ англійською для attribution,
    #    якщо англійська не в списку).
    print("\nВведіть назву уроку кожною мовою, яку вчать:")
    titles = {}
    for lang in learn_langs:
        titles[lang] = ask(f"  Назва уроку ({LANGUAGE_NAMES[lang]})")
    if "en" not in titles:
        titles["en"] = ask("  Назва уроку (Англійська, для файлу attribution)")

    # 4. Для кожного слова: стимул (картинка/емодзі/нічого) + переклади.
    words = []
    print(f"\nТепер введіть {word_count} слів:")
    for i in range(1, word_count + 1):
        print(f"\n-- Слово {i}/{word_count} --")
        image_url = ask_optional("  URL картинки")
        emoji = ""
        photo_description = ""
        author = ""
        license_ = ""
        if image_url:
            photo_description = ask(
                "  Короткий опис фото (англійською, для attribution)"
            )
            author = ask("  Автор фото")
            license_ = ask("  Ліцензія")
        else:
            emoji = ask_optional(
                "  Емодзі для цього слова (якщо теж немає -- буде показано "
                "саме слово замість картинки/емодзі)"
            )

        translations = {}
        for lang in translation_langs:
            translations[lang] = ask(f"  Слово ({LANGUAGE_NAMES[lang]})")

        words.append(
            WordEntry(
                image_url=image_url,
                emoji=emoji,
                photo_description=photo_description,
                author=author,
                license=license_,
                translations=translations,
            )
        )

    generate_test_files(
        native_langs,
        titles,
        words,
        project_root,
        attribution_path,
        folders=None,
        interactive=True,
    )


# --------------------------------------------------------------------------
# Пакетний режим (--from-file)
# --------------------------------------------------------------------------


def _require(d: dict, key: str, context: str):
    if key not in d:
        raise LessonInputError(f"{context}: відсутнє обов'язкове поле '{key}'")
    return d[key]


def load_test_input(path: str):
    """Читає та валідує пакетний JSON-файл. Повертає (native_langs, titles,
    words, folders) або кидає LessonInputError з описом проблеми.

    Кожне слово в 'words' повинно мати РІВНО ОДНЕ з полів 'image_url' /
    'emoji' заповненим непорожнім рядком, або ЖОДНОГО з них (тоді вправа 1
    покаже саме нерідне слово замість візуального стимулу). Якщо заповнені
    обидва -- це помилка вхідних даних (неоднозначно, який стимул мався на
    увазі). 'photo_description' / 'author' / 'license' обов'язкові лише
    якщо є 'image_url'."""

    if not os.path.exists(path):
        raise LessonInputError(f"Файл не знайдено: {path}")

    with open(path, "r", encoding="utf-8") as f:
        try:
            data = json.load(f)
        except json.JSONDecodeError as e:
            raise LessonInputError(f"Файл не є валідним JSON: {e}")

    native_langs = _require(data, "native_langs", "корінь файлу")
    if not isinstance(native_langs, list) or not native_langs:
        raise LessonInputError(
            '\'native_langs\' має бути непорожнім списком кодів мов, напр. ["uk", "en"]'
        )
    for lang in native_langs:
        if lang not in ALL_LANGS:
            raise LessonInputError(
                f"'native_langs' містить невідомий код мови '{lang}'. "
                f"Допустимі: {', '.join(ALL_LANGS)}"
            )

    # Яких мов будуть вчити при цьому наборі native_langs.
    learn_langs = set()
    for native in native_langs:
        learn_langs.update(languages_taught_by(native))
    learn_langs = sorted(learn_langs)
    translation_langs = sorted(set(learn_langs) | set(native_langs) | {"en"})

    titles = _require(data, "titles", "корінь файлу")
    if not isinstance(titles, dict):
        raise LessonInputError("'titles' має бути об'єктом {код_мови: назва}")
    if "en" not in titles:
        raise LessonInputError(
            "'titles' обов'язково повинна містити 'en' (потрібно для attribution.html)"
        )
    for lang in learn_langs:
        if lang not in titles:
            raise LessonInputError(
                f"'titles' не містить назви уроку для мови '{lang}' "
                f"({LANGUAGE_NAMES.get(lang, lang)}), яку буде вчити хтось "
                f"із обраних native_langs={native_langs}"
            )

    folders = data.get("folders", {})
    if folders and not isinstance(folders, dict):
        raise LessonInputError("'folders' має бути об'єктом {код_мови: шлях}")
    for lang in folders:
        if lang not in ALL_LANGS:
            raise LessonInputError(f"'folders' містить невідомий код мови '{lang}'")

    raw_words = _require(data, "words", "корінь файлу")
    if not isinstance(raw_words, list) or not raw_words:
        raise LessonInputError("'words' має бути непорожнім списком слів")

    words = []
    for i, raw_word in enumerate(raw_words, 1):
        ctx = f"words[{i}] (слово #{i})"
        if not isinstance(raw_word, dict):
            raise LessonInputError(f"{ctx}: елемент має бути об'єктом")

        image_url = str(raw_word.get("image_url", "")).strip()
        emoji = str(raw_word.get("emoji", "")).strip()

        if image_url and emoji:
            raise LessonInputError(
                f"{ctx}: задані і 'image_url', і 'emoji' -- вкажіть лише "
                f"один візуальний стимул (або жодного)"
            )

        photo_description = ""
        author = ""
        license_ = ""
        if image_url:
            photo_description = str(
                _require(raw_word, "photo_description", ctx)
            ).strip()
            author = str(_require(raw_word, "author", ctx)).strip()
            license_ = str(_require(raw_word, "license", ctx)).strip()

        translations = _require(raw_word, "translations", ctx)

        if not isinstance(translations, dict):
            raise LessonInputError(f"{ctx}: 'translations' має бути об'єктом")

        for lang in translation_langs:
            if lang not in translations or not str(translations[lang]).strip():
                raise LessonInputError(
                    f"{ctx}: бракує перекладу для мови '{lang}' "
                    f"({LANGUAGE_NAMES.get(lang, lang)}). "
                    f"Потрібні переклади на: {', '.join(translation_langs)}"
                )

        words.append(
            WordEntry(
                image_url=image_url,
                emoji=emoji,
                photo_description=photo_description,
                author=author,
                license=license_,
                translations={k: str(v).strip() for k, v in translations.items()},
            )
        )

    return native_langs, titles, words, folders


def run_from_file(path: str, exit_on_error: bool = True):
    print("=" * 60)
    print("  Майстер створення уроків — RatLessons (пакетний режим)")
    print(f"  Файл: {path}")
    print("=" * 60)

    try:
        native_langs, titles, words, folders = load_test_input(path)
    except LessonInputError as e:
        print(f"\nПомилка у вхідному файлі: {e}", file=sys.stderr)
        if exit_on_error:
            sys.exit(1)
        raise

    learn_langs = set()
    for native in native_langs:
        learn_langs.update(languages_taught_by(native))
    learn_langs = sorted(learn_langs)

    print(f"\nРідні мови: {', '.join(LANGUAGE_NAMES[c] for c in native_langs)}")
    print(f"Мови, які вчитимуться: {', '.join(LANGUAGE_NAMES[c] for c in learn_langs)}")
    print(f"Кількість слів: {len(words)}")

    project_root = os.path.dirname(os.path.abspath(__file__))
    attribution_path = os.path.join(project_root, "attribution.html")

    generate_test_files(
        native_langs,
        titles,
        words,
        project_root,
        attribution_path,
        folders=folders,
        interactive=False,
    )


def run_from_folder(folder: str):
    """Пакетний режим для цілої папки: бере кожен *.json у ній (не рекурсивно,
    без прихованих файлів) і прогонює його через run_from_file(), як у
    --from-file. Якщо один файл падає з помилкою -- друкує її й переходить
    до наступного, а наприкінці завершує процес з кодом 1, якщо хоч один
    файл не вдався."""

    print("=" * 60)
    print("  Майстер створення уроків — RatLessons (пакетний режим, папка)")
    print(f"  Папка: {folder}")
    print("=" * 60)

    if not os.path.isdir(folder):
        print(f"\nПомилка: папку не знайдено: {folder}", file=sys.stderr)
        sys.exit(1)

    json_files = sorted(
        f
        for f in os.listdir(folder)
        if f.lower().endswith(".json") and not f.startswith(".")
    )

    if not json_files:
        print(f"\nУ папці немає жодного .json файлу: {folder}", file=sys.stderr)
        sys.exit(1)

    print(f"\nЗнайдено файлів: {len(json_files)}")
    for f in json_files:
        print(f"  - {f}")

    failed = []
    for i, filename in enumerate(json_files, 1):
        path = os.path.join(folder, filename)
        print(f"\n{'#' * 60}")
        print(f"  [{i}/{len(json_files)}] {filename}")
        print(f"{'#' * 60}")
        try:
            run_from_file(path, exit_on_error=False)
        except LessonInputError:
            failed.append(filename)
            continue
        except Exception as e:  # noqa: BLE001 -- продовжуємо батч попри будь-яку помилку
            print(f"\nНеочікувана помилка у файлі {filename}: {e}", file=sys.stderr)
            failed.append(filename)
            continue

    print(f"\n{'=' * 60}")
    print(
        f"  Підсумок: {len(json_files) - len(failed)}/{len(json_files)} файлів оброблено успішно"
    )
    if failed:
        print("  З помилками:")
        for f in failed:
            print(f"    - {f}")
    print("=" * 60)

    if failed:
        sys.exit(1)


def main():
    parser = argparse.ArgumentParser(
        description="Майстер створення уроків для RatLessons."
    )
    parser.add_argument(
        "--from-file",
        metavar="PATH",
        help="Шлях до JSON-файлу з готовими даними уроку (пакетний режим, "
        "без інтерактивних питань). Див. example_test_input.json.",
    )
    parser.add_argument(
        "--from-folder",
        metavar="PATH",
        help="Шлях до папки з JSON-файлами (кожен обробляється так само, "
        "як при --from-file). Береться кожен *.json у папці (без "
        "рекурсії), по черзі; якщо один файл падає з помилкою -- скрипт "
        "друкує її і переходить до наступного.",
    )
    args = parser.parse_args()

    if args.from_file and args.from_folder:
        parser.error("Вкажіть лише один з --from-file / --from-folder, не обидва.")

    if args.from_folder:
        run_from_folder(args.from_folder)
        return

    if args.from_file:
        run_from_file(args.from_file)
        return

    print("Запустити з готового JSON-файлу чи заповнити вручну?")
    use_file = ask_yes_no("Є готовий JSON-файл з даними уроку?", default=False)
    if use_file:
        path = ask("Шлях до JSON-файлу")
        run_from_file(path)
    else:
        run_interactive()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\nПерервано користувачем.")
        sys.exit(1)
