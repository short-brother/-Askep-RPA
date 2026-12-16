"""Символ натиснутої клавіші з урахуванням РОЗКЛАДКИ активного вікна (Windows).

Слухач pynput працює у власному потоці й бачить розкладку цього потоку (зазвичай англійську),
тому під час запису кирилиця перетворювалась на латиницю. Тут розкладка береться з вікна,
у якому користувач друкує, і символ обчислюється через ToUnicodeEx. Поза Windows або при
помилці повертається порожній рядок - тоді працює звичайний символ від pynput.
"""
from __future__ import annotations

import sys

_VK_SHIFT, _VK_CONTROL, _VK_MENU, _VK_CAPITAL = 0x10, 0x11, 0x12, 0x14
_PRESSED_KEYS = (0x10, 0xA0, 0xA1, 0x11, 0xA2, 0xA3, 0x12, 0xA4, 0xA5)


def char_from_event(vk: int, scan: int) -> str:
    if sys.platform != "win32":
        return ""
    try:
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        user32.GetForegroundWindow.restype = wintypes.HWND
        user32.GetKeyboardLayout.restype = wintypes.HKL if hasattr(wintypes, "HKL") else ctypes.c_void_p
        window = user32.GetForegroundWindow()
        thread = user32.GetWindowThreadProcessId(window, None)
        layout = user32.GetKeyboardLayout(thread)
        state = (ctypes.c_ubyte * 256)()
        for key in _PRESSED_KEYS:
            if user32.GetAsyncKeyState(key) & 0x8000:
                state[key] = 0x80
        if user32.GetKeyState(_VK_CAPITAL) & 1:
            state[_VK_CAPITAL] = 1
        buffer = ctypes.create_unicode_buffer(8)
        # 0x4 - не змінювати стан «мертвих» клавіш системи (Windows 10 1607+)
        count = user32.ToUnicodeEx(vk, scan, state, buffer, len(buffer) - 1, 0x4, layout)
        if count <= 0:
            return ""
        return buffer.value[:count]
    except Exception:
        return ""
