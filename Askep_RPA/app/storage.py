"""Читання та запис файлів: бібліотека шаблонів і локальні налаштування."""
from __future__ import annotations

import json
import os
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from app import config
from app.models import Library


class StorageError(Exception):
    """Зрозуміла людині помилка читання/запису файлу."""


def _write_json_atomically(path: Path, data: dict) -> None:
    """Спочатку пишемо у тимчасовий файл і лише потім підміняємо - щоб не втратити дані."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    try:
        temp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temp, path)
    except OSError as error:
        raise StorageError(f"Не вдалося записати файл {path}: {error}") from error


def _library_from_data(data) -> Library:
    """Приймає і наш формат, і «голий» список шаблонів, і один шаблон."""
    if isinstance(data, list):
        return Library.from_dict({"templates": data})
    if isinstance(data, dict):
        if "templates" in data:
            return Library.from_dict(data)
        if "actions" in data or "children" in data:      # файл з одним шаблоном
            return Library.from_dict({"templates": [data]})
        return Library.from_dict(data)
    raise ValueError("очікувався список або об'єкт JSON")


def load_library(path: Path) -> Library:
    path = Path(path)
    if not path.exists():
        return Library()
    try:
        text = path.read_text(encoding="utf-8-sig")      # utf-8-sig: Блокнот Windows додає BOM
        if not text.strip():
            return Library()                              # порожній файл = порожній перелік
        return _library_from_data(json.loads(text))
    except (OSError, ValueError, TypeError, AttributeError) as error:
        backup = path.with_name(path.name + ".bak")
        try:
            shutil.copy2(path, backup)
        except OSError:
            backup = None
        extra = f" Копію збережено як {backup.name}." if backup else ""
        raise StorageError(f"Файл шаблонів {path.name} не вдалося прочитати ({error}).{extra}") from error


def save_library(path: Path, library: Library) -> None:
    _write_json_atomically(Path(path), library.to_dict())


@dataclass
class Settings:
    control_mode: str = config.MODE_EMERGENCY
    batch_size: int = 1
    library_path: str = ""
    delay_ms: int = 350            # затримка між діями, мілісекунд
    delay_unit: str = "ms"         # у чому її показувати в налаштуваннях: "ms" або "s"

    @property
    def delay_seconds(self) -> float:
        return max(0, self.delay_ms) / 1000

    def library_file(self) -> Path:
        return Path(self.library_path) if self.library_path else config.DEFAULT_LIBRARY

    def to_dict(self) -> dict:
        return {"control_mode": self.control_mode, "batch_size": self.batch_size,
                "library_path": self.library_path, "delay_ms": self.delay_ms,
                "delay_unit": self.delay_unit}


def load_settings(path: Optional[Path] = None) -> Settings:
    path = Path(path or config.SETTINGS_FILE)
    settings = Settings()
    if not path.exists():
        return settings
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return settings  # пошкоджені налаштування - просто починаємо з типових
    if data.get("control_mode") in (config.MODE_EMERGENCY, config.MODE_MANUAL):
        settings.control_mode = data["control_mode"]
    try:
        settings.batch_size = max(1, int(data.get("batch_size", 1)))
    except (TypeError, ValueError):
        settings.batch_size = 1
    settings.library_path = str(data.get("library_path") or "")
    try:
        settings.delay_ms = max(0, int(data.get("delay_ms", settings.delay_ms)))
    except (TypeError, ValueError):
        pass
    if data.get("delay_unit") in ("ms", "s"):
        settings.delay_unit = data["delay_unit"]
    return settings


def save_settings(settings: Settings, path: Optional[Path] = None) -> None:
    _write_json_atomically(Path(path or config.SETTINGS_FILE), settings.to_dict())
