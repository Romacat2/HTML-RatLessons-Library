#!/usr/bin/env python3
"""
Рахує кількість папок і файлів у вказаній папці (рекурсивно), ігноруючи
задані назви файлів/папок (наприклад, manifest.json).

Інтерактивний запуск:  python3 count_lessons.py
                       (запитає папку і що ігнорувати)
З аргументами:         python3 count_lessons.py ШЛЯХ --ignore manifest.json
                       python3 count_lessons.py ШЛЯХ --ignore manifest.json .DS_Store
"""

import argparse
import os
import sys


def count(root: str, ignore: set):
    """Рекурсивно обходить root, пропускаючи файли й папки, чиї ІМЕНА
    (не шляхи) входять у ignore. Повертає (кількість_папок, кількість_файлів).
    Сама коренева папка root у кількість папок не входить -- рахуються лише
    вкладені."""

    folders = 0
    files = 0

    for current_dir, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in ignore]
        folders += len(dirnames)
        files += sum(1 for f in filenames if f not in ignore)

    return folders, files


def main():
    parser = argparse.ArgumentParser(
        description="Рахує кількість папок і файлів у папці (рекурсивно)."
    )
    parser.add_argument(
        "folder",
        nargs="?",
        help="Папка для підрахунку. Якщо не вказано -- буде запитано.",
    )
    parser.add_argument(
        "--ignore",
        nargs="*",
        default=None,
        metavar="NAME",
        help="Імена файлів/папок, які ігнорувати (напр. manifest.json). "
        "Якщо не вказано -- буде запитано.",
    )
    args = parser.parse_args()

    folder = args.folder
    if not folder:
        folder = input("Папка для підрахунку: ").strip()

    if args.ignore is not None:
        ignore = set(args.ignore)
    else:
        raw = input(
            "Що ігнорувати (назви через пробіл, напр. manifest.json; Enter -- нічого): "
        ).strip()
        ignore = set(raw.split()) if raw else set()

    if not os.path.isdir(folder):
        print(f"Помилка: папку не знайдено: {folder}", file=sys.stderr)
        sys.exit(1)

    folders, files = count(folder, ignore)

    print(f"\nПапок:  {folders}")
    print(f"Файлів: {files}")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\nПерервано користувачем.")
        sys.exit(1)
