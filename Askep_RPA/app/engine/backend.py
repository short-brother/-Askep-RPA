"""«Руки» програми: те, що реально рухає мишею й вставляє текст.

Окремий клас потрібен, щоб решту коду можна було перевіряти без реального екрана
(у тестах підставляється підробний бекенд).
"""
from __future__ import annotations

import base64
import io
import logging
import sys
import time
from typing import Optional

from app import config
from app.models import ACTION_CLICK, ACTION_CONDITION, ACTION_DRAG, ACTION_KEY, ACTION_PASTE, Action, normalize_key


log = logging.getLogger(__name__)


class BackendError(Exception):
    pass


class Backend:
    """Інтерфейс: що вміє виконавець."""

    def screen_size(self) -> tuple[int, int]:
        raise NotImplementedError

    def click(self, x: int, y: int) -> None:
        raise NotImplementedError

    def paste(self, x: int, y: int, text: str) -> None:
        raise NotImplementedError

    def drag(self, x1: int, y1: int, x2: int, y2: int) -> None:
        raise NotImplementedError

    def key(self, key: str) -> None:
        raise NotImplementedError

    def locate(self, image_b64: str, confidence: Optional[float] = None) -> Optional[tuple[int, int]]:
        """Центр зображення на екрані або None, якщо його зараз не видно."""
        raise NotImplementedError

    def run(self, action: Action, at: Optional[tuple[int, int]] = None) -> None:
        """Виконує одну дію відповідно до її типу. at - знайдені за зображенням координати."""
        x, y = at if at is not None else (action.x, action.y)
        if action.type == ACTION_CLICK:
            self.click(x, y)
        elif action.type == ACTION_PASTE:
            if not action.text.strip():
                raise BackendError("Дія «Вставлення» не має тексту: нічого вставляти "
                                   "(відкрий дію й впиши текст).")
            self.paste(x, y, action.text)
        elif action.type == ACTION_DRAG:
            self.drag(action.x, action.y, action.x2, action.y2)
        elif action.type == ACTION_KEY:
            name = normalize_key(action.key)
            if name is None:
                raise BackendError(f"Невідома клавіша «{action.key}»")
            self.key(name)
        elif action.type == ACTION_CONDITION:
            return                          # умову обробляє Runner: сама вона нічого не натискає
        else:
            raise BackendError(f"Невідомий тип дії: {action.type}")


_MODIFIER_CODES = {"ctrl": 0x11, "alt": 0x12, "shift": 0x10, "win": 0x5B}


def _virtual_key(name: str) -> int:
    """Віртуальний код клавіші для модифікаторів, латинських літер і цифр; 0 - невідомо."""
    name = name.lower()
    if name in _MODIFIER_CODES:
        return _MODIFIER_CODES[name]
    if len(name) == 1 and (name.isascii() and name.isalnum()):
        return ord(name.upper())
    return 0


def _send_virtual_keys(codes: list[int]) -> None:
    """Затискає клавіші по черзі, а потім відпускає у зворотному порядку (SendInput-подібно, через keybd_event)."""
    import ctypes
    user32 = ctypes.windll.user32
    pressed = []
    try:
        for code in codes:
            user32.keybd_event(code, user32.MapVirtualKeyW(code, 0), 0, 0)
            pressed.append(code)
            time.sleep(0.03)
    finally:
        for code in reversed(pressed):                 # модифікатори не залипнуть навіть при збої
            user32.keybd_event(code, user32.MapVirtualKeyW(code, 0), 0x0002, 0)
            time.sleep(0.01)


def _same_text(a: str, b: str) -> bool:
    return (a or "").replace("\r\n", "\n") == (b or "").replace("\r\n", "\n")


class PyAutoGuiBackend(Backend):
    _pictures: dict = {}                 # розпаковані зображення (щоб не декодувати base64 щоразу)

    def __init__(self):
        try:
            import pyautogui
            import pyperclip
        except ImportError as error:
            raise BackendError(
                "Не встановлено pyautogui або pyperclip. Виконай: pip install -r requirements.txt"
            ) from error
        self._gui = pyautogui
        self._clip = pyperclip
        pyautogui.PAUSE = 0.05
        pyautogui.FAILSAFE = True  # курсор у верхньому лівому куті екрана = аварійна зупинка

    def locate(self, image_b64: str, confidence: Optional[float] = None) -> Optional[tuple[int, int]]:
        picture = self._pictures.get(image_b64)
        if picture is None:                              # розпаковуємо зображення лише один раз
            try:
                from PIL import Image
                picture = Image.open(io.BytesIO(base64.b64decode(image_b64)))
                picture.load()
            except Exception as error:
                raise BackendError(f"Не вдалося прочитати збережене зображення: {error}") from error
            if len(self._pictures) >= 16:
                self._pictures.clear()
            self._pictures[image_b64] = picture
        try:
            try:
                point = self._gui.locateCenterOnScreen(
                    picture, confidence=confidence if confidence is not None else config.CONFIDENCE)
            except (NotImplementedError, TypeError):    # без opencv-python параметра confidence немає
                point = self._gui.locateCenterOnScreen(picture)
        except Exception as error:
            if type(error).__name__ == "ImageNotFoundException":
                return None                              # у нових версіях pyautogui «не знайдено» - виняток
            raise
        return None if point is None else (int(round(point[0])), int(round(point[1])))

    def screen_size(self) -> tuple[int, int]:
        size = self._gui.size()
        return int(size[0]), int(size[1])

    def click(self, x: int, y: int) -> None:
        self._gui.moveTo(x, y, duration=config.MOVE_DURATION)
        self._gui.click()

    def paste(self, x: int, y: int, text: str) -> None:
        """Клік у полі -> текст у буфер обміну (перевіряємо, що він там) -> Ctrl + V.
        Раніше текст міг не вставлятись, якщо буфер обміну тимчасово був зайнятий іншою програмою
        або поле ще не встигло отримати фокус, а дія мовчки обмежувалась кліком."""
        self.click(x, y)
        time.sleep(config.PASTE_DELAY)               # поле має отримати фокус
        self._set_clipboard(text)
        log.info("Вставлення: %d символів у точці (%s, %s)", len(text), x, y)
        self._send_combo(["ctrl", "v"])               # за кодом клавіші, а не за літерою розкладки
        time.sleep(config.AFTER_PASTE_DELAY)          # даємо програмі прочитати буфер

    def _set_clipboard(self, text: str) -> None:
        last_error = None
        for attempt in range(1, config.CLIPBOARD_RETRIES + 1):
            try:
                self._clip.copy(text)                # через буфер обміну - так працює й українська
                time.sleep(0.05)
                if _same_text(self._clip.paste(), text):
                    return
                last_error = "у буфері лежить інший текст"
            except Exception as error:               # pyperclip: буфер зайнятий іншою програмою
                last_error = f"{type(error).__name__}: {error}"
            log.warning("Буфер обміну: спроба %d не вдалась (%s)", attempt, last_error)
            time.sleep(0.15 * attempt)
        raise BackendError(f"Не вдалося покласти текст у буфер обміну ({last_error}). "
                           "Закрий програми, що стежать за буфером, і спробуй ще раз.")

    def key(self, key: str) -> None:
        parts = ["+"] if key == "+" else [p for p in key.split("+") if p] or ["+"]
        if key.endswith("++"):
            parts = key[:-2].split("+") + ["+"]
        if len(parts) > 1:
            self._send_combo(parts)        # комбінація: ctrl+a
        else:
            self._gui.press(parts[0])

    def _send_combo(self, parts: list[str]) -> None:
        """Комбінація клавіш. У Windows літери натискаються за ВІРТУАЛЬНИМ КОДОМ: pyautogui шукає літеру
        в розкладці, яка була активна під час запуску, і з українською розкладкою Ctrl + V «не спрацьовував»."""
        codes = [_virtual_key(p) for p in parts] if sys.platform == "win32" else None
        if codes and all(codes):
            try:
                _send_virtual_keys(codes)
                return
            except Exception:
                log.warning("Не вдалося надіслати клавіші за кодом, пробую pyautogui", exc_info=True)
        self._gui.hotkey(*parts)

    def drag(self, x1: int, y1: int, x2: int, y2: int) -> None:
        self._gui.moveTo(x1, y1, duration=config.MOVE_DURATION)
        self._gui.mouseDown()
        try:
            self._gui.moveTo(x2, y2, duration=config.DRAG_DURATION)
        finally:
            self._gui.mouseUp()        # кнопку відпускаємо завжди, навіть при збої
