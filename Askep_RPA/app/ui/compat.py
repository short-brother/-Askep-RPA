"""Невеликі «перекладачі» між версіями Flet (назви в різних версіях відрізняються)."""
import webbrowser

import flet as ft

Icons = getattr(ft, "Icons", None) or ft.icons
Colors = getattr(ft, "Colors", None) or ft.colors


def _pick(new_name: str, old_name: str, method: str):
    new = getattr(ft, new_name, None)
    if new is not None and hasattr(new, method):
        return getattr(new, method)
    return getattr(getattr(ft, old_name), method)


def border_all(width, color):
    return _pick("Border", "border", "all")(width, color)


def pad_only(**kw):
    return _pick("Padding", "padding", "only")(**kw)


def pad_sym(horizontal=0, vertical=0):
    return _pick("Padding", "padding", "symmetric")(horizontal=horizontal, vertical=vertical)


def pad_all(value):
    return _pick("Padding", "padding", "all")(value)


def margin_only(**kw):
    return _pick("Margin", "margin", "only")(**kw)


def center():
    return ft.Alignment(0, 0)


def center_left():
    return ft.Alignment(-1, 0)


def window_set(page, name: str, value) -> None:
    """page.window.<name> у нових версіях, page.window_<name> у старих."""
    try:
        window = getattr(page, "window", None)
        if window is not None and hasattr(window, name):
            setattr(window, name, value)
        else:
            setattr(page, f"window_{name}", value)
    except Exception:
        pass


def open_url(url: str) -> None:
    webbrowser.open(url)
