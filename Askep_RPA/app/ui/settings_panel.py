"""Панель налаштувань (персикова, з Кліппі): режим контролю, шлях до шаблонів, довідка."""
from __future__ import annotations

from pathlib import Path

import flet as ft

from app import config
from app.ui import theme
from app.ui.compat import Icons, border_all, center, pad_all, pad_sym


class SettingsPanel:
    def __init__(self, app):
        self.app = app
        self.control = ft.Container(visible=False, right=20, top=64)
        self._build()

    # --------------------------------------------------------------- збірка
    def _build(self) -> None:
        app, settings = self.app, self.app.settings
        editor = app.editor
        selected = editor.selected_actions() if editor is not None else []
        modes_present = {a.control for a in selected}

        def mode_button(label: str, mode: str, width: int) -> ft.Control:
            chosen = modes_present == {mode}          # усі виділені дії мають цей режим
            hand = "/hand_filled.png" if chosen else "/hand_outline.png"
            return ft.Container(
                content=ft.Row([ft.Text(label, size=13, color="black"),
                                ft.Image(src=hand, width=22, height=16)],
                               spacing=6, alignment=ft.MainAxisAlignment.CENTER),
                width=width, height=32, bgcolor="white", border=border_all(1.5, "black"),
                border_radius=8, ink=True, on_click=lambda e, m=mode: self.app.apply_control(m))

        self.batch = ft.TextField(
            hint_text="Кі-ть мануальних дій після Enter…", width=250, height=36, text_size=12,
            border_radius=8, content_padding=pad_sym(10, 0),
            value=str(settings.batch_size) if settings.batch_size else "",
            border_color="black", keyboard_type=ft.KeyboardType.NUMBER, on_change=self._on_batch)

        unit = settings.delay_unit
        shown = settings.delay_ms / 1000 if unit == "s" else settings.delay_ms
        shown_text = f"{shown:g}".replace(".", ",")
        self.delay = ft.TextField(
            value=shown_text, width=72, height=36, text_size=12, border_radius=8,
            content_padding=pad_sym(10, 0), border_color="black",
            keyboard_type=ft.KeyboardType.NUMBER, on_change=self._on_delay)

        def unit_chip(label: str, code: str) -> ft.Control:
            chosen = settings.delay_unit == code
            return ft.Container(
                content=ft.Text(label, size=13, color="white" if chosen else "black"),
                width=40, height=32, alignment=center(), border_radius=8, ink=True,
                bgcolor="black" if chosen else "white", border=border_all(1.5, "black"),
                on_click=lambda e, c=code: self._set_unit(c))

        delay_row = ft.Row(
            [ft.Text("Затримка між діями:", size=15, color="black"), self.delay,
             unit_chip("мс", "ms"), unit_chip("с", "s")],
            vertical_alignment=ft.CrossAxisAlignment.CENTER, spacing=8)

        # власна затримка для виділених дій (лише в редакторі)
        own = {a.delay_ms for a in selected}
        own_text = ""
        if len(own) == 1 and None not in own:
            value = own.pop()
            own_text = f"{(value / 1000 if unit == 's' else value):g}".replace(".", ",")
        self.own_delay = ft.TextField(
            value=own_text, hint_text="за замовч.", width=84, height=36, text_size=12,
            border_radius=8, content_padding=pad_sym(10, 0), border_color="black",
            keyboard_type=ft.KeyboardType.NUMBER, disabled=not selected)

        def small_button(label: str, handler, width: int) -> ft.Control:
            return ft.Container(
                content=ft.Text(label, size=13, color="black"), width=width, height=32,
                alignment=center(), bgcolor="white", border=border_all(1.5, "black"),
                border_radius=8, ink=True, on_click=handler)

        own_delay_block = ft.Column([
            ft.Text("Затримка перед виділеними діями (відмінна від загальної):", size=12,
                    color=theme.HINT, width=336),
            ft.Row([self.own_delay, ft.Text("мс" if unit == "ms" else "с", size=13, color="black"),
                    small_button("Застосувати", lambda e: self._apply_own_delay(), 100),
                    small_button("Скинути", lambda e: self.app.apply_delay(None), 80)],
                   spacing=6, vertical_alignment=ft.CrossAxisAlignment.CENTER)],
            spacing=4, tight=True)

        # точність пошуку зображення (confidence) - лише коли серед виділених є дії із зображенням
        image_selected = [a for a in selected if a.uses_image]
        values = {a.confidence for a in image_selected}
        conf_text = ""
        if len(values) == 1 and None not in values:
            conf_text = f"{values.copy().pop():g}".replace(".", ",")
        self.confidence = ft.TextField(
            value=conf_text, hint_text=f"{config.CONFIDENCE:g}".replace(".", ","), width=84,
            height=36, text_size=12, border_radius=8, content_padding=pad_sym(10, 0),
            border_color="black", keyboard_type=ft.KeyboardType.NUMBER)
        confidence_block = ft.Column([
            ft.Text(f"Confidence (точність пошуку зображення, 0.1-1.0; за замовч. "
                    f"{config.CONFIDENCE:g}) для виділених дій із зображенням:",
                    size=12, color=theme.HINT, width=336),
            ft.Row([self.confidence,
                    small_button("Застосувати", lambda e: self._apply_confidence(), 100),
                    small_button("Скинути", lambda e: self.app.apply_confidence(None), 80)],
                   spacing=6, vertical_alignment=ft.CrossAxisAlignment.CENTER)],
            spacing=4, tight=True)

        path = ""
        path_label = "Додати шаблони з файлу"
        picker = ft.Container(
            content=ft.Image(src="/hand_up.png", width=16, height=23), width=34, height=34,
            alignment=center(), border=border_all(1.5, "black"), border_radius=8, bgcolor="white",
            ink=True, on_click=lambda e: self.app.pick_library(),
            tooltip="Додати шаблони з файлу (наприклад, із папки Видалені)")
        path_text = ft.Container(
            content=ft.Text(path_label, size=13, color=theme.HINT, max_lines=2,
                            overflow=ft.TextOverflow.ELLIPSIS, tooltip=path or None),
            width=130)

        clippy = ft.Image(src="/clippy.png", width=76, height=115)
        help_button = ft.Container(
            content=ft.Text("?", size=18, color=theme.BLUE, weight=ft.FontWeight.BOLD),
            width=30, height=30, alignment=center(), border=border_all(1.5, theme.BLUE),
            border_radius=7, bgcolor="white", ink=True, on_click=lambda e: self.app.open_help(),
            tooltip="Довідник на сайті")

        title = ft.Row(
            [ft.Text("Режим контролю:", size=18, color="black"),
             ft.Container(content=ft.Icon(Icons.CLOSE, color="black", size=24),
                          on_click=lambda e: self.app.toggle_settings(), ink=True,
                          border_radius=14, tooltip="Закрити")],
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN)
        if editor is not None:
            caption = (f"Виділено дій: {len(selected)}" if selected else
                       "Виділи дії (квадрат праворуч від картки), щоб змінити їхній режим")
            modes = ft.Column([
                ft.Text(caption, size=12, color=theme.HINT, width=336),
                ft.Row([mode_button("Аварійна зупинка (f8)", config.MODE_EMERGENCY, 168),
                        mode_button("Мануальний контроль", config.MODE_MANUAL, 168)],
                       spacing=6)]
                + ([ft.Row([self.batch], alignment=ft.MainAxisAlignment.END)]
                   if modes_present == {config.MODE_MANUAL} else []),   # лише коли вибрано мануальний режим
                spacing=4, tight=True)
        else:
            modes = ft.Text("Режим контролю (аварійна зупинка f8 чи мануальний) задається "
                            "для дій у вікні редагування шаблону.", size=12, color=theme.HINT,
                            width=336)
        path_row = ft.Row([ft.Text("Імпорт шаблону:", size=16, color="black"), picker, path_text],
                          vertical_alignment=ft.CrossAxisAlignment.CENTER, spacing=8)
        adapt_button = None
        if app.editor is not None:      # кнопка існує лише у вікні редагування шаблону
            adapt_button = ft.Container(
                content=ft.Text("Адаптація під інший пристрій", size=13, color="black"),
                height=32, bgcolor="white", border=border_all(1.5, "black"), border_radius=8,
                alignment=center(), ink=True, on_click=lambda e: self.app.start_adaptation(),
                tooltip="Підігнати координати цього шаблону під екран іншого розміру")
        import_button = None
        if app.editor is not None:
            import_button = ft.Container(
                content=ft.Text("Імпорт дій із іншого шаблону", size=13, color="black"),
                height=32, bgcolor="white", border=border_all(1.5, "black"), border_radius=8,
                alignment=center(), ink=True, on_click=lambda e: self.app.start_import_actions(),
                tooltip="Скопіювати вибрані дії з іншого шаблону в цей")
        bottom = ft.Row([clippy, help_button], alignment=ft.MainAxisAlignment.END,
                        vertical_alignment=ft.CrossAxisAlignment.END, spacing=6)

        self.control.content = ft.Column(
            [title, modes] + ([own_delay_block] if editor is not None else [])
            + ([confidence_block] if image_selected else [])
            + [delay_row, path_row] + ([import_button] if import_button else [])
            + ([adapt_button] if adapt_button else []) + [bottom],
            spacing=6, tight=True)
        self.control.width = 372
        # у низькому вікні панель прокручується, щоб жоден елемент не лишався поза доступом
        page_h = app.page_size()[1]
        need = 390 + (190 if app.editor is not None else 20) + (90 if image_selected else 0)   # трохи менше за справжню висоту: панель не розтягується
        available = page_h - 64 - 64
        column = self.control.content
        if available < need:
            self.control.height = max(200, available)
            column.scroll = ft.ScrollMode.AUTO
        else:
            self.control.height = None
        self.control.padding = pad_all(14)
        self.control.bgcolor = theme.PEACH
        self.control.border = border_all(1.5, "#666666")
        self.control.border_radius = 22

    # ------------------------------------------------------------- дії
    def refresh(self) -> None:
        """Перебудовує панель (після зміни режиму або шляху)."""
        self._build()
        try:
            self.control.update()
        except Exception:
            pass

    def toggle(self) -> None:
        self.control.visible = not self.control.visible
        if self.control.visible:
            self._build()
        try:
            self.control.update()
        except Exception:
            pass

    def _apply_confidence(self) -> None:
        raw = (self.confidence.value or "").replace(",", ".").strip()
        try:
            number = float(raw)
            if not 0.1 <= number <= 1.0:
                raise ValueError
        except ValueError:
            self.app.status("Confidence - число від 0.1 до 1.0 (наприклад 0.8) або натисни «Скинути».",
                            error=True)
            return
        self.app.apply_confidence(round(number, 2))

    def _apply_own_delay(self) -> None:
        raw = (self.own_delay.value or "").replace(",", ".").strip()
        try:
            number = float(raw)
            if number < 0:
                raise ValueError
        except ValueError:
            self.app.status("Впиши затримку числом (0 або більше) або натисни «Скинути».", error=True)
            return
        factor = 1000 if self.app.settings.delay_unit == "s" else 1
        self.app.apply_delay(int(round(number * factor)))

    def _on_batch(self, e) -> None:
        digits = "".join(ch for ch in (e.control.value or "") if ch.isdigit())
        if digits != (e.control.value or ""):
            e.control.value = digits
            e.control.update()
        if digits and int(digits) >= 1:
            self.app.settings.batch_size = int(digits)
            self.app.save_settings()

    def _on_delay(self, e) -> None:
        raw = (e.control.value or "").replace(",", ".")
        cleaned, dot = "", False
        for ch in raw:
            if ch.isdigit():
                cleaned += ch
            elif ch == "." and not dot and self.app.settings.delay_unit == "s":
                cleaned += ch
                dot = True
        if cleaned != raw:
            e.control.value = cleaned.replace(".", ",")
            e.control.update()
        try:
            number = float(cleaned) if cleaned not in ("", ".") else 0.0
        except ValueError:
            return
        factor = 1000 if self.app.settings.delay_unit == "s" else 1
        self.app.settings.delay_ms = int(round(number * factor))
        self.app.save_settings()

    def _set_unit(self, unit: str) -> None:
        self.app.settings.delay_unit = unit      # саме значення (у мс) лишається тим самим
        self.app.save_settings()
        self.refresh()
