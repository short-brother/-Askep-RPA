"""Точка входу Askep RPA: запускає вікно Flet."""
from app.dpi import make_dpi_aware

make_dpi_aware()   # має бути ДО створення будь-яких вікон

from app.logs import setup_logging  # noqa: E402

setup_logging()

import flet as ft  # noqa: E402

from app import config  # noqa: E402
from app.ui.app import AskepRPA  # noqa: E402


def _log_environment() -> None:
    import logging
    import platform
    import sys
    from importlib import metadata
    log = logging.getLogger("askep_rpa")
    try:
        flet_version = metadata.version("flet")
    except Exception:
        flet_version = getattr(ft, "__version__", "?")
    log.info("Askep RPA: Python %s, Flet %s, %s, %s", platform.python_version(), flet_version, platform.platform(),
             "exe" if getattr(sys, "frozen", False) else "термінал (python main.py)")


def main(page: ft.Page) -> None:
    AskepRPA(page)


if __name__ == "__main__":
    # У новіших версіях Flet запуск - ft.run, у старіших - ft.app
    _log_environment()
    run = getattr(ft, "run", None) or ft.app
    run(main, assets_dir=str(config.ASSETS_DIR))
