@echo off
REM TelegramDrive installer - Windows
REM Optional: install WinFsp (https://winfsp.dev) for a real drive letter.
echo ==^> TelegramDrive installer (Windows)
echo.
echo Optional: install WinFsp from https://winfsp.dev/releases/ for a real
echo drive letter in Explorer (e.g. T:). Mirror mode needs no driver.
echo.
py --version || python --version || (echo Python not found. Install from https://www.python.org/downloads/ & pause & exit /b 1)
python -m pip install --upgrade pip
python -m pip install -e . winfspy
echo.
echo ==^> Done. Next steps:
echo     telegramdrive init
echo     telegramdrive login
echo     telegramdrive mount --mode mirror
echo     REM with WinFsp installed:  telegramdrive mount --mode winfsp
pause
