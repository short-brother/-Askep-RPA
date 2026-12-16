"""Запис дій користувача в послідовність Action (чиста логіка, без pynput - тому тестується).

Правила:
* клік лівою кнопкою -> «Клацання»; затиснув в одному місці й відпустив далеко -> «Перенесення»;
* набраний підряд текст -> одна дія «Вставлення» (у позицію останнього кліку,
  а сам клік у цьому разі не дублюється);
* службові клавіші (Backspace, Enter, Tab, стрілки, F-клавіші...) і комбінації з Ctrl/Alt/Win
  -> «Натискання клавіші»;
* Win + V (історія буфера обміну) з наступним вибором елемента кліком (або Enter) записується
  не як натискання й клік, а як «Вставлення» тексту, який реально опинився в полі.
"""
from __future__ import annotations

import threading
from typing import Callable, Optional

from app.models import (ACTION_CLICK, ACTION_DRAG, ACTION_KEY, ACTION_PASTE, Action,
                        normalize_key)

MODIFIERS = ("ctrl", "alt", "win", "shift")
_ORDER = {"ctrl": 0, "alt": 1, "shift": 2, "win": 3}


class Recorder:
    def __init__(self, position: Optional[Callable[[], tuple[int, int]]] = None,
                 drag_threshold: int = 8,
                 clipboard: Optional[Callable[[], str]] = None,
                 on_history_pick: Optional[Callable[[], None]] = None):
        self._lock = threading.RLock()
        self._clipboard = clipboard
        self._on_history_pick = on_history_pick     # просить сесію прочитати буфер із невеликою затримкою
        self._history = False                       # відкрита історія буфера (Win + V)
        self._history_anchor: Optional[tuple[int, int]] = None
        self._history_text = ""                     # що вставили з історії (щоб не дублювати Ctrl + V)
        self.actions: list[Action] = []
        self._position = position or (lambda: (0, 0))
        self._threshold = drag_threshold
        self._press: Optional[tuple[int, int]] = None
        self._text = ""
        self._text_xy: Optional[tuple[int, int]] = None
        self._held: set[str] = set()
        self._last_click_index: Optional[int] = None   # індекс кліку, що йде одразу перед текстом

    # ---------------------------------------------------------------- миша
    def _mouse_press(self, x: int, y: int) -> None:
        self._flush_text()
        self._press = (int(x), int(y))

    def _mouse_release(self, x: int, y: int) -> None:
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
    def _modifier(self, name: str, down: bool) -> None:
        if name not in MODIFIERS:
            return
        (self._held.add if down else self._held.discard)(name)

    def _char(self, ch: str) -> None:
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

    def _named(self, name: str) -> None:
        """Службова клавіша: backspace, enter, tab, left, f5 ..."""
        key = normalize_key(name)
        if key is None:
            return
        self._combo(key)

    def _combo(self, key: str) -> None:
        self._flush_text()
        if self._history_combo(key):
            return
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

    def _flush_text(self) -> None:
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

    def _finish(self) -> list[Action]:
        self._flush_text()
        return self.actions


    # ------------------------------------------------- історія буфера обміну (Win + V)
    def _history_combo(self, key: str) -> bool:
        """True, якщо натискання клавіші оброблено як частину роботи з історією буфера."""
        if key == "v" and "win" in self._held and not (self._held & {"ctrl", "alt"}):
            self._start_history()
            return True
        if self._history:
            if key in ("enter",):
                self._request_history_pick()
            elif key == "esc":
                self._history = False                  # історію закрито без вибору
            return True                                # стрілки, Tab тощо під час вибору не записуємо
        if key == "v" and self._history_text and self._held & {"ctrl"} \
                and not (self._held & {"alt", "win"}):
            self._history_text = ""                    # Ctrl + V одразу після вибору з історії - вже враховано
            return True
        if key == "v" and "ctrl" in self._held and not (self._held & {"alt", "win"}) \
                and self._paste_from_clipboard():
            return True
        self._history_text = ""
        return False

    def _paste_from_clipboard(self) -> bool:
        """Ctrl + V -> «Вставлення» з текстом, який лежить у буфері (і вставиться в поле)."""
        text = ""
        if self._clipboard is not None:
            try:
                text = self._clipboard() or ""
            except Exception:
                text = ""
        if not text:
            return False                           # у буфері не текст - лишається звичайною клавішею
        i = self._last_click_index
        if i is not None and i == len(self.actions) - 1:
            click = self.actions.pop()             # клік по полю зливається зі вставленням
            x, y = click.x, click.y
        else:
            x, y = self._position()
        self.actions.append(Action(type=ACTION_PASTE, text=text, x=x, y=y))
        self._last_click_index = None
        return True

    def _start_history(self) -> None:
        i = self._last_click_index
        if i is not None and i == len(self.actions) - 1:
            click = self.actions.pop()                 # клік по полю зливається з наступним вставленням
            self._history_anchor = (click.x, click.y)
        else:
            self._history_anchor = self._position()
        self._last_click_index = None
        self._history = True
        self._history_text = ""

    def _request_history_pick(self) -> None:
        if self._on_history_pick is not None:
            self._on_history_pick()                    # сесія викличе resolve_history після паузи
        else:
            self._resolve_history()

    def _resolve_history(self) -> None:
        if not self._history:
            return
        self._history = False
        text = ""
        if self._clipboard is not None:
            try:
                text = self._clipboard() or ""
            except Exception:
                text = ""
        if text:
            x, y = self._history_anchor or self._position()
            self.actions.append(Action(type=ACTION_PASTE, text=text, x=x, y=y))
            self._history_text = text
        self._last_click_index = None

    # --------------------------------------------------------- публічний інтерфейс (під замком)
    def mouse_press(self, x: int, y: int) -> None:
        with self._lock:
            if self._history:
                return
            self._mouse_press(x, y)

    def mouse_release(self, x: int, y: int) -> None:
        with self._lock:
            if self._history:
                self._press = None
                self._request_history_pick()          # клік по елементу історії
                return
            self._mouse_release(x, y)

    def modifier(self, name: str, down: bool) -> None:
        with self._lock:
            self._modifier(name, down)

    def char(self, ch: str) -> None:
        with self._lock:
            if self._history:
                return
            if not (self._held & {"ctrl", "alt", "win"}):
                self._history_text = ""
            self._char(ch)

    def named(self, name: str) -> None:
        with self._lock:
            self._named(name)

    def flush_text(self) -> None:
        with self._lock:
            self._flush_text()

    def resolve_history(self) -> None:
        with self._lock:
            self._resolve_history()

    def finish(self) -> list[Action]:
        with self._lock:
            return self._finish()
