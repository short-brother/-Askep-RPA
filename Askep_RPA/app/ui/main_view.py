"""Головне вікно: дерево шаблонів («гілки»), кнопки «+», олівець, кошик."""
from __future__ import annotations

import logging

import flet as ft

from app.models import Template
from app.ui import theme, widgets
from app.ui.compat import Icons, center, pad_only


log = logging.getLogger(__name__)


def _show_children(node: Template) -> bool:
    return node.expanded or not node.children


def _count_rows(node: Template) -> int:
    """Скільки рядків займає шаблон разом з видимими нащадками."""
    rows = 1
    if node.expanded:
        rows += sum(_count_rows(c) for c in node.children)
    return rows


class MainView:
    def __init__(self, app):
        self.app = app
        page_w, _ = app.page_size()
        panel = 392 if app.settings_panel.control.visible else 0     # місце під панель налаштувань
        self.root_w = max(340, min(theme.ROOT_W, page_w - theme.ROOT_X - 70 - panel))
        self.tree = None

    # ------------------------------------------------------------------ збірка
    def build(self) -> ft.Control:
        app = self.app
        header = ft.Row(
            [ft.Text("Askep RPA", size=22, weight=ft.FontWeight.BOLD),
             widgets.square_button(Icons.SETTINGS, theme.TEXT, theme.GRAY,
                                   lambda e: app.toggle_settings(), "Налаштування",
                                   size=36, icon_size=24)],
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
        )
        numbers = app.library.numbering()
        roots = app.library.templates
        add = widgets.text_button("+ Додати шаблон", lambda e: app.new_template(None),
                                  width=190, compact=True)
        record = widgets.text_button("●  Записати шаблон", lambda e: app.start_recording(),
                                     color=theme.STOP_RED, width=190, compact=True)
        buttons = ft.Container(
            content=ft.Row([add, record], spacing=14),
            margin=pad_only(left=theme.ROOT_X + (self.root_w - 394) // 2, top=6, bottom=90))
        if roots:
            items = [self._root(r, numbers, i) for i, r in enumerate(roots)]
            scrolling = widgets.reorderable_scroll(items, self._reorder_handler(roots),
                                                   footer=buttons)
            if scrolling is not None:
                # список сам прокручується: біля краю він гортається під час перетягування
                self.tree = scrolling
                self._watch_scroll(scrolling)
                return ft.Column([header, ft.Container(
                    content=scrolling, width=theme.ROOT_X + self.root_w + 10, expand=True)],
                    expand=True, spacing=14)
        tree = ft.Column(spacing=0, scroll=ft.ScrollMode.AUTO, expand=True)
        self.tree = tree
        self._watch_scroll(tree)
        if roots:
            items = [self._root(r, numbers, i) for i, r in enumerate(roots)]
            height = sum(self._root_height(r) for r in roots)
            tree.controls.append(ft.Container(
                content=widgets.reorderable(items, self._reorder_handler(roots), height),
                width=theme.ROOT_X + self.root_w + 10, height=height))
        tree.controls.append(buttons)
        return ft.Column([header, tree], expand=True, spacing=14)

    def _watch_scroll(self, control) -> None:
        try:
            control.on_scroll = self._on_scroll      # запам'ятовуємо прокрутку, щоб перелік не стрибав
        except Exception:
            log.debug("Прокрутка не відстежується", exc_info=True)

    def _on_scroll(self, e) -> None:
        try:
            pixels = float(getattr(e, "pixels", 0) or 0)
        except (TypeError, ValueError):
            pixels = 0
        self.app.main_scroll = max(0, pixels)       # відʼємні значення - це «відскік» на краю, їх не запамʼятовуємо

    def _scroll_limit(self) -> float:
        """Оцінка найбільшої прокрутки: висота переліку + кнопок мінус видима висота вікна."""
        try:
            viewport = float(self.app.page.window.height or self.app.page.height or 0) - 150
        except Exception:
            viewport = 0
        content = sum(self._root_height(r) + 12 for r in self.app.library.templates) + 160
        return max(0.0, content - viewport) if viewport > 0 else 0.0

    def restore_scroll(self) -> None:
        """Після перебудови (новий шаблон, видалення, повернення з редактора) лишаємось там, де були.
        Якщо перелік тепер вміщається у вікно, прокрутка скидається в 0 (інакше він «з'їжджав» униз)."""
        offset = min(getattr(self.app, "main_scroll", 0) or 0, self._scroll_limit())
        if offset < 1:
            self.app.main_scroll = 0
            return
        try:
            self.tree.scroll_to(offset=offset, duration=0)
        except Exception:
            pass

    # ----------------------------------------------------------------- вузли
    def _reorder_handler(self, siblings: list):
        def handler(e) -> None:
            old, new = e.old_index, e.new_index
            if old is None or new is None or old == new:
                return
            # у документації Flet: controls.insert(new_index, controls.pop(old_index))
            siblings.insert(new, siblings.pop(old))
            self.app.persist()
            self.app.show_main()
        return handler

    def _root_height(self, node: Template) -> int:
        height = theme.ROW
        if _show_children(node):
            height += sum(_count_rows(c) for c in node.children if node.expanded) * theme.ROW + 36
        return height

    def _card(self, node: Template, number: str, width: int, is_child: bool,
              index: int) -> ft.Control:
        app = self.app
        name = node.name or "(без назви)"
        buttons = [widgets.check_button(
            node.id in app.selection, lambda e, n=node: app.toggle_check(n),
            self._check_tip(node))]
        if is_child:
            buttons.append(widgets.plus_button(lambda e, n=node: app.new_template(n.id),
                                               "Додати дочірній шаблон"))
        buttons.append(widgets.edit_button(lambda e, n=node: app.open_editor(n)))
        buttons.append(widgets.delete_button(lambda e, n=node: app.ask_delete_template(n)))
        buttons_width = len(buttons) * 36
        text = ft.Container(
            content=ft.Text(name, size=15, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS,
                            color=theme.TEXT if node.name else theme.HINT,
                            tooltip=name if node.name else None),
            width=max(60, width - buttons_width - 36 - 32), alignment=ft.Alignment(-1, 0))
        content = ft.Row([widgets.drag_handle(index), text, ft.Row(buttons, spacing=6)],
                         alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                         vertical_alignment=ft.CrossAxisAlignment.CENTER, spacing=4)
        return widgets.framed_card(
            width, theme.CARD_H, content, widgets.tag(f"Шаблон {number}"),
            selected=(node.id in app.selection))

    def _check_tip(self, node: Template) -> str:
        position = self.app.selection.position(node.id)
        return f"Виконувати цей шаблон (порядок: {position})" if position \
            else "Відмітити для виконання"

    def _trunk(self, height: int) -> ft.Control:
        """Вертикальна лінія рівно по центру блока шириною 26 (як кнопка згортання)."""
        return ft.Container(
            width=26, height=height, alignment=ft.Alignment(0, -1),
            content=ft.Container(width=2, height=height, bgcolor=theme.GRAY))

    def _toggle(self, node: Template) -> ft.Control:
        """Трикутник-акордеон. Без дочірніх шаблонів він завжди «розгорнутий» і нічого не згортає."""
        if not node.children:
            return ft.Container(content=ft.Icon(Icons.ARROW_DROP_DOWN, color=theme.GRAY, size=26),
                                width=26, height=26)
        icon = Icons.ARROW_DROP_DOWN if node.expanded else Icons.ARROW_DROP_UP
        return ft.Container(
            content=ft.Icon(icon, color=theme.GRAY, size=26), width=26, height=26,
            on_click=lambda e, n=node: self.app.toggle_node(n), ink=True, border_radius=13,
            tooltip="Згорнути / розгорнути")

    def _root(self, node: Template, numbers: dict, index: int) -> ft.Control:
        card = self._card(node, numbers[node.id], self.root_w, False, index)
        layers = [ft.Container(content=self._toggle(node), left=0, top=24)]
        if _show_children(node):    # лінія від трикутника вниз до гілки
            layers.append(ft.Container(content=self._trunk(theme.ROW - 50), left=0, top=50))
        gutter = ft.Container(content=ft.Stack(layers), width=theme.ROOT_X, height=theme.ROW)
        parts = [ft.Row([gutter, card], spacing=0, vertical_alignment=ft.CrossAxisAlignment.START)]
        if _show_children(node):
            parts.append(self._block(node, numbers, theme.ROOT_X + self.root_w, with_plus=True))
        return ft.Container(key=widgets.item_key(node.id), height=self._root_height(node),
                            content=ft.Column(parts, spacing=0))

    def _block(self, parent: Template, numbers: dict, avail: int, with_plus: bool) -> ft.Control:
        """Дочірні шаблони з вертикальною «гілкою» (стовбуром) ліворуч.

        avail - ширина, доступна блоку (праві краї всіх карток вирівнюються).
        Початок координат блока = місце стовбура (x = 13).
        """
        shown = parent.children if parent.expanded else []
        rows = sum(_count_rows(c) for c in shown)
        layers: list[ft.Control] = []
        if with_plus:
            trunk_h = rows * theme.ROW + 4
        elif shown:
            trunk_h = (rows - _count_rows(shown[-1])) * theme.ROW + 36
        else:
            trunk_h = 0
        if trunk_h > 0:
            layers.append(ft.Container(content=self._trunk(trunk_h), left=0, top=0))
        if shown:
            items = [ft.Container(key=widgets.item_key(c.id), height=_count_rows(c) * theme.ROW,
                                  content=self._child_row(c, numbers, avail, i))
                     for i, c in enumerate(shown)]
            layers.append(ft.Container(
                content=widgets.reorderable(items, self._reorder_handler(parent.children),
                                            rows * theme.ROW),
                left=0, top=0, width=avail, height=rows * theme.ROW))
        if with_plus:
            layers.append(ft.Container(
                content=widgets.plus_button(lambda e, p=parent: self.app.new_template(p.id),
                                            "Додати дочірній шаблон"),
                left=0, top=rows * theme.ROW + 4))
        height = rows * theme.ROW + (36 if with_plus else 0)
        return ft.Container(width=avail, height=height, content=ft.Stack(layers))

    def _child_row(self, node: Template, numbers: dict, avail: int, index: int) -> ft.Control:
        gutter_w = theme.CHILD_GUTTER
        box_left = gutter_w - 32          # ліва межа кнопки згортання (ширина 26)
        card = self._card(node, numbers[node.id], avail - gutter_w, True, index)
        if node.children:   # стрілка перетворюється на кнопку згортання / розгортання
            branch = [ft.Container(width=box_left - 13, height=2, bgcolor=theme.GRAY,
                                   left=13, top=35),
                      ft.Container(content=self._toggle(node), left=box_left, top=23)]
            if node.expanded:   # лінія від кнопки до початку стовбура дочірніх
                branch.append(ft.Container(content=self._trunk(theme.ROW - 49),
                                           left=box_left, top=49))
        else:
            branch = [ft.Container(width=gutter_w - 30, height=2, bgcolor=theme.GRAY,
                                   left=13, top=35),
                      ft.Container(content=ft.Icon(Icons.ARROW_RIGHT, color=theme.GRAY, size=22),
                                   left=gutter_w - 28, top=25)]
        gutter = ft.Container(width=gutter_w, height=theme.ROW, content=ft.Stack(branch))
        parts = [ft.Row([gutter, card], spacing=0, vertical_alignment=ft.CrossAxisAlignment.START)]
        if node.children and node.expanded:
            sub = self._block(node, numbers, avail - box_left, with_plus=False)
            parts.append(ft.Container(content=sub, margin=pad_only(left=box_left)))
        return ft.Column(parts, spacing=0)
