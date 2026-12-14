"""Запис дій користувача в послідовність Action (чиста логіка, без pynput - тому тестується).

Правила:
* клік лівою кнопкою -> «Клацання»; затиснув в одному місці й відпустив далеко -> «Перенос»;
* набраний підряд текст -> одна дія «Вставлення» (у позицію останнього кліку,
  а сам клік у цьому разі не дублюється);
* службові клавіші (Backspace, Enter, Tab, стрілки, F-клавіші...) і комбінації з Ctrl/Alt/Win
  -> «Натискання клавіші».
"""
from __future__ import annotations

from typing import Callable, Optional

from app.models import (ACTION_CLICK, ACTION_DRAG, ACTION_KEY, ACTION_PASTE, Action,
                        normalize_key)

MODIFIERS = ("ctrl", "alt", "win", "shift")
_ORDER = {"ctrl": 0, "alt": 1, "shift": 2, "win": 3}


class Recorder:
    def __init__(self, position: Optional[Callable[[], tuple[int, int]]] = None,
                 drag_threshold: int = 8):
        self.actions: list[Action] = []
        self._position = position or (lambda: (0, 0))
        self._threshold = drag_threshold
        self._press: Optional[tuple[int, int]] = None
        self._text = ""
        self._text_xy: Optional[tuple[int, int]] = None
        self._held: set[str] = set()
        self._last_click_index: Optional[int] = None   # індекс кліку, що йде одразу перед текстом

    # ---------------------------------------------------------------- миша
    def mouse_press(self, x: int, y: int) -> None:
        self.flush_text()
        self._press = (int(x), int(y))

    def mouse_release(self, x: int, y: int) -> None:
        if self._press is None:
            return
        px, py = self._press
        self._press = None
        x, y = int(x), int(y)
        if abs(x - px) > self._threshold or abs(y - py) > self._threshold:
            self.actions.append(Action(type=ACTION_DRAG, x=px, y=py, x2=x, y2=y))
            self._last_click_index = None
        else:
            self.actions.append(Action(type=ACTION_CLICK, x=px, y=py))
            self._last_click_index = len(self.actions) - 1

    # ----------------------------------------------------------- клавіатура
    def modifier(self, name: str, down: bool) -> None:
        if name not in MODIFIERS:
            return
        (self._held.add if down else self._held.discard)(name)

    def char(self, ch: str) -> None:
        """Друкований символ (літера, цифра, знак, пробіл)."""
        if not ch:
            return
        shortcut = self._held & {"ctrl", "alt", "win"}
        if shortcut and shortcut != {"ctrl", "alt"}:      # ctrl+alt = AltGr: це текст
            self._combo(ch.lower())
            return
        if not self._text:
            self._text_xy = self._text_position()
        self._text += ch

    def named(self, name: str) -> None:
        """Службова клавіша: backspace, enter, tab, left, f5 ..."""
        key = normalize_key(name)
        if key is None:
            return
        self._combo(key)

    def _combo(self, key: str) -> None:
        self.flush_text()
        parts = sorted(self._held, key=_ORDER.get) + [key]
        name = normalize_key("+".join(parts)) if key != "+" else "+".join(parts[:-1] + ["+"])
        if name is None:
            return
        self.actions.append(Action(type=ACTION_KEY, key=name))
        self._last_click_index = None

    # --------------------------------------------------------------- підсумок
    def _text_position(self) -> tuple[int, int]:
        """Де «стоїть» курсор тексту: у точці останнього кліку, інакше - під мишею."""
        i = self._last_click_index
        if i is not None and i == len(self.actions) - 1:
            click = self.actions[i]
            return click.x, click.y
        return self._position()

    def flush_text(self) -> None:
        if not self._text:
            return
        x, y = self._text_xy or self._position()
        i = self._last_click_index
        if i is not None and i == len(self.actions) - 1:
            self.actions.pop()                # клік зливається з вставленням у ту саму точку
        self.actions.append(Action(type=ACTION_PASTE, text=self._text, x=x, y=y))
        self._text = ""
        self._text_xy = None
        self._last_click_index = None

    def finish(self) -> list[Action]:
        self.flush_text()
        return self.actions
