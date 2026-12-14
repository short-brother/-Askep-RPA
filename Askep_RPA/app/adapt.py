"""Геометрія «рамки» для адаптації координат під інший екран (як фігура в PowerPoint).

Рамка охоплює всі вибрані точки з відступом. Її можна пересувати та розтягувати за 8 маркерів
(кути й середини сторін) у двох площинах; кожна точка зберігає своє відносне положення в рамці.
Модуль не залежить від Tk і Flet - тому перевіряється тестами.
"""
from __future__ import annotations

PAD = 34          # відступ рамки від крайніх точок
MIN_SIZE = 24     # менше рамку стискати не можна
HANDLES = ("tl", "t", "tr", "l", "r", "bl", "b", "br")


class AdaptFrame:
    def __init__(self, points: list[tuple[int, int]], screen: tuple[int, int],
                 pad: int = PAD):
        if not points:
            raise ValueError("Немає точок для адаптації")
        xs = [p[0] for p in points]
        ys = [p[1] for p in points]
        self.screen = screen
        self.origin = (min(xs) - pad, min(ys) - pad, max(xs) + pad, max(ys) + pad)
        self.rect = self.origin
        self._base = self.rect

    # --- жест: begin -> move_by / resize_by (від початку жесту) ---
    def begin(self) -> None:
        self._base = self.rect

    def move_by(self, dx: int, dy: int) -> None:
        l, t, r, b = self._base
        w_screen, h_screen = self.screen
        dx = max(-l, min(dx, w_screen - 1 - r))
        dy = max(-t, min(dy, h_screen - 1 - b))
        self.rect = (l + dx, t + dy, r + dx, b + dy)

    def resize_by(self, handle: str, dx: int, dy: int) -> None:
        if handle not in HANDLES:
            raise ValueError(handle)
        l, t, r, b = self._base
        w_screen, h_screen = self.screen
        if "l" in handle:
            l = max(0, min(l + dx, r - MIN_SIZE))
        if "r" in handle:
            r = min(w_screen - 1, max(r + dx, l + MIN_SIZE))
        if handle.startswith("t"):
            t = max(0, min(t + dy, b - MIN_SIZE))
        if handle.startswith("b"):
            b = min(h_screen - 1, max(b + dy, t + MIN_SIZE))
        self.rect = (l, t, r, b)

    # --- відображення точок ---
    def map(self, x: int, y: int) -> tuple[int, int]:
        l0, t0, r0, b0 = self.origin
        l, t, r, b = self.rect
        sx = (r - l) / (r0 - l0)
        sy = (b - t) / (b0 - t0)
        w_screen, h_screen = self.screen
        nx = round(l + (x - l0) * sx)
        ny = round(t + (y - t0) * sy)
        return (max(0, min(nx, w_screen - 1)), max(0, min(ny, h_screen - 1)))

    def handle_points(self) -> dict[str, tuple[int, int]]:
        l, t, r, b = self.rect
        cx, cy = (l + r) // 2, (t + b) // 2
        return {"tl": (l, t), "t": (cx, t), "tr": (r, t), "l": (l, cy), "r": (r, cy),
                "bl": (l, b), "b": (cx, b), "br": (r, b)}
