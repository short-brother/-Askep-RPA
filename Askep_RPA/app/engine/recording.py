"""Запис дій користувача через pynput (мишa + клавіатура). Логіка - у recorder.py."""
from __future__ import annotations

import threading
from typing import Callable

from app.engine.recorder import Recorder
from app.models import Action

START_DELAY = 1.0      # пауза перед записом: не записуємо клік по кнопці «Записати» і згортання вікна

_NAME_MAP = {
    "page_up": "pageup", "page_down": "pagedown", "caps_lock": "capslock",
    "num_lock": "numlock", "scroll_lock": "scrolllock", "print_screen": "printscreen",
    "cmd": "win", "cmd_l": "win", "cmd_r": "win",
}
_MODIFIER_NAMES = {"ctrl": "ctrl", "ctrl_l": "ctrl", "ctrl_r": "ctrl",
                   "alt": "alt", "alt_l": "alt", "alt_r": "alt",
                   "shift": "shift", "shift_l": "shift", "shift_r": "shift",
                   "cmd": "win", "cmd_l": "win", "cmd_r": "win"}


class RecordingSession:
    def __init__(self, on_stop: Callable[[], None]):
        self._on_stop = on_stop
        self._active = False
        self._mouse = None
        self._keyboard = None
        self._recorder: Recorder | None = None

    def start(self) -> None:
        from pynput import keyboard, mouse
        controller = mouse.Controller()
        self._recorder = Recorder(position=lambda: tuple(controller.position))
        self._kb = keyboard

        def on_click(x, y, button, pressed):
            if not self._active or button != mouse.Button.left:
                return
            (self._recorder.mouse_press if pressed else self._recorder.mouse_release)(x, y)

        self._mouse = mouse.Listener(on_click=on_click)
        self._keyboard = keyboard.Listener(on_press=self._on_press, on_release=self._on_release)
        for listener in (self._mouse, self._keyboard):
            listener.daemon = True
            listener.start()
        threading.Timer(START_DELAY, self._arm).start()

    def _arm(self) -> None:
        self._active = True

    # ------------------------------------------------------------ клавіатура
    def _on_press(self, key) -> None:
        kb = self._kb
        if key == kb.Key.f8:                 # F8 завершує запис і сама не записується
            self._on_stop()
            return
        if not self._active:
            return
        name = getattr(key, "name", None)
        if name is not None:                 # службова клавіша (Key.*)
            if name in _MODIFIER_NAMES:
                self._recorder.modifier(_MODIFIER_NAMES[name], True)
            elif name == "space":
                self._recorder.char(" ")
            elif name == "alt_gr":
                pass
            else:
                self._recorder.named(_NAME_MAP.get(name, name))
            return
        ch = self._char_of(key)
        if ch:
            self._recorder.char(ch)

    def _on_release(self, key) -> None:
        name = getattr(key, "name", None)
        if name in _MODIFIER_NAMES:
            self._recorder.modifier(_MODIFIER_NAMES[name], False)

    def _char_of(self, key) -> str:
        """Символ клавіші. При затиснутому Ctrl/Alt Windows віддає керівні символи -
        тоді береться віртуальний код клавіші (літера/цифра)."""
        held = self._recorder._held & {"ctrl", "alt", "win"}
        vk = getattr(key, "vk", None)
        if held and vk is not None:
            if 0x30 <= vk <= 0x39 or 0x41 <= vk <= 0x5A:
                return chr(vk).lower()
        ch = getattr(key, "char", None)
        if ch and ch.isprintable():
            return ch
        if vk is not None and 0x60 <= vk <= 0x69:    # цифри цифрової клавіатури
            return str(vk - 0x60)
        return ""

    def stop(self) -> list[Action]:
        self._active = False
        for listener in (self._mouse, self._keyboard):
            if listener is not None:
                listener.stop()
        return self._recorder.finish() if self._recorder else []
