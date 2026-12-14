"""Точка входу Askep RPA: запускає вікно Flet."""
from app.dpi import make_dpi_aware

make_dpi_aware()   # має бути ДО створення будь-яких вікон

from app.logs import setup_logging  # noqa: E402

setup_logging()

import flet as ft  # noqa: E402

from app import config  # noqa: E402
from app.ui.app import AskepRPA  # noqa: E402


def main(page: ft.Page) -> None:
    AskepRPA(page)


if __name__ == "__main__":
    # У новіших версіях Flet запуск - ft.run, у старіших - ft.app
    run = getattr(ft, "run", None) or ft.app
    run(main, assets_dir=str(config.ASSETS_DIR))
