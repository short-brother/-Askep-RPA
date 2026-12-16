@echo off
rem Збирає окремий Uninstall.exe (потрібен: pip install pyinstaller)
pyinstaller --onefile --noconsole --name Uninstall Uninstall.py
echo.
echo Готово: dist\Uninstall.exe - поклади його поруч із "Askep RPA.exe".
pause
