@echo off
REM TelegramDrive installer - Windows
REM Optional: install WinFsp (https://winfsp.dev) for a real drive letter.
setlocal
echo ==^> TelegramDrive installer (Windows)
echo.
echo Optional: install WinFsp from https://winfsp.dev/releases/ for a real
echo drive letter in Explorer (e.g. T:). Mirror mode needs no driver.
echo.
py --version >nul 2>&1 || python --version >nul 2>&1 || (echo Python not found. Install from https://www.python.org/downloads/ & pause & exit /b 1)
python -m pip install --upgrade pip
python -m pip install -e . winfspy
if errorlevel 1 (
  echo.
  echo Install failed - see the message above.
  pause
  exit /b 1
)

REM Start-menu shortcut so the panel opens without a terminal.
for /f "delims=" %%i in ('python -c "import os,sysconfig;print(os.path.join(sysconfig.get_path('scripts'),'telegramdrive.exe'))"') do set "TDEXE=%%i"
if exist "%TDEXE%" (
  powershell -NoProfile -Command "$ws = New-Object -ComObject WScript.Shell; $dir = [Environment]::GetFolderPath('Programs'); $lnk = $ws.CreateShortcut((Join-Path $dir 'TelegramDrive.lnk')); $lnk.TargetPath = $env:TDEXE; $lnk.Arguments = 'gui'; $lnk.IconLocation = $env:TDEXE; $lnk.Description = 'TelegramDrive control panel'; $lnk.Save()" >nul 2>&1
  if not errorlevel 1 echo     Added TelegramDrive to the Start menu.
)

echo.
echo ==^> Done.
echo.
echo Next steps - easiest:
echo     Open "TelegramDrive" from the Start menu.
echo     Click Settings, paste api_id/api_hash/phone, Sign in, then Mount drive.
echo.
echo From a terminal:
echo     telegramdrive init
echo     telegramdrive login --qr
echo     telegramdrive mount --mode mirror
echo     telegramdrive autostart on
pause
