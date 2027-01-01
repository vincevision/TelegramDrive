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

Write-Host ""
Write-Host "==> Done. Next steps:" -ForegroundColor Green
Write-Host "    telegramdrive init"
Write-Host "    telegramdrive login"
Write-Host "    telegramdrive mount --mode mirror"
Write-Host "    # with WinFsp installed:  telegramdrive mount --mode winfsp"
