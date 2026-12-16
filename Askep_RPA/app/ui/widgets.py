"""Дрібні повторювані елементи інтерфейсу: квадратні кнопки, картка з «біркою», Старт/Стоп."""
from __future__ import annotations

import itertools

import flet as ft

from app.ui import theme
from app.ui.compat import (Icons, border_all, center, center_left, margin_only, pad_sym)


def square_button(icon, color, border_color, on_click, tooltip="", size=30, icon_size=18):
    """Квадратна кнопка із заокругленими кутами (олівець, кошик, «+», око)."""
    return ft.Container(
        content=ft.Icon(icon, color=color, size=icon_size),
        width=size, height=size, alignment=center(),
        border=border_all(2 if border_color == theme.RED else 1.5, border_color),
        border_radius=7, on_click=on_click, tooltip=tooltip or None, ink=True,
    )


def plus_button(on_click, tooltip="Додати"):
    return square_button(Icons.ADD, theme.BLUE, theme.GRAY, on_click, tooltip)


def edit_button(on_click, tooltip="Редагувати"):
    return square_button(Icons.EDIT, theme.TEXT, theme.GRAY, on_click, tooltip)


def delete_button(on_click, tooltip="Видалити"):
    return square_button(Icons.DELETE_OUTLINE, theme.RED, theme.RED, on_click, tooltip)


def check_button(selected: bool, on_click, tooltip=""):
    """Квадрат із заокругленими кутами: хрестик усередині = шаблон відмічено для виконання."""
    return ft.Container(
        content=ft.Icon(Icons.CLOSE, color=theme.BLUE, size=20) if selected else None,
        width=30, height=30, alignment=center(),
        border=border_all(2 if selected else 1.5, theme.BLUE if selected else theme.GRAY),
        border_radius=7, on_click=on_click, tooltip=tooltip or None, ink=True)


def text_button(label, on_click, color=theme.BLUE, width=None, compact=False):
    """Світла кнопка з заокругленими кутами («+ Додати шаблон», «← Назад», «Зберегти»)."""
    return ft.Container(
        content=ft.Text(label, color=color, size=12 if compact else 13,
                        weight=ft.FontWeight.BOLD),
        width=width,
        padding=pad_sym(horizontal=14 if compact else 22, vertical=5 if compact else 9),
        bgcolor=theme.LIGHT, border_radius=16,
        shadow=ft.BoxShadow(blur_radius=4, color="#33000000", offset=ft.Offset(0, 2)),
        on_click=on_click, ink=True, alignment=center(),
    )


def tag(text: str):
    """Біла «бирка» на верхній рамці картки: «Шаблон 1.2», «Дія 3»."""
    return ft.Container(
        content=ft.Text(text, size=11, color=theme.TEXT),
        bgcolor="white", border=border_all(1, theme.GRAY),
        padding=pad_sym(horizontal=8, vertical=1),
    )


def tag_pair(first: str, second: str):
    """Бирка для переносу: два об'єднані квадрати «[1|2»."""
    def cell(text):
        return ft.Container(content=ft.Text(text, size=11, color=theme.TEXT),
                            bgcolor="white", border=border_all(1, theme.GRAY),
                            padding=pad_sym(horizontal=8, vertical=1))
    return ft.Row([cell(first), cell(second)], spacing=0)


def framed_card(width, height, content, tag_control, selected=False, on_click=None):
    """Картка з круглими кутами й биркою, що «сидить» на верхній рамці."""
    card = ft.Container(
        content=content, left=0, top=10, right=0, bottom=0 if height else None,
        border=border_all(2 if selected else 1.5, theme.BLUE if selected else theme.GRAY),
        border_radius=10, padding=pad_sym(horizontal=14, vertical=0),
        bgcolor="white", on_click=on_click,
    )
    tag_control.left = 14
    tag_control.top = 0
    return ft.Container(width=width, height=height,
                        content=ft.Stack([card, tag_control]))


def dot(color):
    return ft.Container(width=14, height=14, bgcolor=color, border_radius=7)


BUTTON_H = 40          # однакова висота «Тестовий запуск» і «Старт \\ Стоп»


class StartStop:
    """Кнопки «Тестовий запуск 🟡» (лише в редакторі) і «Старт 🟢\\ Стоп 🔴» у правому нижньому куті."""

    def __init__(self, on_start, on_stop, on_test=None):
        self._start_label = ft.Text("Старт", size=14, color=theme.TEXT, weight=ft.FontWeight.BOLD)
        self._stop_label = ft.Text("Стоп", size=14, color=theme.TEXT, weight=ft.FontWeight.BOLD)
        start = ft.Container(content=ft.Row([self._start_label, dot(theme.GREEN)], spacing=6),
                             on_click=on_start, ink=True, padding=pad_sym(6, 4),
                             border_radius=6, tooltip="Запустити (далі натисни Enter)")
        stop = ft.Container(content=ft.Row([self._stop_label, dot(theme.STOP_RED)], spacing=6),
                            on_click=on_stop, ink=True, padding=pad_sym(6, 4),
                            border_radius=6, tooltip="Зупинити (також клавіша F8)")
        main_box = ft.Container(
            content=ft.Row([start, ft.Text("\\", size=16, color=theme.TEXT, weight=ft.FontWeight.BOLD), stop], spacing=2),
            bgcolor=theme.PEACH, border=border_all(1, "black"), border_radius=8,
            padding=pad_sym(horizontal=8, vertical=0), height=BUTTON_H, alignment=center())
        self.test_box = ft.Container(
            content=ft.Row([ft.Text("Тестовий запуск", size=14, color=theme.TEXT, weight=ft.FontWeight.BOLD),
                            dot(theme.YELLOW)], spacing=8),
            bgcolor=theme.PEACH, border=border_all(1, "black"), border_radius=8, ink=True,
            padding=pad_sym(horizontal=12, vertical=0), height=BUTTON_H, alignment=center(),
            visible=False, on_click=on_test,
            tooltip="Виконати лише виділені дії (відміть їх хрестиком праворуч від карток)")
        self.control = ft.Container(
            content=ft.Row([self.test_box, main_box], spacing=12,
                           vertical_alignment=ft.CrossAxisAlignment.CENTER),
            right=24, bottom=16)

    def set_test_visible(self, visible: bool) -> None:
        self.test_box.visible = visible
        try:
            self.control.update()
        except Exception:
            pass

    def set_running(self, running: bool) -> None:
        pass                                  # підписи завжди жирні (за побажанням), стан видно за мітками й напису внизу


def dots_button(on_click, active=False, tooltip="Налаштування дії"):
    """Три вертикальні крапки справа від картки дії."""
    return ft.Container(
        content=ft.Icon(Icons.MORE_VERT, color=theme.TEXT if active else theme.GRAY, size=24),
        width=28, height=36, alignment=center(), border_radius=8, ink=True,
        bgcolor=theme.PEACH if active else None, on_click=on_click, tooltip=tooltip)


def image_view(b64: str, width: int, height: int):
    """Зображення з base64 (у різних версіях Flet параметр називається по-різному)."""
    fit = None
    for holder, name in (("BoxFit", "CONTAIN"), ("ImageFit", "CONTAIN")):
        fit = getattr(getattr(ft, holder, None), name, None)
        if fit is not None:
            break
    for kwargs in ({"src_base64": b64}, {"src": b64}):
        try:
            extra = {"fit": fit} if fit is not None else {}
            return ft.Image(width=width, height=height, **kwargs, **extra)
        except TypeError:
            continue
    return ft.Container(width=width, height=height)


def handles_supported() -> bool:
    return (getattr(ft, "ReorderableDragHandle", None) is not None
            or getattr(ft, "ReorderableDraggable", None) is not None)


def drag_handle(index: int):
    """Символ ≡, за який перетягують рядок у ReorderableListView."""
    icon = ft.Container(content=ft.Icon(Icons.DRAG_HANDLE, color=theme.GRAY, size=22),
                        width=26, height=36, alignment=center(),
                        tooltip="Перетягни, щоб змінити порядок")
    for name, kwargs in (("ReorderableDragHandle", {}),
                         ("ReorderableDraggable", {"index": index})):
        cls = getattr(ft, name, None)
        if cls is not None:
            try:
                return cls(content=icon, **kwargs)
            except Exception:
                continue
    return icon


_key_counter = itertools.count(1)


def item_key(base: str) -> str:
    """Ключ елемента списку, унікальний для кожної перебудови. Якщо ключі повторюються між старим і новим
    деревом, Flet «латає» старі елементи замість створення нових, і частина шаблонів лишається невидимою,
    хоча місце під них у списку є (так виглядали «стрибаючі» шаблони)."""
    return f"{base}#{next(_key_counter)}"


def _ignore_scroll(e) -> None:
    return None


def reorderable(items, on_reorder, height):
    """Список з перестановкою; висота відома заздалегідь (усі рядки мають фіксовану висоту)."""
    view = ft.ReorderableListView(
        controls=items, on_reorder=on_reorder,
        show_default_drag_handles=not handles_supported(), height=max(1, height))
    for name, value in (("auto_scroll_if_necessary", False), ("primary", False)):
        try:                      # вкладений список не повинен сам прокручуватись і зміщувати перелік
            setattr(view, name, value)
        except Exception:
            pass
    try:
        # власний контролер прокрутки: інакше вкладений список чіпляється до головного (PrimaryScrollController),
        # ділить із ним зміщення - і шаблони «їздять» вниз-вгору
        view.on_scroll = _ignore_scroll
    except Exception:
        pass
    return view


def reorderable_scroll(items, on_reorder, header=None, footer=None):
    """Список, який сам прокручується (під час перетягування біля краю він гортається).
    header / footer - нерухомі частини до й після рядків. Повертає None, якщо ця версія Flet
    не підтримує header / footer: тоді викликач збирає старий варіант (список у колонці)."""
    try:
        view = ft.ReorderableListView(
            controls=items, on_reorder=on_reorder, header=header, footer=footer, expand=True,
            show_default_drag_handles=not handles_supported())
    except TypeError:
        return None
    return view
