"""Керування власним вікном через Windows API (надійніше, ніж лише властивість Flet).

Flet змінює `minimized` лише коли значення змінилось у його моделі, а воно могло розійтись зі станом
справжнього вікна (користувач сам розгорнув чи згорнув його). Тоді вікно програми лишалось на екрані й
дії виконувались по ньому, а не по цільовому вікні. Тут вікно згортається й повертається напряму.
Поза Windows усі функції нічого не роблять.
"""
from __future__ import annotations

import sys
import time

_SW_MINIMIZE, _SW_RESTORE = 6, 9


def _user32():
    if sys.platform != "win32":
        return None
    import ctypes
    return ctypes.windll.user32


def _find(title: str):
    user32 = _user32()
    if user32 is None:
        return None
    hwnd = user32.FindWindowW(None, title)
    return hwnd or None


def _foreground_title() -> str:
    user32 = _user32()
    if user32 is None:
        return ""
    import ctypes
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return ""
    buffer = ctypes.create_unicode_buffer(256)
    user32.GetWindowTextW(hwnd, buffer, 255)
    return buffer.value


def minimize(title: str) -> bool:
    """Згортає вікно з таким заголовком. True, якщо вікно знайдено."""
    hwnd = _find(title)
    if hwnd is None:
        return False
    _user32().ShowWindow(hwnd, _SW_MINIMIZE)
    return True


def restore(title: str) -> bool:
    hwnd = _find(title)
    if hwnd is None:
        return False
    user32 = _user32()
    user32.ShowWindow(hwnd, _SW_RESTORE)
    user32.SetForegroundWindow(hwnd)
    return True


def is_foreground(title: str) -> bool:
    return bool(title) and _foreground_title() == title


def ensure_hidden(title: str, wait: float = 1.0) -> bool:
    """Якщо вікно програми зараз на передньому плані - згортає його й чекає, поки фокус перейде далі.
    Повертає True, якщо довелось згортати."""
    if not is_foreground(title):
        return False
    deadline = time.monotonic() + wait
    while is_foreground(title) and time.monotonic() < deadline:
        minimize(title)
        time.sleep(0.1)
    time.sleep(0.15)                      # цільове вікно встигає отримати фокус
    return True
