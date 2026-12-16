"""Невидимі «рухомі квадрати» (маркери) поверх екрана, діалог вибору файлу та підказка.

Flet не вміє малювати прозорі вікна поверх усього екрана, тому цю частину робить
стандартний Tkinter (він є в Python для Windows). Усі виклики Tk виконуються
в одному окремому потоці - TkHost.
"""
from __future__ import annotations

import queue
import threading
from typing import Callable, Optional

MARKER_SIZE = 44                      # сторона квадрата
MARKER_ALPHA = 0.65                    # прозорість рухомих квадратів (1 - непрозорі)
MARKER_W = MARKER_SIZE
MARKER_H = MARKER_SIZE + MARKER_SIZE // 2   # квадрат + «промені» до точки (кут 90°)
TRANSPARENT = "#010203"
BLUE = "#4472C4"


class TkHost:
    """Окремий потік із прихованим вікном Tk; решта програми передає йому завдання."""

    def __init__(self):
        self._tasks: "queue.Queue[Callable[[], None]]" = queue.Queue()
        self._ready = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self.available = False
        self.root = None
        self.tk = None

    def start(self) -> bool:
        if self._thread is None:
            self._thread = threading.Thread(target=self._loop, daemon=True)
            self._thread.start()
            self._ready.wait(5)
        return self.available

    def _loop(self) -> None:
        try:
            import tkinter as tk
            self.tk = tk
            self.root = tk.Tk()
            self.root.withdraw()
            self.available = True
        except Exception:
            self.available = False
            self._ready.set()
            return
        self._ready.set()
        self.root.after(25, self._pump)
        self.root.mainloop()

    def _pump(self) -> None:
        try:
            while True:
                self._tasks.get_nowait()()
        except queue.Empty:
            pass
        except Exception:
            pass
        self.root.after(25, self._pump)

    def post(self, func: Callable[[], None]) -> None:
        if self.available:
            self._tasks.put(func)

    def call(self, func: Callable[[], object], timeout: float = 600):
        """Виконує func у потоці Tk і чекає результат."""
        if not self.available:
            return None
        done = threading.Event()
        box: dict = {}

        def wrapper():
            try:
                box["value"] = func()
            finally:
                done.set()

        self._tasks.put(wrapper)
        done.wait(timeout)
        return box.get("value")

    def screen_size(self) -> tuple[int, int]:
        return self.call(lambda: (self.root.winfo_screenwidth(),
                                  self.root.winfo_screenheight())) or (1920, 1080)

    def pick_file(self, title: str, initial_dir: str = "") -> str:
        """Діалог «Відкрити файл» (файловий менеджер). Порожній рядок - скасовано."""
        def ask():
            from tkinter import filedialog
            self.root.attributes("-topmost", True)
            try:
                return filedialog.askopenfilename(
                    parent=self.root, title=title, initialdir=initial_dir or None,
                    filetypes=[("Файли шаблонів (*.json)", "*.json"), ("Усі файли", "*.*")])
            finally:
                self.root.attributes("-topmost", False)
        return self.call(ask) or ""


class _Marker:
    """Один квадрат із числом і «променями», що сходяться в точці дії (під кутом 90°)."""

    def __init__(self, host: TkHost, label: str, x: Optional[int], y: Optional[int],
                 on_move: Callable[[int, int], None], shift: int = 0):
        self.host = host
        self.shift = shift           # зсув, щоб два маркери переносу не лягли один на одного
        self.label = label
        self.on_move = on_move
        self.tip = (x, y)            # піксель, на який вказує нижній вістря
        self.win = None
        self.canvas = None
        self.shown = False
        self._drag_from = None

    # --- усе нижче викликається лише в потоці Tk ---
    def _build(self) -> None:
        tk = self.host.tk
        self.win = tk.Toplevel(self.host.root)
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        try:
            self.win.attributes("-transparentcolor", TRANSPARENT)   # Windows
        except Exception:
            pass
        try:
            self.win.attributes("-alpha", MARKER_ALPHA)             # напівпрозорий квадрат
        except Exception:
            pass
        self.win.configure(bg=TRANSPARENT)
        self.canvas = tk.Canvas(self.win, width=MARKER_W, height=MARKER_H,
                                bg=TRANSPARENT, highlightthickness=0, cursor="fleur")
        self.canvas.pack()
        self.canvas.bind("<ButtonPress-1>", self._press)
        self.canvas.bind("<B1-Motion>", self._motion)
        self.canvas.bind("<ButtonRelease-1>", self._release)
        self._draw()
        self.win.withdraw()

    def _draw(self) -> None:
        c, s = self.canvas, MARKER_SIZE
        c.delete("all")
        # один суцільний контур «шпильки»: квадрат і трикутник-вістря без згладжування,
        # тож гілки внизу сходяться рівно в точці й не викривлюються
        c.create_polygon(1, 1, s - 1, 1, s - 1, s - 1, s // 2, MARKER_H - 1, 1, s - 1,
                         fill="white", outline=BLUE, width=2, joinstyle="miter")
        c.create_line(1, s - 1, s - 1, s - 1, fill=BLUE, width=2)      # нижня сторона квадрата
        c.create_text(s // 2, s // 2, text=self.label, fill="black",
                      font=("Segoe UI", 14, "bold"))

    def _place(self) -> None:
        x, y = self.tip
        if x is None or y is None:   # ще не задано - ставимо біля центру екрана
            x = self.host.root.winfo_screenwidth() // 2 + self.shift
            y = self.host.root.winfo_screenheight() // 2
        self.win.geometry(f"{MARKER_W}x{MARKER_H}+{x - MARKER_W // 2}+{y - MARKER_H + 1}")

    def show(self) -> None:
        if self.win is None:
            self._build()
        self._place()
        self.win.deiconify()
        self.win.attributes("-topmost", True)
        self.shown = True

    def hide(self) -> None:
        if self.win is not None:
            self.win.withdraw()
        self.shown = False

    def destroy(self) -> None:
        if self.win is not None:
            self.win.destroy()
            self.win = None

    def set_label(self, label: str) -> None:
        self.label = label
        if self.canvas is not None:
            self._draw()

    def _press(self, event) -> None:
        self._drag_from = (event.x_root, event.y_root, self.win.winfo_x(), self.win.winfo_y())

    def _motion(self, event) -> None:
        if not self._drag_from:
            return
        sx, sy, wx, wy = self._drag_from
        self.win.geometry(f"+{wx + event.x_root - sx}+{wy + event.y_root - sy}")

    def _release(self, event) -> None:
        self._drag_from = None
        tip = (self.win.winfo_x() + MARKER_W // 2, self.win.winfo_y() + MARKER_H - 1)
        self.tip = tip
        try:
            self.on_move(*tip)
        except Exception:
            pass


class Markers:
    """Набір маркерів редактора: створити, показати/сховати, перенумерувати, видалити."""

    def __init__(self, host: TkHost):
        self.host = host
        self._items: dict[str, _Marker] = {}
        self._known: set[str] = set()         # ключі, про які вже подано завдання (читається з потоку інтерфейсу)

    def known(self, key: str) -> bool:
        return key in self._known

    def ensure(self, key: str, label: str, x: Optional[int], y: Optional[int],
               on_move: Callable[[int, int], None]) -> None:
        self._known.add(key)
        def job():
            marker = self._items.get(key)
            if marker is None:
                self._items[key] = _Marker(self.host, label, x, y, on_move,
                                           shift=80 if key.endswith(':1') else 0)
            else:
                marker.on_move = on_move
                marker.set_label(label)
        self.host.post(job)

    def move_to(self, key: str, x: int, y: int) -> None:
        """Переставляє маркер (коли групу тягнуть за один із квадратів)."""
        def job():
            marker = self._items.get(key)
            if marker is not None:
                marker.tip = (x, y)
                if marker.shown:
                    marker._place()
        self.host.post(job)

    def set_visible(self, key: str, visible: bool) -> None:
        def job():
            marker = self._items.get(key)
            if marker is not None:
                marker.show() if visible else marker.hide()
        self.host.post(job)

    def set_label(self, key: str, label: str) -> None:
        self.host.post(lambda: self._items[key].set_label(label) if key in self._items else None)

    def remove(self, key: str) -> None:
        self._known.discard(key)
        def job():
            marker = self._items.pop(key, None)
            if marker is not None:
                marker.destroy()
        self.host.post(job)

    def hide_all(self) -> None:
        def job():
            for marker in self._items.values():
                marker.hide()
        self.host.post(job)

    def clear(self) -> None:
        self._known.clear()
        def job():
            for marker in self._items.values():
                marker.destroy()
            self._items.clear()
        self.host.post(job)


class Hud:
    """Маленька підказка зверху екрана, поки головне вікно згорнуте (чекаємо Enter)."""

    def __init__(self, host: TkHost):
        self.host = host
        self._win = None
        self._label = None

    def show(self, text: str) -> None:
        def job():
            tk = self.host.tk
            if self._win is None:
                self._win = tk.Toplevel(self.host.root)
                self._win.overrideredirect(True)
                self._win.attributes("-topmost", True)
                try:
                    self._win.attributes("-alpha", 0.92)
                except Exception:
                    pass
                self._label = tk.Label(self._win, text=text, bg="#EEF1F4", fg="black",
                                       font=("Segoe UI", 12), padx=14, pady=8,
                                       relief="solid", bd=1)
                self._label.pack()
            self._label.config(text=text)
            self._win.update_idletasks()
            width = self._win.winfo_reqwidth()
            screen_w = self.host.root.winfo_screenwidth()
            self._win.geometry(f"+{(screen_w - width) // 2}+8")
            self._win.deiconify()
        self.host.post(job)

    def hide(self) -> None:
        def job():
            if self._win is not None:
                self._win.withdraw()
        self.host.post(job)


class AdaptSession:
    """Режим «адаптація»: на весь екран прозоре вікно з усіма вибраними квадратами в рамці.

    Рамку можна пересувати (за край або будь-який квадрат) і розтягувати за 8 маркерів.
    Окрема плашка вгорі екрана має кнопки «Застосувати» / «Скасувати».
    """

    HIT = 10

    def __init__(self, host: TkHost, items: list, on_done: Callable[[Optional[dict]], None]):
        # items: [(key, label, x, y)]; on_done(None) - скасовано, інакше {key: (x, y)}
        self.host = host
        self.items = items
        self.on_done = on_done
        self.win = self.bar = self.canvas = None
        self.frame = None
        self._gesture = None

    def start(self) -> None:
        self.host.post(self._build)

    # --- усе нижче виконується в потоці Tk ---
    def _build(self) -> None:
        from app.adapt import AdaptFrame
        tk = self.host.tk
        width, height = self.host.root.winfo_screenwidth(), self.host.root.winfo_screenheight()
        self.frame = AdaptFrame([(x, y) for _, _, x, y in self.items], (width, height))
        self.win = tk.Toplevel(self.host.root)
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        try:
            self.win.attributes("-transparentcolor", TRANSPARENT)
        except Exception:
            pass
        self.win.configure(bg=TRANSPARENT)
        self.win.geometry(f"{width}x{height}+0+0")
        self.canvas = tk.Canvas(self.win, width=width, height=height, bg=TRANSPARENT,
                                highlightthickness=0)
        self.canvas.pack()
        self.canvas.bind("<ButtonPress-1>", self._press)
        self.canvas.bind("<B1-Motion>", self._motion)
        self.canvas.bind("<ButtonRelease-1>", self._release)
        self.canvas.bind("<Motion>", self._hover)

        self.bar = tk.Toplevel(self.host.root)
        self.bar.overrideredirect(True)
        self.bar.attributes("-topmost", True)
        box = tk.Frame(self.bar, bg="#EEF1F4", bd=1, relief="solid", padx=10, pady=6)
        box.pack()
        tk.Label(box, bg="#EEF1F4", font=("Segoe UI", 11),
                 text="Пересувай рамку за край чи квадрат, розтягуй за маркери").pack(
            side="left", padx=(0, 10))
        tk.Button(box, text="Застосувати", command=lambda: self._finish(True),
                  font=("Segoe UI", 11, "bold"), fg="#2E7D32").pack(side="left", padx=4)
        tk.Button(box, text="Скасувати", command=lambda: self._finish(False),
                  font=("Segoe UI", 11)).pack(side="left", padx=4)
        self.bar.update_idletasks()
        self.bar.geometry(f"+{(width - self.bar.winfo_reqwidth()) // 2}+8")
        self._draw()

    def _pins(self):
        return [(key, label, *self.frame.map(x, y)) for key, label, x, y in self.items]

    def _draw(self) -> None:
        c, s = self.canvas, MARKER_SIZE
        c.delete("all")
        l, t, r, b = self.frame.rect
        c.create_rectangle(l, t, r, b, outline=BLUE, width=2, dash=(6, 4))
        for hx, hy in self.frame.handle_points().values():
            c.create_rectangle(hx - 5, hy - 5, hx + 5, hy + 5, fill="white", outline=BLUE, width=2)
        for _, label, x, y in self._pins():
            left, top = x - s // 2, y - MARKER_H + 1
            c.create_rectangle(left, top, left + s, top + s, fill="white", outline=BLUE, width=2)
            c.create_line(left, top + s, x, y, left + s, top + s, fill=BLUE, width=2)
            c.create_text(x, top + s // 2, text=label, font=("Segoe UI", 13, "bold"))

    def _hit(self, ex: int, ey: int):
        """Що під курсором: ('handle', назва) / ('move', None) / (None, None)."""
        for name, (hx, hy) in self.frame.handle_points().items():
            if abs(ex - hx) <= self.HIT and abs(ey - hy) <= self.HIT:
                return "handle", name
        s = MARKER_SIZE
        for _, _, x, y in self._pins():
            if x - s // 2 <= ex <= x + s // 2 and y - MARKER_H <= ey <= y:
                return "move", None
        l, t, r, b = self.frame.rect
        near_x = l - 5 <= ex <= r + 5
        near_y = t - 5 <= ey <= b + 5
        on_edge = ((abs(ex - l) <= 5 or abs(ex - r) <= 5) and near_y) or \
                  ((abs(ey - t) <= 5 or abs(ey - b) <= 5) and near_x)
        return ("move", None) if on_edge else (None, None)

    _CURSORS = {"tl": "size_nw_se", "br": "size_nw_se", "tr": "size_ne_sw", "bl": "size_ne_sw",
                "t": "sb_v_double_arrow", "b": "sb_v_double_arrow",
                "l": "sb_h_double_arrow", "r": "sb_h_double_arrow"}

    def _hover(self, event) -> None:
        kind, name = self._hit(event.x, event.y)
        cursor = self._CURSORS.get(name, "fleur") if kind else ""
        self.canvas.configure(cursor=cursor)

    def _press(self, event) -> None:
        kind, name = self._hit(event.x, event.y)
        if kind is None:
            return
        self.frame.begin()
        self._gesture = (kind, name, event.x, event.y)

    def _motion(self, event) -> None:
        if not self._gesture:
            return
        kind, name, sx, sy = self._gesture
        dx, dy = event.x - sx, event.y - sy
        if kind == "move":
            self.frame.move_by(dx, dy)
        else:
            self.frame.resize_by(name, dx, dy)
        self._draw()

    def _release(self, event) -> None:
        self._gesture = None

    def _finish(self, apply: bool) -> None:
        result = {key: (x, y) for key, _, x, y in self._pins()} if apply else None
        for window in (self.win, self.bar):
            if window is not None:
                window.destroy()
        self.win = self.bar = None
        try:
            self.on_done(result)
        except Exception:
            pass
