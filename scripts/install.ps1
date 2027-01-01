# TelegramDrive installer — Windows (PowerShell)
# Run:  powershell -ExecutionPolicy Bypass -File scripts\install.ps1
Write-Host "==> TelegramDrive installer (Windows)" -ForegroundColor Cyan
Write-Host "Optional: install WinFsp from https://winfsp.dev/releases/ for a real drive letter."
Write-Host "Mirror mode works without any driver."
Write-Host ""

$py = Get-Command py -ErrorAction SilentlyContinue
if (-not $py) { $py = Get-Command python -ErrorAction SilentlyContinue }
if (-not $py) {
    Write-Host "Python not found. Install from https://www.python.org/downloads/ (tick 'Add python.exe to PATH')" -ForegroundColor Red
    exit 1
}

& $py.Source -m pip install --upgrade pip
& $py.Source -m pip install -e . winfspy

# Start-menu shortcut so the control panel opens without a terminal.
try {
    $scriptsDir = & $py.Source -c "import os,sysconfig;print(os.path.join(sysconfig.get_path('scripts'),'telegramdrive.exe'))"
    if (Test-Path $scriptsDir) {
        $programs = [Environment]::GetFolderPath('Programs')
        $lnk = Join-Path $programs 'TelegramDrive.lnk'
        $shell = New-Object -ComObject WScript.Shell
        $shortcut = $shell.CreateShortcut($lnk)
        $shortcut.TargetPath = $scriptsDir
        $shortcut.Arguments = 'gui'
        $shortcut.IconLocation = $scriptsDir
        $shortcut.Description = 'TelegramDrive control panel'
        $shortcut.Save()
        Write-Host "    Added TelegramDrive to the Start menu." -ForegroundColor Green
    }
} catch {
    Write-Host "    (could not create the Start-menu shortcut: $_)"
}

Write-Host ""
Write-Host "==> Done. Easiest: open 'TelegramDrive' from the Start menu," -ForegroundColor Green
Write-Host "    then Settings -> paste api_id/api_hash -> Sign in -> Mount drive."
Write-Host ""
Write-Host "From a terminal:"
Write-Host "    telegramdrive init"
Write-Host "    telegramdrive login --qr"
Write-Host "    telegramdrive mount --mode mirror"
Write-Host "    telegramdrive autostart on"
