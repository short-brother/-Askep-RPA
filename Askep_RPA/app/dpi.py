"""Робить програму «DPI-aware» на Windows.

Без цього при масштабі екрана 125% / 150% координати, які бачить Tk (маркери),
і координати, якими клікає pyautogui, розійдуться. Викликати треба ДО створення
будь-яких вікон - тому main.py викликає це першим рядком.
"""
import sys


def make_dpi_aware() -> None:
    if sys.platform != "win32":
        return
    try:
        import ctypes
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)   # окремо для кожного монітора
        except Exception:
            ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass  # не вдалося - працюємо як є
