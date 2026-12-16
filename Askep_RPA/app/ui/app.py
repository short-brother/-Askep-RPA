"""Головний контролер: з'єднує вікна, дані, маркери та виконання сценарію."""
from __future__ import annotations

import threading
import traceback

import flet as ft

from app import config, winutil
from app.engine.backend import BackendError, PyAutoGuiBackend
from app.engine.keys import KeyWatcher
from app.engine.runner import Runner
from app.models import (ACTION_DRAG, ACTION_KEY, CONTROL_EMERGENCY, CONTROL_MANUAL, Library,
                        Template, count_actions, restrict_tree, slot_numbers, walk_actions)
from app.selection import Selection, own_actions, own_problems
from app.overlay import AdaptSession, Hud, Markers, TkHost
import datetime
import logging

from app.text import plural, plural_actions
from app.storage import StorageError, load_settings, save_settings
from app.store import TemplateStore, renew_ids
from app.ui import theme, widgets
from app.ui.compat import (border_all, center, open_url, pad_all, pad_only, pad_sym,
                           window_set)
from app.ui.editor_view import EditorView
from app.ui.main_view import MainView
from app.ui.settings_panel import SettingsPanel


log = logging.getLogger(__name__)


class AskepRPA:
    def __init__(self, page: ft.Page):
        self.page = page
        self.settings = load_settings()
        self.library = Library()
        self.selection = Selection()
        self.store = TemplateStore(config.TEMPLATES_DIR)   # кожен материнський шаблон - окремий файл
        self._status_token = 0
        self.main_scroll = 0
        self.editor: EditorView | None = None

        self.host = TkHost()
        self.host.start()
        self.markers = Markers(self.host)
        self.hud = Hud(self.host)
        self.keys = KeyWatcher(on_stop=self.stop)
        self.keys_started = False
        self.backend = None
        self.runner: Runner | None = None
        self.recording = None

        self._setup_page()
        self._build_shell()
        self.reload_library()
        self.show_main()

    # ------------------------------------------------------------ каркас
    def _setup_page(self) -> None:
        page = self.page
        page.title = config.APP_NAME
        page.padding = 0
        page.bgcolor = "white"
        try:
            page.theme_mode = ft.ThemeMode.LIGHT
        except Exception:
            pass
        window_set(page, "width", 960)
        window_set(page, "height", 620)
        window_set(page, "min_width", 800)
        window_set(page, "min_height", 520)
        try:
            page.on_resize = self._on_resize
        except Exception:
            pass
        try:
            page.on_keyboard_event = self._on_keyboard
        except Exception:
            pass

    def _on_keyboard(self, e) -> None:
        """Ctrl + V у вікні зображення-еталона вставляє скріншот із буфера обміну."""
        editor = self.editor
        if editor is None or editor.image_target is None:
            return
        key = str(getattr(e, "key", "") or "").lower()
        if key == "v" and (getattr(e, "ctrl", False) or getattr(e, "meta", False)):
            editor.paste_image()

    def _build_shell(self) -> None:
        self.holder = ft.Container(left=0, top=0, right=0, bottom=0,
                                   padding=pad_sym(horizontal=22, vertical=18))
        self.status_text = ft.Text("", size=12, color=theme.TEXT, left=24, bottom=20)
        self.startstop = widgets.StartStop(lambda e: self.on_start_pressed(),
                                           lambda e: self.stop(),
                                           lambda e: self.start_test_run())
        self.settings_panel = SettingsPanel(self)
        self.modal = ft.Container(visible=False, left=0, top=0, right=0, bottom=0,
                                  bgcolor="#66000000", alignment=center())
        self.modal.on_click = lambda e: self.close_dialog()      # клік поза вікном = закрити
        # прозора підкладка під вікном-оверлеєм: клік поза вікном закриває його
        self.overlay_scrim = ft.Container(visible=False, left=0, top=0, right=0, bottom=0,
                                          on_click=lambda e: self._dismiss_overlay())
        self.overlay = ft.Container(visible=False)       # велике вікно тексту з редактора
        self._overlay_close = None
        self.page.add(ft.Stack(
            [self.holder, self.status_text, self.startstop.control,
             self.settings_panel.control, self.overlay_scrim, self.overlay, self.modal],
            expand=True))

    def page_size(self) -> tuple[int, int]:
        """Розмір видимої області вікна програми (логічні пікселі)."""
        width = getattr(self.page, "width", None) or 960
        height = getattr(self.page, "height", None) or 620
        return int(width), int(height)

    def _on_resize(self, e=None) -> None:
        """Вікно змінило розмір: підлаштовуємо картки, панель налаштувань; вікно тексту ховаємо."""
        size = self.page_size()
        if size == getattr(self, "_last_size", None):
            return
        self._last_size = size
        self.hide_overlay()
        if self.editor is not None:
            self.editor.render()
        if self.settings_panel.control.visible:
            self.settings_panel.refresh()

    def set_view(self, control: ft.Control) -> None:
        self.holder.content = control
        self.page.update()
        if self.settings_panel.control.visible:
            self.settings_panel.refresh()      # кнопка адаптації залежить від поточного вікна

    def show_overlay(self, content: ft.Control, left: int, top: int, on_close=None) -> None:
        """Показує вікно поверх сторінки. on_close викликається, коли клацнули поза вікном."""
        self._overlay_close = on_close
        self.overlay.content = content
        self.overlay.left = left
        self.overlay.top = top
        self.overlay.visible = True
        self.overlay_scrim.visible = True
        self.overlay_scrim.update()
        self.overlay.update()

    def hide_overlay(self) -> None:
        self._overlay_close = None
        if self.overlay.visible or self.overlay_scrim.visible:
            self.overlay.visible = False
            self.overlay.content = None
            self.overlay_scrim.visible = False
            try:
                self.overlay.update()
                self.overlay_scrim.update()
            except Exception:
                log.debug("Не вдалося оновити оверлей", exc_info=True)

    def _dismiss_overlay(self) -> None:
        callback = self._overlay_close
        self.hide_overlay()
        if callback:
            try:
                callback()
            except Exception:
                log.exception("Помилка під час закриття вікна")

    STATUS_SECONDS = 5

    def status(self, text: str, error: bool = False) -> None:
        """Повідомлення внизу ліворуч; зникає через 5 секунд."""
        self._status_token += 1
        token = self._status_token
        self.status_text.value = text
        self.status_text.color = theme.RED if error else theme.TEXT
        try:
            self.status_text.update()
        except Exception:
            pass
        if text:
            timer = threading.Timer(self.STATUS_SECONDS, self._clear_status, args=(token,))
            timer.daemon = True
            timer.start()

    def _refresh_status(self) -> None:
        """Оновлює лише напис (оновлення всієї сторінки було б зайвим навантаженням);
        усю сторінку чіпаємо тільки якщо оновити сам напис не вдалося."""
        try:
            self.status_text.update()
        except Exception:
            try:
                self.page.update()
            except Exception:
                traceback.print_exc()

    def _clear_status(self, token: int) -> None:
        if token != self._status_token:      # з'явилось новіше повідомлення - не чіпаємо його
            return
        self.status_text.value = ""
        self._refresh_status()

    # ------------------------------------------------------------ модальне вікно
    def show_dialog(self, content: ft.Control, width: int = 440) -> None:
        """Модальне вікно з довільним вмістом; клік поза ним закриває його."""
        self.modal.content = ft.Container(
            content=content, width=width, padding=pad_all(22), bgcolor="white",
            border_radius=18, border=border_all(1, theme.GRAY),
            on_click=lambda e: None)           # клік усередині вікна не закриває його
        self.modal.visible = True
        self.modal.update()

    def close_dialog(self) -> None:
        if self.modal.visible:
            self.modal.visible = False
            try:
                self.modal.update()
            except Exception:
                log.debug("Не вдалося оновити модальне вікно", exc_info=True)

    def ask(self, text: str, buttons: list[tuple[str, object]], width: int = 440) -> None:
        """Невелике вікно з питанням і кнопками (підпис, дія). Клік поза вікном = «Скасувати»."""
        def wrap(action):
            def handler(e):
                self.close_dialog()
                if action:
                    try:
                        action()
                    except Exception:
                        log.exception("Помилка в дії діалогу")
                        self.status("Сталася помилка, деталі в logs/askep_rpa.log", error=True)
            return handler

        row = ft.Row([widgets.text_button(label, wrap(action)) for label, action in buttons],
                     alignment=ft.MainAxisAlignment.CENTER, spacing=12, wrap=True)
        self.show_dialog(
            ft.Column([ft.Text(text, size=15, text_align=ft.TextAlign.CENTER), row],
                      tight=True, spacing=18,
                      horizontal_alignment=ft.CrossAxisAlignment.CENTER), width)

    # ------------------------------------------------------------ бібліотека
    def reload_library(self) -> bool:
        """Читає всі файли з папки templates. Файл, який не вдалося прочитати, програма не чіпає."""
        roots, errors = self.store.load_all()
        self.library = Library(roots)
        self.selection.prune(self.library)
        if errors:
            self.status("Не вдалося прочитати: " + "; ".join(errors), error=True)
        return not errors

    def persist(self) -> bool:
        try:
            self.store.save_all(self.library.templates)
            return True
        except StorageError as error:
            log.error("Не вдалося зберегти шаблони: %s", error)
            self.status(str(error), error=True)
            return False

    def _saved_screen(self, template: Template):
        """Розмір екрана шаблону або найближчого материнського, у якого він записаний."""
        node = template
        while node is not None:
            if node.screen:
                return node.screen
            node = self.library.parent_of(node.id)
        return self.library.screen

    def current_screen(self):
        """Розмір екрана цього комп'ютера (або None, якщо Tk недоступний)."""
        return tuple(self.host.screen_size()) if self.host.available else None

    def save_settings(self) -> None:
        try:
            save_settings(self.settings)
        except StorageError as error:
            self.status(str(error), error=True)

    # ------------------------------------------------------------ головне вікно
    def show_main(self) -> None:
        self.hide_overlay()
        self.editor = None
        self.markers.clear()
        self.startstop.set_test_visible(False)
        view = MainView(self)
        self.set_view(view.build())
        view.restore_scroll()

    def toggle_check(self, node: Template) -> None:
        self.selection.toggle(self.library, node.id)
        self.show_main()

    def toggle_node(self, node: Template) -> None:
        node.expanded = not node.expanded
        self.persist()
        self.show_main()

    def new_template(self, parent_id) -> None:
        """Просто створює шаблон і лишає користувача на головному вікні."""
        template = Template(name="Новий шаблон")
        try:
            self.library.attach(template, parent_id)
        except KeyError:
            self.status("Материнський шаблон не знайдено.", error=True)
            return
        self.persist()
        self.show_main()

    def ask_delete_template(self, node: Template) -> None:
        extra = " разом з усіма дочірніми" if node.children else ""
        self.ask(f"Видалити шаблон «{node.name or 'без назви'}»{extra}?",
                 [("Видалити (зберегти копію)", lambda: self._delete_template(node.id, final=False)),
                  ("Видалити остаточно", lambda: self._delete_template(node.id, final=True)),
                  ("Скасувати", None)], width=620)

    def _delete_template(self, template_id: str, final: bool) -> None:
        node = self.library.find(template_id)
        if node is None:
            return
        is_root = self.library.parent_of(template_id) is None
        try:
            if is_root:
                self.library.remove(template_id)
                if final:
                    self.store.delete_root_file(node)
                else:
                    self.store.archive_root(node)
            else:
                if not final:
                    self.store.archive_subtree(node)       # копія спочатку, потім видалення
                self.library.remove(template_id)
        except (StorageError, OSError) as error:
            self.status(f"Не вдалося видалити: {error}", error=True)
            self.reload_library()
            self.show_main()
            return
        self.selection.prune(self.library)
        self.persist()
        self.show_main()
        if final:
            self.status("Шаблон видалено остаточно.")
        else:
            self.status(f"Шаблон видалено. Копія лежить у {config.TEMPLATES_DIR.name}/"
                        f"{self.store.deleted_dir.name}. Повернути: ⚙ → «Імпорт шаблону».")

    # ------------------------------------------------------------ редактор
    def open_editor(self, template: Template) -> None:
        number = self.library.numbering().get(template.id, "")
        self.markers.clear()
        try:
            self.editor = EditorView(self, template, number)
            self.set_view(self.editor.build())
            self.startstop.set_test_visible(True)
        except Exception as error:   # показуємо причину, а не мовчимо
            traceback.print_exc()
            self.editor = None
            self.status(f"Не вдалося відкрити редактор: {type(error).__name__}: {error}",
                        error=True)

    def save_editor(self) -> bool:
        editor = self.editor
        if editor is None:
            return False
        if not editor.name.strip():
            self.status("Дай шаблону назву (олівець біля заголовка).", error=True)
            return False
        target = editor.original
        target.name = editor.name.strip()
        target.actions = [a.copy() for a in editor.actions]
        target.screen = self.current_screen() or target.screen
        if self.persist():
            editor.dirty = False
            self.status("Збережено.")
            return True
        return False

    def save_editor_as_copy(self) -> bool:
        """Зберегти як копію: оригінал лишається таким, яким його востаннє зберігали, а зміни
        потрапляють у новий шаблон «Назва (копія)» (для материнського - разом з дочірніми)."""
        editor = self.editor
        if editor is None:
            return False
        name = editor.name.strip()
        if not name:
            self.status("Дай шаблону назву (олівець біля заголовка).", error=True)
            return False
        original = editor.original
        try:
            twin = Template.from_dict(original.to_dict())      # разом з усіма дочірніми
            renew_ids(twin)
            twin.name = f"{name} (копія)"
            twin.actions = [a.clone() for a in editor.actions]  # правки з редактора - у копію
            twin.screen = self.current_screen() or twin.screen
            siblings = self.library.siblings_of(original.id)
            index = next((i for i, n in enumerate(siblings) if n.id == original.id), len(siblings) - 1)
            siblings.insert(index + 1, twin)
        except Exception:
            log.exception("Не вдалося створити копію шаблону")
            self.status("Не вдалося створити копію, деталі в logs/askep_rpa.log", error=True)
            return False
        if not self.persist():
            return False
        editor.dirty = False
        log.info("Шаблон «%s» збережено як копію «%s»", name, twin.name)
        self.show_main()
        self.status(f"Створено копію «{twin.name}».")
        return True

    def leave_editor(self) -> None:
        editor = self.editor
        if editor is not None and editor.dirty:
            self.ask("Зберегти зміни в шаблоні?", [
                ("Зберегти", lambda: self.save_editor() and self.show_main()),
                ("Зберегти як копію", self.save_editor_as_copy),
                ("Не зберігати", self.show_main),
                ("Скасувати", None)], width=620)
            return
        self.show_main()

    # ------------------------------------------------------------ налаштування
    def toggle_settings(self) -> None:
        """Відкриває / закриває панель; ширина карток підлаштовується, щоб панель не перекривала їх."""
        self.settings_panel.toggle()
        self.hide_overlay()
        if self.editor is not None:
            self.set_view(self.editor.build())
        else:
            self.show_main()

    def refresh_settings(self) -> None:
        if self.settings_panel.control.visible:
            self.settings_panel.refresh()

    def apply_confidence(self, value) -> None:
        """Confidence (точність пошуку зображення) для виділених дій із зображенням; None - стандартна."""
        editor = self.editor
        if editor is None:
            return
        count = editor.apply_confidence(value)
        if not count:
            self.status("Серед виділених немає дій із зображенням.", error=True)
            return
        if value is None:
            self.status(f"Для {plural_actions(count)} повернено стандартний confidence "
                        f"({config.CONFIDENCE:g}).")
        else:
            self.status(f"Для {plural_actions(count)} confidence = {value:g}.")
        self.refresh_settings()

    def apply_delay(self, delay_ms) -> None:
        """Власна затримка для виділених у редакторі дій (None - повернути загальну)."""
        editor = self.editor
        if editor is None:
            return
        count = editor.apply_delay(delay_ms)
        if not count:
            self.status("Спершу виділи дії (квадрат із хрестиком праворуч від картки).", error=True)
            return
        if delay_ms is None:
            self.status(f"Для {plural_actions(count)} повернено загальну затримку.")
        else:
            self.status(f"Для {plural_actions(count)} затримка перед дією: {delay_ms} мс.")
        self.refresh_settings()

    def apply_control(self, mode: str) -> None:
        """Режим контролю для виділених у редакторі дій."""
        editor = self.editor
        if editor is None:
            return
        count = editor.apply_control(mode)
        if not count:
            self.status("Спершу виділи дії (квадрат із хрестиком праворуч від картки).",
                        error=True)
            return
        name = "мануальний контроль (Enter)" if mode == CONTROL_MANUAL else "аварійна зупинка (F8)"
        self.status(f"Для {plural_actions(count)} увімкнено: {name}.")
        self.refresh_settings()

    # ------------------------------------------------------------ імпорт дій з іншого шаблону
    def start_import_actions(self) -> None:
        """Налаштування -> «Імпорт дій»: обрати шаблон, потім дії, які треба скопіювати в поточний."""
        editor = self.editor
        if editor is None:
            return
        numbering = self.library.numbering()
        rows = []
        for root in self.library.templates:
            for node in root.walk():
                if node.id == editor.original.id:
                    continue                      # із самого себе імпортувати нема сенсу
                if not node.actions:
                    continue
                label = f"Шаблон {numbering.get(node.id, '')} · {node.name or 'без назви'}"
                rows.append(ft.Container(
                    content=ft.Row([ft.Text(label, size=14, color=theme.TEXT, expand=True),
                                    ft.Text(plural_actions(count_actions(node.actions)),
                                            size=12, color=theme.HINT)]),
                    padding=pad_sym(12, 9), border_radius=8, ink=True,
                    border=border_all(1, theme.GRAY),
                    on_click=lambda e, n=node: self._import_pick_actions(n, set())))
        if not rows:
            self.status("Немає інших шаблонів із діями, звідки можна імпортувати.", error=True)
            return
        self.show_dialog(ft.Column(
            [ft.Text("Імпорт дій: обери шаблон", size=16, weight=ft.FontWeight.BOLD),
             ft.Column(rows, spacing=6, scroll=ft.ScrollMode.AUTO, height=min(320, 52 * len(rows))),
             ft.Row([widgets.text_button("Скасувати", lambda e: self.close_dialog(), compact=True)],
                    alignment=ft.MainAxisAlignment.END)], tight=True, spacing=12), width=520)

    def _import_pick_actions(self, source: Template, chosen: set) -> None:
        """Крок 2: список дій шаблону-джерела (назва, якщо є, і функція) з квадратами вибору."""
        numbers = slot_numbers(source.actions)
        items = []

        def depth_of(target_id, actions=source.actions, depth=0):
            for a in actions:
                if a.id == target_id:
                    return depth
                found = depth_of(target_id, a.children, depth + 1)
                if found is not None:
                    return found
            return None

        for action, number in zip(walk_actions(source.actions), numbers):
            picked = action.id in chosen
            items.append(ft.Container(
                content=ft.Row(
                    [widgets.check_button(picked, lambda e, a=action: self._import_toggle(source, chosen, a)),
                     ft.Text(f"Дія {number}", size=12, color=theme.HINT, width=52),
                     ft.Text(action.describe(), size=13, color=theme.TEXT, expand=True,
                             max_lines=2, overflow=ft.TextOverflow.ELLIPSIS)],
                    spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER),
                margin=pad_only(left=22 * (depth_of(action.id) or 0))))
        all_ids = {a.id for a in walk_actions(source.actions)}
        everything = chosen == all_ids
        buttons = ft.Row([
            widgets.text_button("← Назад", lambda e: self.start_import_actions(), compact=True),
            widgets.text_button("Зняти всі" if everything else "Вибрати всі",
                                lambda e: self._import_pick_actions(
                                    source, set() if everything else set(all_ids)), compact=True),
            widgets.text_button(f"Імпортувати ({len(chosen)})",
                                lambda e: self._import_apply(source, chosen), compact=True)],
            alignment=ft.MainAxisAlignment.END, spacing=10, wrap=True)
        self.show_dialog(ft.Column(
            [ft.Text(f"Дії шаблону «{source.name or 'без назви'}»", size=16,
                     weight=ft.FontWeight.BOLD),
             ft.Text("Відміть дії, які треба скопіювати в поточний шаблон (вони додадуться в кінець).",
                     size=12, color=theme.HINT),
             ft.Column(items, spacing=6, scroll=ft.ScrollMode.AUTO,
                       height=min(320, 40 * len(items) + 8)), buttons],
            tight=True, spacing=10), width=560)

    def _import_toggle(self, source: Template, chosen: set, action) -> None:
        ids = {n.id for n in walk_actions([action])}   
        if action.id in chosen:
            chosen -= ids
        else:
            chosen |= ids
        self._import_pick_actions(source, chosen)

    def _import_apply(self, source: Template, chosen: set) -> None:
        editor = self.editor
        if editor is None:
            return
        if not chosen:
            self.status("Спершу відміть хоча б одну дію.", error=True)
            return
        try:
            copies = [a.clone() for a in restrict_tree(source.actions, chosen)]
            count = editor.import_actions(copies)
        except Exception:
            log.exception("Не вдалося імпортувати дії")
            self.status("Не вдалося імпортувати дії, деталі в logs/askep_rpa.log", error=True)
            return
        self.close_dialog()
        log.info("Імпортовано %d дій із шаблону «%s»", count, source.name)
        self.status(f"Імпортовано {plural_actions(count)} із шаблону «{source.name}».")

    def pick_library(self) -> None:
        """Додає шаблони з обраного файлу до проєкту (наявні шаблони лишаються)."""
        if not self.host.available:
            self.status("Файловий менеджер недоступний: не знайдено tkinter.", error=True)
            return
        start_dir = str(self.store.deleted_dir if self.store.deleted_dir.exists()
                        else config.TEMPLATES_DIR)
        path = self.host.pick_file("Файл із шаблонами Askep RPA", start_dir)
        if not path:
            return
        existing = {n.id for root in self.library.templates for n in root.walk()}
        try:
            added = self.store.import_file(path, existing)
        except (StorageError, OSError, ValueError, TypeError, AttributeError) as error:
            self.status(f"Не вдалося додати шаблони з файлу: {error}", error=True)
            return
        for root in added:
            self.library.attach(root)
        if not self.persist():
            return
        self.store.finish_import(path)
        if self.editor is None:
            self.show_main()
        names = ", ".join(f"«{r.name}»" for r in added)
        self.status(f"Додано {plural(len(added), 'шаблон', 'шаблони', 'шаблонів')}: {names}")

    def open_help(self) -> None:
        if config.HELP_URL:
            open_url(config.HELP_URL)
        else:
            self.status("Посилання на довідник ще не задано (app/config.py -> HELP_URL).")

    # ------------------------------------------------------------ запуск
    def on_start_pressed(self) -> None:
        if self.editor is not None:
            template = self.editor.as_template()      # лише шаблон, що редагується
            templates = [template]
        else:
            templates = self.selection.templates(self.library)
            if not templates:
                self.status("Спершу відміть хрестиком шаблон(и), які треба виконати.",
                            error=True)
                return
        self.begin_run(templates)

    def start_test_run(self) -> None:
        """Тестовий запуск: лише виділені дії (відмічені хрестиком праворуч від карток)."""
        editor = self.editor
        if editor is None:
            return
        actions = editor.selected_tree()
        if not actions:
            self.status("Спершу виділи хрестиком праворуч від карток одну чи кілька дій.",
                        error=True)
            return
        self.begin_run([Template(name=editor.name or "Тестовий запуск", actions=actions)],
                       test=True)

    def begin_run(self, templates: list[Template], test: bool = False) -> None:
        if self.recording is not None:
            return
        if self.runner is not None and self.runner.running:
            self.status("Уже виконується. Натисни «Стоп» або F8.", error=True)
            return
        found = own_problems(templates)
        if found:
            self.status(found[0], error=True)
            return
        actions = own_actions(templates)
        if not count_actions(actions):
            self.status("У відмічених шаблонах немає жодної дії.", error=True)
            return
        names = ", ".join(f"«{t.name or 'без назви'}»" for t in templates)
        if len(names) > 160:
            names = names[:157] + "…"
        what = "Справді почати тестовий запуск?" if test else "Справді почати?"
        self.ask(f"{what} До виконання: {plural_actions(count_actions(actions))}. Шаблони: {names}.",
                 [("Так, почати", lambda: self._launch(actions, templates)), ("Скасувати", None)])

    def _launch(self, actions, templates) -> None:
        self.hide_overlay()
        if self.editor is not None:
            self.editor.hide_markers()      # маркери не повинні перехоплювати клікання
        try:
            if self.backend is None:
                self.backend = PyAutoGuiBackend()
            if not self.keys_started:
                self.keys.start()
                self.keys_started = True
        except (BackendError, ImportError) as error:
            self.status(f"{error}", error=True)
            return
        now = tuple(self.backend.screen_size())
        for template in templates:
            saved = self._saved_screen(template)
            if saved and tuple(saved) != now:
                self.status(
                    f"Шаблон «{template.name}» створено для екрана {saved[0]}x{saved[1]}, а тут "
                    f"{now[0]}x{now[1]}. Відкрий його й скористайся «Адаптація під інший "
                    "пристрій» у налаштуваннях.", error=True)
                return
        batch = self.settings.batch_size       # скільки мануальних дій виконується після одного Enter
        self.runner = Runner(self.backend, self.keys, self._on_run_event,
                             step_delay=self.settings.delay_seconds)
        self.startstop.set_running(True)
        self.runner.start(actions, batch)

    # ------------------------------------------------------------ адаптація під інший екран
    def start_adaptation(self) -> None:
        editor = self.editor
        if editor is None:
            return
        if not self.host.available:
            self.status("Адаптація недоступна: не знайдено tkinter.", error=True)
            return
        if self.settings_panel.control.visible:
            self.settings_panel.toggle()
        rows = []
        for action, number in zip(walk_actions(editor.actions), slot_numbers(editor.actions)):
            if action.type == ACTION_KEY or action.uses_image or action.x is None or action.y is None:
                continue
            if action.type == ACTION_DRAG and (action.x2 is None or action.y2 is None):
                continue
            title = f"Дія {number}" + (f"–{number + 1}" if action.type == ACTION_DRAG else "")
            rows.append((action, title + (f" · {action.name}" if action.name else "")))
        if not rows:
            self.status("У шаблоні немає дій із заданими точками, які можна адаптувати.",
                        error=True)
            return
        chosen: set[str] = set()
        boxes: list[ft.Checkbox] = []

        def toggle(action_id):
            def handler(e):
                (chosen.add if e.control.value else chosen.discard)(action_id)
            return handler

        for action, title in rows:
            boxes.append(ft.Checkbox(label=title, value=False, on_change=toggle(action.id)))

        def select_all(e):
            everything = len(chosen) < len(rows)
            for box, (action, _) in zip(boxes, rows):
                box.value = everything
                (chosen.add if everything else chosen.discard)(action.id)
                box.update()

        def go(e):
            if not chosen:
                self.status("Відміть хоча б одну дію.", error=True)
                return
            self._confirm_adaptation(set(chosen))

        panel = ft.Container(
            width=480, padding=pad_sym(18, 14), bgcolor="white", border_radius=14,
            border=border_all(1.5, theme.BLUE),
            shadow=ft.BoxShadow(blur_radius=18, color="#55000000", offset=ft.Offset(0, 6)),
            content=ft.Column([
                ft.Text("Адаптація під інший пристрій", size=17, weight=ft.FontWeight.BOLD),
                ft.Text("Обери квадрати-дії, координати яких треба підігнати:", size=13),
                ft.Container(content=ft.Column(boxes, scroll=ft.ScrollMode.AUTO, spacing=0),
                             height=min(280, 40 * len(rows))),
                ft.Row([widgets.text_button("Вибрати всі", select_all, compact=True),
                        widgets.text_button("Далі", go, compact=True),
                        widgets.text_button("Скасувати", lambda e: self.hide_overlay(),
                                            color=theme.TEXT, compact=True)],
                       spacing=10)], tight=True, spacing=10))
        self.show_overlay(panel, left=240, top=90)

    def _confirm_adaptation(self, chosen: set) -> None:
        editor = self.editor
        items = []
        for action, number in zip(editor.actions, slot_numbers(editor.actions)):
            if action.id not in chosen:
                continue
            items.append((f"{action.id}:0", str(number), action.x, action.y))
            if action.type == ACTION_DRAG:
                items.append((f"{action.id}:1", str(number + 1), action.x2, action.y2))
        self.hide_overlay()
        squares = plural(len(items), "квадрат", "квадрати", "квадратів")
        self.ask(f"Вікно програми зникне, а на екрані з'являться {squares} у спільній рамці. "
                 "Пересувай рамку за край чи квадрат і розтягуй за маркери; потім натисни "
                 "«Застосувати» у плашці вгорі екрана. Продовжити?",
                 [("Так, продовжити", lambda: self._begin_adaptation(items)),
                  ("Скасувати", None)])

    def _begin_adaptation(self, items: list) -> None:
        self.editor.hide_markers()
        self._minimize(True)
        AdaptSession(self.host, items, self._adapt_done).start()

    def _adapt_done(self, result) -> None:
        """Викликається з потоку Tk після «Застосувати» / «Скасувати»."""
        self._minimize(False)
        editor = self.editor
        if result is None or editor is None:
            self.status("Адаптацію скасовано, координати не змінено.")
            return
        by_id = {a.id: a for a in walk_actions(editor.actions)}
        changed: set[str] = set()
        for key, (x, y) in result.items():
            action_id, which = key.split(":")
            action = by_id.get(action_id)
            if action is None:
                continue
            if which == "0":
                action.x, action.y = x, y
            else:
                action.x2, action.y2 = x, y
            self.markers.remove(f"{action_id}:0")
            self.markers.remove(f"{action_id}:1")
            changed.add(action_id)
        editor.dirty = True
        if self.host.available:                       # нові квадрати одразу видно - виходити з шаблону не треба
            editor.visible.update(changed)
        editor.render()
        if self.host.available:
            for action_id in changed:
                self.markers.set_visible(f"{action_id}:0", True)
                if by_id[action_id].type == ACTION_DRAG:
                    self.markers.set_visible(f"{action_id}:1", True)
        self.status("Координати змінено. Перевір їх оком (👁) і натисни «Зберегти».")

    # ------------------------------------------------------------ запис шаблону
    def start_recording(self) -> None:
        if self.recording is not None:
            return
        if self.runner is not None and self.runner.running:
            self.status("Спершу зупини виконання («Стоп» або F8).", error=True)
            return
        self.ask("Записати шаблон? Вікно згорнеться, а все, що ви зробите мишею (ліва кнопка) "
                 "і клавіатурою, буде записано. Щоб завершити запис, натисніть F8.",
                 [("Почати запис", self._begin_recording), ("Скасувати", None)])

    def _begin_recording(self) -> None:
        try:
            from app.engine.recording import RecordingSession
            session = RecordingSession(on_stop=self._finish_recording)
            session.start()
        except ImportError:
            self.status("Не встановлено pynput. Виконай: pip install -r requirements.txt",
                        error=True)
            return
        except Exception as error:
            self.status(f"Не вдалося почати запис: {type(error).__name__}: {error}", error=True)
            return
        self.recording = session
        self._minimize(True)
        self.hud.show("● Йде запис ваших дій · F8 - завершити запис")

    def _finish_recording(self) -> None:
        session, self.recording = self.recording, None
        if session is None:
            return
        actions = session.stop()
        self.hud.hide()
        self._minimize(False)
        if not actions:
            self.status("Нічого не записано: шаблон не створено.", error=True)
            return
        stamp = datetime.datetime.now().strftime("%d.%m %H:%M")
        template = Template(name=f"Запис {stamp}", actions=actions, screen=self.current_screen())
        self.library.attach(template, None)
        self.persist()
        self.show_main()
        self.status(f"Записано: {plural_actions(len(actions))}. Шаблон «{template.name}» "
                    "створено; відкрий його олівцем, щоб переглянути чи змінити.")

    def stop(self) -> None:
        if self.runner is not None:
            self.runner.stop()

    def _minimize(self, value: bool) -> None:
        window_set(self.page, "minimized", value)
        if not value:  # повернути вікно на передній план
            window_set(self.page, "always_on_top", True)
            self.page.update()
            window_set(self.page, "always_on_top", False)
        try:
            self.page.update()
        except Exception:
            log.debug("page.update під час згортання не вдалося", exc_info=True)
        # напряму через Windows: стан Flet міг розійтись зі справжнім станом вікна
        if value:
            winutil.minimize(config.APP_NAME)
        else:
            winutil.restore(config.APP_NAME)

    def _on_run_event(self, kind: str, data: dict) -> None:
        total = data.get("total", 0)
        if kind == "waiting":
            if data["first"]:
                self._minimize(True)
                self.hud.show(f"Askep RPA: до виконання {plural_actions(total)}. "
                              "Натисни Enter, щоб почати · F8 - зупинка")
            else:
                self.hud.show(f"Виконано {data['done']} з {total}. Далі мануальна дія: перевір "
                              "і натисни Enter · F8 - зупинка")
            return
        if kind == "searching":
            self.hud.show("Askep RPA: очікую на елемент на екрані… · Space - пропустити · "
                          "Shift + Space - лише цю дочірню дію · F8 - зупинка")
            return
        if kind in ("step", "skipped"):
            self.hud.hide()
            if kind == "step" and winutil.ensure_hidden(config.APP_NAME):
                log.info("Вікно програми було на передньому плані - згорнуто перед дією")
            return
        self.hud.hide()
        self._minimize(False)
        self.startstop.set_running(False)
        if kind == "finished":
            self.status(f"Готово. Виконано: {plural_actions(data['done'])}.")
        elif kind == "stopped":
            reason = f" ({data['reason']})" if data.get("reason") else ""
            self.status(f"Зупинено{reason}. Виконано: {plural_actions(data['done'])} із {total}.")
        elif kind == "error":
            self.status(f"Помилка: {data['message']}", error=True)
