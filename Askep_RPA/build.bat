@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Не знайдено .venv. Спочатку створіть середовище Python та встановіть requirements-build.txt.
    pause
    exit /b 1
)

".venv\Scripts\python.exe" -c "import PyInstaller, flet" >nul 2>nul
if errorlevel 1 (
    echo Не встановлені залежності для збірки.
    echo Виконайте: .venv\Scripts\python.exe -m pip install -r requirements-build.txt
    pause
    exit /b 1
)

".venv\Scripts\flet.exe" pack main.py --name "Askep RPA" --product-name "Askep RPA" --file-description "Askep RPA desktop app" --add-data "assets:assets" --yes
if errorlevel 1 (
    echo Збірка завершилася з помилкою.
    pause
    exit /b 1
)

echo.
echo Готово: dist\Askep RPA.exe
pause
