"""Робота із зображеннями-еталонами: скріншот елемента з буфера обміну -> PNG у base64."""
from __future__ import annotations

import base64
import io
from typing import Optional

MAX_B64_CHARS = 4_000_000        # ~3 МБ: більші еталони роблять шаблон важким


def to_b64(picture) -> str:
    """Об'єкт PIL.Image -> PNG у base64."""
    buffer = io.BytesIO()
    picture.save(buffer, format="PNG")
    return base64.b64encode(buffer.getvalue()).decode("ascii")


def grab_clipboard() -> tuple[Optional[str], str]:
    """(base64, "") або (None, пояснення), якщо в буфері обміну немає зображення."""
    try:
        from PIL import Image, ImageGrab
    except ImportError:
        return None, "Не встановлено Pillow. Виконай: pip install -r requirements.txt"
    try:
        data = ImageGrab.grabclipboard()
    except Exception as error:
        return None, f"Не вдалося прочитати буфер обміну: {type(error).__name__}: {error}"
    if isinstance(data, list):            # у буфері скопійований файл (Провідник)
        data = data[0] if data else None
        if isinstance(data, str):
            try:
                data = Image.open(data)
                data.load()
            except Exception:
                data = None
    if data is None or not hasattr(data, "save"):
        return None, ("У буфері обміну немає зображення. Зроби скріншот елемента "
                      "(Win + Shift + S) і натисни Ctrl + V.")
    encoded = to_b64(data)
    if len(encoded) > MAX_B64_CHARS:
        return None, "Зображення завелике. Виріж лише сам елемент (кнопку, значок, напис)."
    return encoded, ""


def image_size(image_b64: str) -> Optional[tuple[int, int]]:
    try:
        from PIL import Image
        with Image.open(io.BytesIO(base64.b64decode(image_b64))) as picture:
            return picture.size
    except Exception:
        return None
