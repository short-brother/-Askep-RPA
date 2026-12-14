"""Спільні налаштування проєкту: шляхи, ліміти, посилання."""
import os
import sys
from pathlib import Path

APP_NAME = "Askep RPA"

if getattr(sys, "frozen", False):
    RESOURCE_DIR = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    BASE_DIR = Path(os.environ.get("LOCALAPPDATA") or
                    Path.home() / "AppData" / "Local") / APP_NAME
else:
    BASE_DIR = Path(__file__).resolve().parent.parent
    RESOURCE_DIR = BASE_DIR

ASSETS_DIR = RESOURCE_DIR / "assets"
TEMPLATES_DIR = BASE_DIR / "templates"          # тут лежать файли з шаблонами
DEFAULT_LIBRARY = TEMPLATES_DIR / "templates.json"
SETTINGS_FILE = BASE_DIR / "settings.json"      # локальні налаштування цього комп'ютера

# Посилання на сайт-довідник (кнопка «?» у налаштуваннях). Встав сюди адресу свого сайту.
HELP_URL = "https://short-brother.github.io/-Askep-RPA/"

# Клавіші керування
STOP_KEY = "f8"          # аварійна зупинка
CONTINUE_KEY = "enter"   # старт / продовження після контролю

# Виконання
MOVE_DURATION = 0.15     # секунд на рух курсору до точки
DRAG_DURATION = 0.45     # секунд на рух від точки затиснення до точки відпускання
STEP_DELAY = 0.25        # пауза між діями
SEARCH_INTERVAL = 0.5    # як часто шукати зображення на екрані (щоб не навантажувати систему)
PASTE_DELAY = 0.15       # пауза між кліком і вставленням (поле має отримати фокус)
AFTER_PASTE_DELAY = 0.10 # пауза після Ctrl + V
CLIPBOARD_RETRIES = 4    # скільки разів пробуємо покласти текст у буфер обміну
MAX_ACTION_NAME = 40
MAX_TEMPLATE_NAME = 120

# Режими контролю
MODE_EMERGENCY = "emergency"
MODE_MANUAL = "manual"

