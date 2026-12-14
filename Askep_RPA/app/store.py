"""Папка templates: кожен материнський шаблон (разом з дочірніми) - окремий файл з його назвою.

templates/
    К10.2 Запальні хвороби.json     <- діючі шаблони
    Видалені/                       <- звичайне видалення переносить файл сюди (можна повернути)
    Резерв/                         <- копії старих файлів, які програма розклала по шаблонах
"""
from __future__ import annotations

import json
import os
import re
import shutil
import time
from pathlib import Path
from typing import Optional

from app.models import Library, Template, new_id, walk_actions
from app.storage import StorageError, _library_from_data

DELETED_DIR = "Видалені"
BACKUP_DIR = "Резерв"
LEGACY_NAME = "templates.json"
_BAD_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
             *(f"LPT{i}" for i in range(1, 10))}


def safe_filename(name: str, fallback: str = "Шаблон") -> str:
    """Назва шаблону -> допустима назва файлу Windows (без розширення)."""
    text = _BAD_CHARS.sub(" ", name or "")
    text = re.sub(r"\s+", " ", text).strip(" .")
    text = text[:80].strip(" .")
    if not text:
        text = fallback
    if text.upper() in _RESERVED:
        text += "_"
    return text


def renew_ids(template: Template) -> None:
    """Нові id для шаблону, його дочірніх і всіх дій (щоб копія не плутались з оригіналом)."""
    for node in template.walk():
        node.id = new_id()
        for action in walk_actions(node.actions):
            action.id = new_id()


class TemplateStore:
    def __init__(self, folder: Path):
        self.folder = Path(folder)
        self.paths: dict[str, Path] = {}      # id материнського шаблону -> його файл

    @property
    def deleted_dir(self) -> Path:
        return self.folder / DELETED_DIR

    @property
    def backup_dir(self) -> Path:
        return self.folder / BACKUP_DIR

    # ------------------------------------------------------------------ допоміжне
    def _unique_path(self, directory: Path, name: str, taken: Optional[Path] = None) -> Path:
        base = safe_filename(name)
        candidate = directory / f"{base}.json"
        n = 2
        while candidate.exists() and candidate != taken:
            candidate = directory / f"{base} ({n}).json"
            n += 1
        return candidate

    _written: dict = {}                  # шлях -> останній записаний текст (щоб не переписувати незмінене)

    @classmethod
    def _write(cls, path: Path, roots: list[Template], order: int = 0) -> None:
        data = Library(roots).to_dict()
        data["order"] = order
        text = json.dumps(data, ensure_ascii=False, indent=2)
        key = str(path)
        if cls._written.get(key) == text and path.exists():
            return                       # файл уже містить саме це - диск не чіпаємо
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_name(path.name + ".tmp")
        try:
            temp.write_text(text, encoding="utf-8")
            os.replace(temp, path)
            cls._written[key] = text
        except OSError as error:
            raise StorageError(f"Не вдалося записати файл {path.name}: {error}") from error

    @staticmethod
    def _read(path: Path) -> tuple[list[Template], int]:
        text = path.read_text(encoding="utf-8-sig")
        if not text.strip():
            return [], 0
        data = json.loads(text)
        library = _library_from_data(data)
        order = data.get("order", 0) if isinstance(data, dict) else 0
        screen = library.screen
        if screen:                       # старий формат: розмір екрана був на весь файл
            for root in library.templates:
                if root.screen is None:
                    root.screen = screen
        return library.templates, order if isinstance(order, int) else 0

    # ------------------------------------------------------------------ завантаження
    def load_all(self) -> tuple[list[Template], list[str]]:
        """Читає всі файли папки. Повертає (шаблони, повідомлення про файли, які не вдалось прочитати).
        Такі файли програма не чіпає й ніколи не перезаписує."""
        self.paths = {}
        roots: list[tuple[int, str, Template]] = []
        errors: list[str] = []
        if not self.folder.exists():
            self.folder.mkdir(parents=True, exist_ok=True)
            return [], errors
        for path in sorted(self.folder.glob("*.json")):
            try:
                templates, order = self._read(path)
            except (OSError, ValueError, TypeError, AttributeError) as error:
                errors.append(f"{path.name}: {error}")
                continue
            if not templates:
                continue
            if len(templates) > 1 or path.name.lower() == LEGACY_NAME:
                try:
                    templates = self._split_legacy(path, templates, order)
                except StorageError as error:
                    errors.append(str(error))
                    continue
                for index, root in enumerate(templates):
                    roots.append((order * 1000 + index, root.name, root))
                continue
            root = templates[0]
            self.paths[root.id] = path
            roots.append((order, root.name, root))
        roots.sort(key=lambda item: (item[0], item[1].lower()))
        return [root for _, _, root in roots], errors

    def _split_legacy(self, path: Path, templates: list[Template], order: int) -> list[Template]:
        """Файл з кількома шаблонами (або старий templates.json) -> по файлу на шаблон."""
        for index, root in enumerate(templates):
            target = self._unique_path(self.folder, root.name)
            self._write(target, [root], order * 1000 + index)
            self.paths[root.id] = target
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        backup = self._unique_path(self.backup_dir, path.stem)
        shutil.move(str(path), str(backup))
        return templates

    # ------------------------------------------------------------------ збереження
    def save_all(self, roots: list[Template]) -> None:
        """Записує кожен материнський шаблон у файл з його назвою (перейменовує, якщо змінилась назва)."""
        for order, root in enumerate(roots):
            current = self.paths.get(root.id)
            wanted_name = safe_filename(root.name)
            if current is None or current.stem != wanted_name and \
                    not re.fullmatch(re.escape(wanted_name) + r" \(\d+\)", current.stem):
                target = self._unique_path(self.folder, root.name, taken=current)
            else:
                target = current
            self._write(target, [root], order)
            if current is not None and current != target and current.exists():
                current.unlink()
            self.paths[root.id] = target

    # ------------------------------------------------------------------ видалення
    def _archive(self, roots: list[Template], name: str) -> Path:
        target = self._unique_path(self.deleted_dir, name)
        self._write(target, roots)
        return target

    def archive_root(self, root: Template) -> Path:
        """Звичайне видалення материнського шаблону: файл переїжджає в «Видалені»."""
        path = self.paths.pop(root.id, None)
        if path is not None and path.exists():
            self.deleted_dir.mkdir(parents=True, exist_ok=True)
            target = self._unique_path(self.deleted_dir, root.name)
            shutil.move(str(path), str(target))
            return target
        return self._archive([root], root.name)

    def archive_subtree(self, template: Template) -> Path:
        """Звичайне видалення дочірнього шаблону: його копія (з нащадками) іде в «Видалені»."""
        return self._archive([template], template.name)

    def delete_root_file(self, root: Template) -> None:
        """Остаточне видалення материнського шаблону: файл зникає з диска."""
        path = self.paths.pop(root.id, None)
        if path is not None and path.exists():
            path.unlink()

    # ------------------------------------------------------------------ додавання з файлу
    def import_file(self, source: Path, existing_ids: set[str]) -> list[Template]:
        """Додає шаблони з довільного файлу до проєкту (копіює в папку templates).
        Файл із папки «Видалені» при цьому переїжджає (це повернення шаблону)."""
        source = Path(source)
        templates, _ = self._read(source)
        if not templates:
            raise StorageError(f"У файлі {source.name} немає шаблонів.")
        added = []
        for root in templates:
            if any(node.id in existing_ids for node in root.walk()):
                renew_ids(root)                    # той самий шаблон додають удруге - це копія
            existing_ids.update(node.id for node in root.walk())
            added.append(root)
        return added

    def finish_import(self, source: Path) -> None:
        """Після успішного додавання: файл з «Видалені» прибирається (шаблон повернуто)."""
        try:
            if Path(source).resolve().parent == self.deleted_dir.resolve():
                Path(source).unlink()
        except OSError:
            pass
