"""Глобальні клавіші: F8 (зупинка), Space / F7 (пропустити), Shift + Space (пропустити лише
дочірню дію) і Enter (старт / продовження)."""
from __future__ import annotations

import logging
import sys
import threading
from typing import Callable

log = logging.getLogger(__name__)

VK_RETURN, VK_SPACE, VK_SHIFT, VK_LSHIFT, VK_RSHIFT = 0x0D, 0x20, 0x10, 0xA0, 0xA1
VK_RSHIFT = 0xA1
LLKHF_INJECTED = 0x10            # подію створила програма (pyautogui), а не людина
WM_KEYDOWN, WM_KEYUP, WM_SYSKEYDOWN, WM_SYSKEYUP = 0x0100, 0x0101, 0x0104, 0x0105

SKIP_NONE, SKIP_PLAIN, SKIP_SHIFT = 0, 1, 2


class KeyWatcher:
    """Слухає клавіатуру в усій системі (навіть коли вікно Askep RPA згорнуте)."""

    def __init__(self, on_stop: Callable[[], None]):
        self._on_stop = on_stop
        self._enter = threading.Event()
        self._skip = SKIP_NONE
        self._skip_lock = threading.Lock()
        self._armed = False        # True лише поки ми чекаємо Enter
        self._active = False       # True, поки йде виконання (тоді Space не потрапляє у вікно-ціль)
        self._shift = False
        self._swallow_up: set[int] = set()   # які відпускання клавіш треба сховати
        self._listener = None

    # ------------------------------------------------------------------ запуск слухача
    def start(self) -> None:
        from pynput import keyboard
        self._keyboard = keyboard
        windows = sys.platform == "win32"

        def on_press(key):
            if key in (keyboard.Key.shift, keyboard.Key.shift_l, keyboard.Key.shift_r):
                self._shift = True
            elif key == keyboard.Key.f8:
                self._on_stop()
            elif key == keyboard.Key.f7:
                self._request_skip()
            elif key == keyboard.Key.space and self._active and not windows:
                self._request_skip()          # у Windows Space обробляє фільтр (він бачить «injected»)
            elif key == keyboard.Key.enter and self._armed and not windows:
                self._enter.set()

        def on_release(key):
            if key in (keyboard.Key.shift, keyboard.Key.shift_l, keyboard.Key.shift_r):
                self._shift = False

        kwargs = {}
        if windows:
            kwargs["win32_event_filter"] = self._win_filter
        self._listener = keyboard.Listener(on_press=on_press, on_release=on_release, **kwargs)
        self._listener.daemon = True
        self._listener.start()
        log.info("Слухач клавіатури запущено (F8 - стоп, Space/F7 - пропуск, Enter - далі)")

    def _request_skip(self) -> None:
        with self._skip_lock:
            self._skip = SKIP_SHIFT if self._shift else SKIP_PLAIN
        log.info("Запит на пропуск: %s", "Shift+Space" if self._shift else "Space/F7")

    def _win_filter(self, msg, data):
        """Поки чекаємо Enter (або йде виконання - для Space), НЕ пропускаємо ці клавіші у програму
        під курсором. suppress_event() працює через виняток - його не можна «ковтати» try/except."""
        down = msg in (WM_KEYDOWN, WM_SYSKEYDOWN)
        up = msg in (WM_KEYUP, WM_SYSKEYUP)
        code = data.vkCode
        if code in (VK_SHIFT, VK_LSHIFT, VK_RSHIFT):
            if down:
                self._shift = True
            elif up:
                self._shift = False
            return True
        injected = bool(getattr(data, "flags", 0) & LLKHF_INJECTED)
        if code == VK_RETURN:
            if down and self._armed and not injected:
                self._enter.set()
                self._swallow_up.add(code)
                self._listener.suppress_event()
            elif up and code in self._swallow_up:
                self._swallow_up.discard(code)      # відпускання тієї ж клавіші теж ховаємо
                self._listener.suppress_event()
        elif code == VK_SPACE and not injected:
            if down and self._active:
                self._request_skip()
                self._swallow_up.add(code)
                self._listener.suppress_event()
            elif up and code in self._swallow_up:
                self._swallow_up.discard(code)
                self._listener.suppress_event()
        return True

    # ------------------------------------------------------------------ для виконавця
    def set_active(self, active: bool) -> None:
        self._active = active
        if not active:
            self.clear_skip()

    def clear_skip(self) -> None:
        with self._skip_lock:
            self._skip = SKIP_NONE

    def consume_skip(self) -> int:
        """SKIP_NONE / SKIP_PLAIN (Space, F7) / SKIP_SHIFT (Shift + Space); прапорець скидається."""
        with self._skip_lock:
            kind, self._skip = self._skip, SKIP_NONE
        return kind

    def stop(self) -> None:
        if self._listener is not None:
            self._listener.stop()

    def wait_enter(self, cancel: threading.Event) -> bool:
        """Чекає Enter. True - натиснули; False - скасовано (Стоп / F8)."""
        self._enter.clear()
        self._armed = True
        try:
            while not cancel.is_set():
                if self._enter.wait(0.05):
                    return True
            return False
        finally:
            self._armed = False
