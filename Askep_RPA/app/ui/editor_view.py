"""Вікно редагування шаблону: стовпчик квадратів-дій, ≡ для перестановки, маркери на екрані."""
from __future__ import annotations

import logging

import flet as ft

from app import imaging
from app.models import (ACTION_CLICK, ACTION_DRAG, ACTION_KEY, ACTION_PASTE,
                        ACTION_SHORT_TITLES, ACTION_TITLES, CONTROL_MANUAL, LOCATOR_IMAGE,
                        LOCATOR_MARKER, Action, Template, find_action_list, move_action, move_group,
                        normalize_key, restrict_tree, slot_numbers,
                        walk_actions)
from app.ui import theme, widgets
from app.ui.compat import Icons, border_all, center, pad_only, pad_sym

log = logging.getLogger(__name__)

CARD_MAX = 440         # ширина картки дії (мінімалістичний вигляд: вужча за попередню)
CARD_MIN = 330
GUTTER = 56
IND = 30               # відступ дочірньої дії (гілки)
DOTS_W = 34            # три крапки праворуч від картки
MENU_W = 204           # ширина меню дії (праворуч від крапок)
MENU_IMAGE_H = 96      # висота рядка дії, коли відкрито меню способу «зображення»
PANEL_W = 392          # скільки місця займає панель налаштувань, коли вона відкрита


class EditorView:
    def __init__(self, app, original: Template, number: str):
        self.app = app
        self.original = original
        self.number = number
        # працюємо з копією: «Назад» без збереження нічого не псує
        self.name = original.name
        self.actions: list[Action] = [a.copy() for a in original.actions]
        if not self.actions:
            self.actions.append(Action())            # від початку доступний лише квадрат 1
        self.dirty = False
        self.renaming = not original.name
        self.type_open: set[str] = set()              # у яких дій розкрито «Тип»
        self.visible: set[str] = set()                # у яких дій показано маркер (око)
        self._marker_seen: dict[str, tuple] = {}      # які маркери вже створені (щоб не слати зайвих завдань)
        self.menu_open: set[str] = set()              # у яких дій відкрито меню (три крапки)
        self.checked: set[str] = set()                # виділені дії (для тестового запуску)
        self.image_target: str | None = None          # дія, для якої відкрито вікно зображення
        self.image_message = ""
        self.scroll_px = 0
        self.body = ft.Column(spacing=0, scroll=ft.ScrollMode.AUTO, expand=True)
        try:
            self.body.on_scroll = self._on_scroll
        except Exception:
            pass

    @property
    def card_w(self) -> int:
        """Ширина карток: підлаштовується під ширину вікна й під панель налаштувань."""
        page_w, _ = self.app.page_size()
        panel = PANEL_W if self.app.settings_panel.control.visible else 0
        free = page_w - 22 - GUTTER - DOTS_W - 24 - panel
        if not panel:
            free -= MENU_W            # меню справа від крапок має вміщатись у вікні
        return max(CARD_MIN, min(CARD_MAX, free))

    @property
    def row_w(self) -> int:
        return GUTTER + self.card_w + DOTS_W + MENU_W

    # ------------------------------------------------------------ каркас вікна
    def build(self) -> ft.Control:
        top = ft.Row(
            [widgets.text_button("←  Назад", lambda e: self.app.leave_editor()),
             ft.Row([widgets.text_button("Показати всі", lambda e: self.show_all(),
                                         color=theme.TEXT, compact=True),
                     widgets.text_button("Приховати всі", lambda e: self.hide_all(),
                                         color=theme.TEXT, compact=True),
                     widgets.text_button("Зберегти", lambda e: self.app.save_editor()),
                     widgets.square_button(Icons.SETTINGS, theme.TEXT, theme.GRAY,
                                           lambda e: self.app.toggle_settings(),
                                           "Налаштування", size=36, icon_size=22)],
                    spacing=10, vertical_alignment=ft.CrossAxisAlignment.CENTER)],
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN)
        self.list_view = None
        self.body = ft.Column(spacing=0, scroll=ft.ScrollMode.AUTO, expand=True)
        self._watch_scroll(self.body)
        self.render()
        width = GUTTER + self.card_w + DOTS_W
        return ft.Column([ft.Container(content=top, width=width),
                          self.body], expand=True, spacing=14)

    def show_all(self) -> None:
        if not self.app.host.available:
            self.app.status("Маркери недоступні: не знайдено бібліотеку tkinter.", error=True)
            return
        for a in walk_actions(self.actions):
            if a.type == ACTION_KEY or a.uses_image:
                continue
            self.visible.add(a.id)
            self.app.markers.set_visible(f"{a.id}:0", True)
            if a.type == ACTION_DRAG:
                self.app.markers.set_visible(f"{a.id}:1", True)
        self.render()

    def hide_all(self) -> None:
        self.visible.clear()
        self.app.markers.hide_all()
        self.render()

    def render(self) -> None:
        """Перебудовує вміст (після зміни структури: додали, видалили, змінили тип...)."""
        rows = self._rows()
        items = [self._action_item(i, r) for i, r in enumerate(rows)]
        if self.list_view is None and rows:
            view = widgets.reorderable_scroll(items, self._on_reorder, header=self._header(),
                                              footer=self._plus_row())
            if view is not None:                  # список сам прокручується й гортається при перетягуванні
                self.list_view = view
                self._watch_scroll(view)
                self.body.scroll = None
                self.body.controls = [ft.Container(content=view, width=self.row_w, expand=True)]
        if self.list_view is not None:
            self.list_view.controls = items
            self.list_view.header = self._header()
            self.list_view.footer = self._plus_row()
            target = self.list_view
        else:                                      # старий варіант: колонка з прокруткою
            self.body.controls = [self._header(),
                                  ft.Container(content=widgets.reorderable(
                                      items, self._on_reorder,
                                      sum(self._item_height(r["action"]) for r in rows)),
                                      width=self.row_w,
                                      height=sum(self._item_height(r["action"]) for r in rows)),
                                  self._plus_row()]
            target = self.body
        self._sync_markers()
        try:
            target.update()
            if target is not self.body:
                self.body.update()
        except Exception:
            log.debug("Не вдалося оновити редактор", exc_info=True)

    def _watch_scroll(self, control) -> None:
        try:
            control.on_scroll = self._on_scroll
        except Exception:
            log.debug("Прокрутка не відстежується", exc_info=True)

    # ------------------------------------------------------------- заголовок
    def _header(self) -> ft.Control:
        if self.renaming:
            field = ft.TextField(
                value=self.name, hint_text="Назва шаблону", autofocus=True, height=40,
                text_size=15, border_radius=8, content_padding=pad_sym(10, 0), expand=True,
                on_change=self._on_name_change, on_submit=self._finish_rename,
                on_blur=self._finish_rename)
            inner = ft.Row([field], vertical_alignment=ft.CrossAxisAlignment.CENTER)
        else:
            label = ft.Container(
                content=ft.Text(self.name or "(без назви)", size=15, max_lines=1,
                                overflow=ft.TextOverflow.ELLIPSIS, tooltip=self.name or None),
                width=self.card_w - 120, alignment=ft.Alignment(-1, 0))
            inner = ft.Row(
                [label, widgets.edit_button(self._start_rename, "Перейменувати")],
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                vertical_alignment=ft.CrossAxisAlignment.CENTER)
        card = widgets.framed_card(self.card_w, theme.CARD_H, inner,
                                   widgets.tag(f"Шаблон {self.number}"))
        # трикутник над гілкою (так само, як у головному вікні) і лінія від нього вниз
        arrow = ft.Container(
            width=GUTTER, height=theme.ROW,
            content=ft.Stack([
                ft.Container(content=ft.Container(
                    content=ft.Icon(Icons.ARROW_DROP_DOWN, color=theme.GRAY, size=26),
                    width=26, height=26), left=0, top=24),
                ft.Container(content=self._trunk(theme.ROW - 50), left=0, top=50)]))
        return ft.Row([arrow, card], spacing=0, vertical_alignment=ft.CrossAxisAlignment.START)

    @staticmethod
    def _trunk(height: int) -> ft.Control:
        """Вертикальна лінія рівно по центру блока шириною 26 (як трикутник)."""
        return ft.Container(width=26, height=height, alignment=ft.Alignment(0, -1),
                            content=ft.Container(width=2, height=height, bgcolor=theme.GRAY))

    def _on_name_change(self, e) -> None:
        self.name = e.control.value or ""
        self.dirty = True

    def _start_rename(self, e) -> None:
        self.renaming = True
        self.render()

    def _finish_rename(self, e) -> None:
        if not self.renaming:
            return
        self.name = (e.control.value or "").strip()
        self.renaming = False
        self.dirty = True
        self.render()

    # --------------------------------------------------------------- рядки дій
    def _rows(self) -> list[dict]:
        """Плоский перелік дій у порядку виконання: {action, depth, number, lasts}.
        lasts[j] - чи є предок (або сама дія) на рівні j останнім у своєму списку."""
        rows: list[dict] = []
        numbers = iter(slot_numbers(self.actions))

        def visit(items: list[Action], depth: int, lasts: list[bool]) -> None:
            for i, a in enumerate(items):
                chain = lasts + [i == len(items) - 1]
                rows.append({"action": a, "depth": depth, "number": next(numbers), "lasts": chain})
                visit(a.children, depth + 1, chain)

        visit(self.actions, 0, [])
        return rows

    def _menu_height(self, a: Action) -> int:
        """Скільки висоти потребує відкрите меню (у режимі «рухомий квадрат» воно вміщається в рядок)."""
        if a.id not in self.menu_open:
            return 0
        return MENU_IMAGE_H if a.uses_image else theme.ACT_H
    def _item_height(self, a: Action) -> int:
        return max(theme.ACT_H, self._menu_height(a))
    def _row_top(self, index: int) -> int:
        """Висота всіх рядків над рядком index (для розміщення вікон-оверлеїв)."""
        return sum(self._item_height(r["action"]) for r in self._rows()[:index])

    def _actions_list(self) -> ft.Control:
        rows = self._rows()
        height = sum(self._item_height(r["action"]) for r in rows)
        items = [self._action_item(i, r) for i, r in enumerate(rows)]
        return ft.Container(content=widgets.reorderable(items, self._on_reorder, height),
                            width=self.row_w, height=max(1, height))
    def _action_item(self, index: int, row: dict) -> ft.Control:
        a: Action = row["action"]
        depth: int = row["depth"]
        number: int = row["number"]
        card_w = self.card_w - depth * IND
        item_h = self._item_height(a)
        compact = card_w < 400
        label = f"Дія {number}" + (" · мануально" if a.control == CONTROL_MANUAL else "")
        bird = widgets.tag_pair(label, str(number + 1)) if a.type == ACTION_DRAG \
            else widgets.tag(label)

        parts: list[ft.Control] = [widgets.drag_handle(index)]
        parts.append(self._type_selector(a, compact))
        if a.id in self.type_open:
            parts.append(ft.Container(expand=True))
        else:
            parts.append(self._value_field(a, index))
            parts.append(widgets.delete_button(lambda e, act=a: self._delete(act)))
            parts.append(self._locator_button(a))
            parts.append(widgets.check_button(
                a.id in self.checked, lambda e, act=a: self._toggle_check(act),
                "Зняти виділення" if a.id in self.checked
                else "Виділити (для тестового запуску й перенесення групою)"))
        content = ft.Row(parts, spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER)
        card = widgets.framed_card(card_w, theme.ACT_H - 6, content, bird)
        mid = 10 + (theme.ACT_H - 6 - 10) // 2        # середина картки по вертикалі
        gw = GUTTER + depth * IND
        layers: list[ft.Control] = [
            ft.Container(content=self._gutter(row, item_h, mid), left=0, top=0),
            ft.Container(content=card, left=gw, top=0),
            ft.Container(
                content=widgets.square_button(
                    Icons.ADD, theme.BLUE, theme.GRAY,
                    lambda e, act=a: self.insert_before(act), "Додати дію перед цією",
                    size=22, icon_size=15),
                bgcolor="white", border_radius=7, left=depth * IND + 2, top=1),
            ft.Container(content=widgets.dots_button(
                lambda e, act=a: self._toggle_menu(act), active=a.id in self.menu_open),
                left=gw + card_w + 2, top=mid - 18)]
        if a.id in self.menu_open:
            layers.append(ft.Container(content=self._menu(a), left=gw + card_w + DOTS_W, top=0))
        return ft.Container(key=a.id, height=item_h,
                            content=ft.Stack(layers, width=self.row_w, height=item_h))

    def _gutter(self, row: dict, item_h: int, mid: int) -> ft.Control:
        """Лінії гілки ліворуч від картки (стовбури предків, коліно до цієї дії, стовбур її гілки)."""
        a, depth, lasts = row["action"], row["depth"], row["lasts"]
        layers: list[ft.Control] = []
        for level in range(depth):                    # стовбури предків
            if level == 0 or not lasts[level]:
                layers.append(ft.Container(content=self._trunk(item_h), left=level * IND, top=0))
        own_x = depth * IND
        full = depth == 0 or not lasts[depth]
        layers.append(ft.Container(content=self._trunk(item_h if full else mid),
                                   left=own_x, top=0))
        layers.append(ft.Container(width=GUTTER - 30, height=2, bgcolor=theme.GRAY,
                                   left=own_x + 13, top=mid - 1))
        layers.append(ft.Container(content=ft.Icon(Icons.ARROW_RIGHT, color=theme.GRAY, size=22),
                                   left=own_x + GUTTER - 28, top=mid - 11))
        if a.children:                                # початок власної гілки
            layers.append(ft.Container(content=self._trunk(item_h - mid),
                                       left=(depth + 1) * IND, top=mid))
        return ft.Container(width=GUTTER + depth * IND, height=item_h, content=ft.Stack(layers))

    def _value_field(self, a: Action, index: int) -> ft.Control:
        if a.type == ACTION_PASTE:
            return ft.TextField(
                value=a.text, hint_text="Текст для вставлення …", expand=True, height=36,
                text_size=13, border_radius=8, content_padding=pad_sym(8, 0),
                border_color=theme.GRAY, read_only=True,
                tooltip="Клацни, щоб побачити й змінити весь текст",
                on_focus=lambda e, act=a, i=index: self._open_text_overlay(act, i))
        if a.type == ACTION_KEY:
            return ft.TextField(
                value=a.key, hint_text="Клавіша: Backspace, =, Enter …", expand=True, height=36,
                text_size=13, border_radius=8, content_padding=pad_sym(8, 0),
                border_color=theme.GRAY,
                tooltip="Назва клавіші або комбінація, напр.: Backspace, =, Enter, F5, Ctrl+A",
                on_change=lambda e, act=a: self._set(act, "key", e.control.value or ""),
                on_blur=lambda e, act=a: self._normalize_key_field(act))
        return ft.Container(expand=True)
    def _locator_button(self, a: Action) -> ft.Control:
        """Око (рухомий квадрат) або іконка зображення - залежно від способу координат."""
        if a.uses_image:
            ready = bool(a.image)
            return widgets.square_button(
                Icons.IMAGE_OUTLINED, theme.BLUE if ready else theme.TEXT,
                theme.BLUE if ready else "black",
                lambda e, act=a: self._open_image_overlay(act),
                "Змінити зображення елемента" if ready else "Додати зображення елемента (Ctrl + V)")
        if a.type == ACTION_KEY:   # власної точки на екрані немає
            return ft.Container(width=30, height=30)
        eye_on = a.id in self.visible
        return widgets.square_button(
            Icons.VISIBILITY if eye_on else Icons.VISIBILITY_OFF, "black", "black",
            lambda e, act=a: self._toggle_eye(act),
            "Сховати рухомий квадрат" if eye_on else "Показати рухомий квадрат")

    @staticmethod
    def _trunk(height: int) -> ft.Control:
        """Вертикальна лінія рівно по центру блока шириною 26 (як трикутник)."""
        return ft.Container(width=26, height=max(0, height), alignment=ft.Alignment(0, -1),
                            content=ft.Container(width=2, height=max(0, height),
                                                 bgcolor=theme.GRAY))

    # ------ меню налаштування дії (три крапки)
    def _toggle_menu(self, a: Action) -> None:
        if a.id in self.menu_open:
            self.menu_open.discard(a.id)
        else:
            self.menu_open.add(a.id)
        self.render()

    def _menu(self, a: Action) -> ft.Control:
        """Компактне меню дії (три крапки): гілка, спосіб координат, копіювання."""
        def icon_button(icon, chosen, on_click, tooltip, enabled=True, border="black",
                        color=None):
            return ft.Container(
                content=ft.Icon(icon, size=20,
                                color=color or ("white" if chosen else "black")),
                width=38, height=38, alignment=center(), border_radius=8, ink=enabled,
                bgcolor="black" if chosen else "white", border=border_all(1.5, border),
                opacity=1 if enabled else 0.4, on_click=on_click if enabled else None,
                tooltip=tooltip)

        can_image = a.type != ACTION_DRAG
        buttons: list[ft.Control] = [
            icon_button(Icons.CROP_SQUARE, not a.uses_image,
                        lambda e, act=a: self._set_locator(act, LOCATOR_MARKER),
                        "Координати: рухомий квадрат"),
            icon_button(Icons.IMAGE_OUTLINED, a.uses_image,
                        lambda e, act=a: self._set_locator(act, LOCATOR_IMAGE),
                        "Координати: зображення на екрані" if can_image
                        else "Для переносу / скролінгу зображення недоступне", can_image)]
        if a.uses_image and a.branch:
            buttons.append(icon_button(Icons.ADD, False, lambda e, act=a: self.add_child(act),
                                       "Додати дію в гілку", border=theme.BLUE, color=theme.BLUE))
        buttons.append(ft.Container(expand=True))
        buttons.append(icon_button(Icons.CONTENT_COPY, False,
                                   lambda e, act=a: self._duplicate(act),
                                   "Дублювати дію (разом з гілкою)", border=theme.BLUE,
                                   color=theme.BLUE))
        column: list[ft.Control] = []
        if a.uses_image:
            column.append(ft.Container(
                content=ft.Row([ft.Icon(Icons.CLOSE if a.branch else Icons.CROP_SQUARE, size=16,
                                        color="black"),
                                ft.Text("Створити гілку дій", size=12, color="black")],
                               spacing=6),
                padding=pad_sym(10, 6), border_radius=8, bgcolor="white", ink=True,
                border=border_all(1.5, "black"), tooltip=(
                    "Дії гілки виконуються, лише коли елемент з'явився. Space пропускає дію "
                    "й решту гілки, Shift + Space - лише дочірню дію"),
                on_click=lambda e, act=a: self._toggle_branch(act)))
        column.append(ft.Row(buttons, spacing=6))
        return ft.Container(
            width=MENU_W - 8, padding=pad_sym(8, 8), bgcolor=theme.PEACH,
            border=border_all(1.5, theme.BLUE), border_radius=14, on_click=lambda e: None,
            content=ft.Column(column, spacing=6, tight=True))

    def insert_before(self, a: Action) -> None:
        """«+» зліва від дії: нова дія з'являється перед нею (на тому ж рівні гілки)."""
        found = find_action_list(self.actions, a.id)
        if found is None:
            return
        source, index = found
        source.insert(index, Action())
        self.dirty = True
        self.render()

    def _duplicate(self, a: Action) -> None:
        """Дублікат одразу під дією (разом з її гілкою; id нові, маркер зсунутий, щоб не збігався)."""
        found = find_action_list(self.actions, a.id)
        if found is None:
            return
        source, index = found
        twin = a.clone()
        for node in walk_actions([twin]):
            if node.x is not None:
                node.x += 24
            if node.y is not None:
                node.y += 24
            if node.x2 is not None:
                node.x2 += 24
            if node.y2 is not None:
                node.y2 += 24
        source.insert(index + 1, twin)
        self.dirty = True
        log.info("Дію продубльовано (%d у дереві)", len(list(walk_actions(self.actions))))
        self.render()

    def import_actions(self, actions: list[Action]) -> int:
        """Додає (вже склоновані) дії в кінець шаблону. Повертає кількість, разом з гілками."""
        self.actions.extend(actions)
        self.dirty = True
        self.render()
        return len(list(walk_actions(actions)))
    def _set_locator(self, a: Action, locator: str) -> None:
        if a.locator == locator:
            return
        if locator == LOCATOR_MARKER and a.children:
            self.app.ask(f"Гілка дій ({len(list(walk_actions(a.children)))}) буде видалена, "
                         "бо вона працює лише із зображенням. Продовжити?",
                         [("Так", lambda act=a: self._apply_locator(act, locator)),
                          ("Скасувати", None)])
            return
        self._apply_locator(a, locator)

    def _apply_locator(self, a: Action, locator: str) -> None:
        a.set_locator(locator)
        if locator == LOCATOR_IMAGE:                 # квадрат-маркер більше не потрібен
            self.visible.discard(a.id)
            self.app.markers.remove(f"{a.id}:0")
            self.app.markers.remove(f"{a.id}:1")
        self.dirty = True
        self.render()

    def _toggle_branch(self, a: Action) -> None:
        if a.branch and a.children:
            self.app.ask(f"Видалити гілку з {len(list(walk_actions(a.children)))} дій?",
                         [("Так, видалити", lambda act=a: self._drop_branch(act)),
                          ("Скасувати", None)])
            return
        a.branch = not a.branch
        if a.branch and not a.children:
            a.children.append(Action())              # одразу є перша дочірня дія
        self.dirty = True
        self.render()

    def _drop_branch(self, a: Action) -> None:
        self._forget(a.children)
        a.branch = False
        a.children = []
        self.dirty = True
        self.render()

    def add_child(self, parent: Action) -> None:
        parent.children.append(Action())
        parent.branch = True
        self.dirty = True
        self.render()

    # ------ виділення дій для тестового запуску
    def _toggle_check(self, a: Action) -> None:
        ids = {n.id for n in walk_actions([a])}       # як у шаблонів: тягне за собою гілку
        if a.id in self.checked:
            self.checked -= ids
        else:
            self.checked |= ids
        self.render()
        self.app.refresh_settings()

    def selected_tree(self) -> list[Action]:
        return restrict_tree(self.actions, set(self.checked))

    def selected_actions(self) -> list[Action]:
        return [a for a in walk_actions(self.actions) if a.id in self.checked]

    def apply_control(self, mode: str) -> int:
        chosen = self.selected_actions()
        for a in chosen:
            a.control = mode
        if chosen:
            self.dirty = True
            self.render()
        return len(chosen)

    # ------ акордеон «Тип»
    def _type_selector(self, a: Action, compact: bool = False) -> ft.Control:
        if a.id in self.type_open:
            chips = []
            for kind, title in ACTION_SHORT_TITLES.items():
                chosen = kind == a.type
                chips.append(ft.Container(
                    content=ft.Text(title, size=11, color="white" if chosen else theme.TEXT),
                    bgcolor=theme.BLUE if chosen else "white",
                    border=border_all(1, theme.BLUE), border_radius=8,
                    padding=pad_sym(6, 5), ink=True,
                    on_click=lambda e, act=a, k=kind: self._set_type(act, k)))
            return ft.Row([ft.Icon(Icons.ARROW_DROP_DOWN, color=theme.TEXT, size=22), *chips],
                          spacing=4)
        title = ACTION_SHORT_TITLES[a.type]
        return ft.Container(
            content=ft.Row([ft.Icon(Icons.ARROW_RIGHT, color=theme.TEXT, size=22),
                            ft.Text(title if compact else f"Тип: {title}", size=14,
                                    color=theme.TEXT)], spacing=0),
            on_click=lambda e, act=a: self._open_type(act), ink=True, border_radius=6,
            tooltip="Натисни, щоб обрати тип дії")
    def _open_type(self, a: Action) -> None:
        self.type_open.add(a.id)
        self.render()

    def _set_type(self, a: Action, kind: str) -> None:
        had_second = a.type == ACTION_DRAG
        if kind == ACTION_DRAG and (a.uses_image and a.children):
            self.app.status("Перенос не працює із зображенням: спершу прибери гілку "
                            "або перейди на рухомий квадрат.", error=True)
            return
        a.set_type(kind)
        self.type_open.discard(a.id)
        if had_second and kind != ACTION_DRAG:
            self.app.markers.remove(f"{a.id}:1")
        if kind == ACTION_KEY:
            self.app.markers.remove(f"{a.id}:0")
            self.visible.discard(a.id)
        self.dirty = True
        self.render()

    # ------ зміни даних
    def _set(self, a: Action, field: str, value) -> None:
        setattr(a, field, value)
        self.dirty = True

    def _forget(self, actions: list[Action]) -> None:
        """Прибирає все, що пов'язано з діями (маркери, виділення, відкриті меню)."""
        for x in walk_actions(actions):
            self.visible.discard(x.id)
            self.type_open.discard(x.id)
            self.menu_open.discard(x.id)
            self.checked.discard(x.id)
            self.app.markers.remove(f"{x.id}:0")
            self.app.markers.remove(f"{x.id}:1")
            if self.image_target == x.id:
                self.image_target = None
                self.app.hide_overlay()

    def _delete(self, a: Action) -> None:
        found = find_action_list(self.actions, a.id)
        if found is None:
            return
        source, index = found
        del source[index]
        self._forget([a])
        self.dirty = True
        self.render()

    def add_action(self) -> None:
        self.actions.append(Action())
        self.dirty = True
        self.render()

    def _on_reorder(self, e) -> None:
        old, new = e.old_index, e.new_index
        if old is None or new is None or old == new:
            return
        # у документації Flet: controls.insert(new_index, controls.pop(old_index));
        # move_action / move_group застосовують те саме до плоского порядку з урахуванням гілок
        try:
            moved = move_group(self.actions, old, new, set(self.checked))
        except Exception:
            log.exception("Не вдалося перенести дію")
            moved = False
        if moved:
            self.dirty = True
        self.render()
    def _normalize_key_field(self, a: Action) -> None:
        name = normalize_key(a.key)
        if name is not None and name != a.key:
            a.key = name
            self.render()

    # ------ велике вікно-оверлей для тексту вставлення
    def _on_scroll(self, e) -> None:
        self.scroll_px = getattr(e, "pixels", 0) or 0

    OVERLAY_W = 360
    OVERLAY_H = 250        # орієнтовна висота вікна тексту

    def _place_overlay(self, index: int, depth: int, width: int, height: int, panel,
                       on_close=None) -> None:
        page_w, page_h = self.app.page_size()
        item_h = self._item_height(self._rows()[index]["action"])
        row_top = 140 + self._row_top(index) - self.scroll_px     # верх рядка дії у вікні
        below = row_top + theme.ACT_H - 2
        above = row_top - height - 4
        bottom_limit = page_h - 70                                # лишаємо місце для Старт/Стоп
        if below + height <= bottom_limit:
            top = below                                           # вміщується під рядком
        elif above >= 10:
            top = above                                           # не вміщується - виносимо вгору
        else:
            top = below                                           # зовсім низьке вікно
        top = max(10, min(top, bottom_limit - height))
        left = max(10, min(22 + GUTTER + depth * IND + self.card_w - depth * IND - width,
                           page_w - width - 20))
        self.app.show_overlay(panel, left=left, top=top, on_close=on_close)

    def _open_text_overlay(self, a: Action, index: int) -> None:
        width = self.OVERLAY_W
        inner = width - 28                       # однакова ширина для шапки й поля тексту
        box = ft.TextField(
            value=a.text, multiline=True, min_lines=5, max_lines=8, autofocus=True, width=inner,
            hint_text="Текст, який буде вставлено", text_size=14, border_radius=10,
            content_padding=pad_sym(12, 10),
            on_change=lambda e, act=a: self._set(act, "text", e.control.value or ""))

        def close(e=None):
            self.app.hide_overlay()
            self.render()

        number = slot_numbers(self.actions)[index]
        header = ft.Container(width=inner, content=ft.Row(
            [ft.Text(f"Текст для вставлення · дія {number}", size=13, color=theme.HINT),
             widgets.text_button("Готово", close, compact=True)],
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            vertical_alignment=ft.CrossAxisAlignment.CENTER))
        panel = ft.Container(
            width=width, padding=pad_sym(14, 12), bgcolor="white", border_radius=14,
            border=border_all(1.5, theme.BLUE),
            shadow=ft.BoxShadow(blur_radius=18, color="#55000000", offset=ft.Offset(0, 6)),
            on_click=lambda e: None, content=ft.Column([header, box], tight=True, spacing=8))
        self._place_overlay(index, 0, width, self.OVERLAY_H, panel, on_close=close)

    # ------ вікно зображення-еталона (Ctrl + V)
    IMAGE_W = 380
    IMAGE_H = 300

    def _open_image_overlay(self, a: Action) -> None:
        rows = self._rows()
        index = next((i for i, r in enumerate(rows) if r["action"] is a), 0)
        self.image_target = a.id
        width = self.IMAGE_W
        inner = width - 28
        size = imaging.image_size(a.image) if a.image else None
        if a.image:
            picture = widgets.image_view(a.image, inner - 4, 150)
            caption = f"Зображення {size[0]}×{size[1]} пікс." if size else "Зображення додано"
        else:
            picture = ft.Text("Зроби скріншот елемента (Win + Shift + S)\nі натисни Ctrl + V",
                              size=13, color=theme.HINT, text_align=ft.TextAlign.CENTER)
            caption = "Зображення ще не додано"
        drop = ft.Container(
            content=picture, width=inner, height=160, alignment=center(), border_radius=10,
            border=border_all(1.5, theme.BLUE if a.image else theme.GRAY), bgcolor="#FAFAFA",
            on_click=lambda e, act=a: self.paste_image(act), ink=True,
            tooltip="Ctrl + V - вставити скріншот із буфера обміну")

        def close(e=None):
            self.image_target = None
            self.image_message = ""
            self.app.hide_overlay()
            self.render()

        def clear(e, act=a):
            act.image = ""
            self.dirty = True
            self.image_message = ""
            self._open_image_overlay(act)

        number = rows[index]["number"]
        header = ft.Container(width=inner, content=ft.Row(
            [ft.Text(f"Зображення елемента · дія {number}", size=13, color=theme.HINT),
             widgets.text_button("Готово", close, compact=True)],
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            vertical_alignment=ft.CrossAxisAlignment.CENTER))
        buttons = ft.Row(
            [widgets.text_button("Вставити з буфера", lambda e, act=a: self.paste_image(act),
                                 compact=True),
             widgets.text_button("Прибрати", clear, color=theme.RED, compact=True)],
            spacing=10)
        message = self.image_message or caption
        panel = ft.Container(
            width=width, padding=pad_sym(14, 12), bgcolor="white", border_radius=14,
            border=border_all(1.5, theme.BLUE),
            shadow=ft.BoxShadow(blur_radius=18, color="#55000000", offset=ft.Offset(0, 6)),
            on_click=lambda e: None, content=ft.Column(
                [header, drop,
                 ft.Container(width=inner, content=ft.Text(
                     message, size=12, color=theme.RED if self.image_message else theme.HINT)),
                 buttons], tight=True, spacing=8))
        self._place_overlay(index, rows[index]["depth"], width, self.IMAGE_H, panel,
                            on_close=close)
        self.render()

    def paste_image(self, a: Action | None = None) -> None:
        """Ctrl + V (або кнопка): бере скріншот із буфера обміну як еталон для дії."""
        if a is None:
            a = next((x for x in walk_actions(self.actions) if x.id == self.image_target), None)
        if a is None:
            return
        encoded, error = imaging.grab_clipboard()
        if encoded is None:
            self.image_message = error
        else:
            a.image = encoded
            self.image_message = ""
            self.dirty = True
        self._open_image_overlay(a)

    # ------ маркери на екрані
    def _on_move_factory(self, a: Action, second: bool):
        def on_move(x: int, y: int) -> None:
            if second:
                a.x2, a.y2 = x, y
            else:
                a.x, a.y = x, y
            self.dirty = True
        return on_move

    def _sync_markers(self) -> None:
        markers = self.app.markers
        numbers = iter(slot_numbers(self.actions))
        for a in walk_actions(self.actions):
            number = next(numbers)
            if a.type == ACTION_KEY or a.uses_image:
                continue
            if self._marker_seen.get(a.id) == (number, a.type, a.uses_image):
                continue                              # маркер уже створено й підписано - нічого не робимо
            self._marker_seen[a.id] = (number, a.type, a.uses_image)
            markers.ensure(f"{a.id}:0", str(number), a.x, a.y, self._on_move_factory(a, False))
            if a.type == ACTION_DRAG:
                markers.ensure(f"{a.id}:1", str(number + 1), a.x2, a.y2,
                               self._on_move_factory(a, True))

    def _toggle_eye(self, a: Action) -> None:
        if not self.app.host.available:
            self.app.status("Маркери недоступні: не знайдено бібліотеку tkinter.", error=True)
            return
        show = a.id not in self.visible
        (self.visible.add if show else self.visible.discard)(a.id)
        self.app.markers.set_visible(f"{a.id}:0", show)
        if a.type == ACTION_DRAG:
            self.app.markers.set_visible(f"{a.id}:1", show)
        self.render()

    def hide_markers(self) -> None:
        self.visible.clear()
        self.app.markers.hide_all()
        self.render()

    # ------ нижній рядок «+»
    def _plus_row(self) -> ft.Control:
        plus = widgets.plus_button(lambda e: self.add_action(), "Додати дію")
        return ft.Container(
            width=self.card_w + GUTTER, height=50,
            content=ft.Stack([
                ft.Container(content=self._trunk(4), left=0, top=0),
                ft.Container(content=plus, left=0, top=4),
            ]))

    # ------ результат для збереження / запуску
    def as_template(self) -> Template:
        """Шаблон у його поточному (можливо, ще не збереженому) вигляді - без дочірніх шаблонів."""
        # screen=None: запуск із редактора не блокується перевіркою розміру екрана
        return Template(id=self.original.id, name=self.name,
                        actions=[a.copy() for a in self.actions])
