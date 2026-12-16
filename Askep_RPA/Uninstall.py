"""Askep RPA - Uninstall. Окрема невелика програма (збирається в Uninstall.exe), яка прибирає
Askep RPA з комп'ютера. Сам Askep RPA нічого не видаляє.

Що видаляється (лише у теці програми): «Askep RPA.exe», тека «_internal», «templates», «logs»,
«settings.json». Саму теку прибираємо, тільки якщо після цього вона порожня, тож «Завантаження»
чи «Робочий стіл» не постраждають. Шаблони можна перед цим скопіювати в «Документи».
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

APP_EXE = "Askep RPA.exe"
DATA_NAMES = ("templates",)                      # дані користувача
PROGRAM_NAMES = (APP_EXE, "_internal", "logs", "settings.json", "assets")


def own_dir() -> Path:
    """Тека, де лежить Uninstall.exe (або цей скрипт)."""
    base = sys.executable if getattr(sys, "frozen", False) else __file__
    return Path(base).resolve().parent


def looks_like_app_dir(folder: Path) -> bool:
    return (folder / APP_EXE).exists()


def targets(folder: Path, keep_templates: bool) -> list[Path]:
    names = PROGRAM_NAMES + (() if keep_templates else DATA_NAMES)
    return [folder / name for name in names if (folder / name).exists()]


def backup_templates(folder: Path, documents: Path | None = None) -> Path | None:
    source = folder / "templates"
    if not source.exists():
        return None
    target = (documents or Path.home() / "Documents") / f"Askep RPA - шаблони {datetime.now():%Y-%m-%d %H-%M}"
    shutil.copytree(source, target, dirs_exist_ok=True)
    return target


def remove_paths(paths: list[Path]) -> list[str]:
    """Видаляє файли й теки. Повертає опис того, що видалити не вдалося."""
    failed = []
    for path in paths:
        try:
            if path.is_dir():
                shutil.rmtree(path)
            else:
                path.unlink()
        except OSError as error:
            failed.append(f"{path.name}: {error}")
    return failed


def make_cleanup_script(own_files: list[Path], folder: Path) -> str:
    """.bat: чекає завершення Uninstall, видаляє його самого, порожню теку та себе."""
    lines = ["@echo off", "chcp 65001 >nul", "ping 127.0.0.1 -n 3 >nul"]
    lines += [f'del /f /q "{p}" 2>nul' for p in own_files]
    lines.append(f'rmdir "{folder}" 2>nul')            # без /s: лише якщо тека порожня
    lines.append('(goto) 2>nul & del /f /q "%~f0"')
    return "\r\n".join(lines) + "\r\n"


def uninstall(folder: Path, keep_templates: bool) -> tuple[list[str], Path | None]:
    backup = backup_templates(folder) if keep_templates else None
    failed = remove_paths(targets(folder, keep_templates))
    own = Path(sys.executable).resolve() if getattr(sys, "frozen", False) else None
    if own is not None and own.parent == folder:
        script = Path(tempfile.gettempdir()) / "askep_rpa_cleanup.bat"
        script.write_text(make_cleanup_script([own], folder), encoding="utf-8")
        flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NO_WINDOW", 0)
        subprocess.Popen(["cmd", "/c", str(script)], creationflags=flags, close_fds=True,
                         cwd=str(script.parent))
    else:
        try:
            folder.rmdir()
        except OSError:
            pass
    return failed, backup


def main() -> None:
    import tkinter as tk
    from tkinter import filedialog, messagebox

    root = tk.Tk()
    root.title("Askep RPA - Uninstall")
    root.resizable(False, False)
    folder = own_dir()
    state = {"folder": folder}
    keep = tk.BooleanVar(value=True)

    path_label = tk.Label(root, text="", wraplength=420, justify="left")
    status = tk.Label(root, text="", fg="#B00020", wraplength=420, justify="left")

    def refresh():
        path_label.config(text=f"Тека програми:\n{state['folder']}")
        status.config(text="" if looks_like_app_dir(state["folder"]) else
                      f"У цій теці немає «{APP_EXE}». Обери теку, де лежить Askep RPA.")

    def choose():
        picked = filedialog.askdirectory(title="Тека з Askep RPA", initialdir=str(state["folder"]))
        if picked:
            state["folder"] = Path(picked)
            refresh()

    def run():
        target = state["folder"]
        if not looks_like_app_dir(target):
            messagebox.showwarning("Askep RPA", f"У теці немає «{APP_EXE}».")
            return
        if not messagebox.askyesno("Askep RPA", "Видалити Askep RPA з цього комп'ютера?"):
            return
        try:
            failed, backup = uninstall(target, keep.get())
        except Exception as error:
            messagebox.showerror("Askep RPA", f"Не вдалося видалити: {error}")
            return
        text = "Askep RPA видалено."
        if backup:
            text += f"\nКопію шаблонів збережено тут:\n{backup}"
        if failed:
            text += "\n\nНе вдалося видалити (закрий програму й повтори):\n" + "\n".join(failed)
        messagebox.showinfo("Askep RPA", text)
        root.destroy()

    tk.Label(root, text="Видалення Askep RPA", font=("Segoe UI", 14, "bold")).pack(padx=20, pady=(16, 6))
    path_label.pack(padx=20, anchor="w")
    tk.Button(root, text="Змінити теку…", command=choose).pack(padx=20, pady=4, anchor="w")
    tk.Checkbutton(root, text="Зберегти шаблони (копія в «Документи»)", variable=keep).pack(padx=20, anchor="w")
    status.pack(padx=20, pady=4, anchor="w")
    row = tk.Frame(root)
    row.pack(pady=(8, 16))
    tk.Button(row, text="Видалити", fg="#B00020", width=14, command=run).pack(side="left", padx=6)
    tk.Button(row, text="Скасувати", width=14, command=root.destroy).pack(side="left", padx=6)
    refresh()
    root.mainloop()


if __name__ == "__main__":
    main()
