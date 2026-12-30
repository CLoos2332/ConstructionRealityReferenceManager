$ErrorActionPreference = 'Stop'
try {
    $root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
    $exe = Join-Path $root 'Construction Reality Reference Manager.exe'
    $icon = Join-Path $root 'assets\ConstructionReality.ico'
    if (!(Test-Path -LiteralPath $exe -PathType Leaf)) { throw "Application launcher not found: $exe" }
    if (!(Test-Path -LiteralPath $icon -PathType Leaf)) { throw "Desktop icon not found: $icon" }
    $desktop = [Environment]::GetFolderPath('DesktopDirectory')
    if (!(Test-Path -LiteralPath $desktop)) { throw "Windows Desktop folder is unavailable: $desktop" }
    $shortcutPath = Join-Path $desktop 'Construction Reality Reference Manager.lnk'
    $shell = New-Object -ComObject WScript.Shell
    $shortcut = $shell.CreateShortcut($shortcutPath)
    $shortcut.TargetPath = $exe
    $shortcut.WorkingDirectory = $root
    $shortcut.IconLocation = "$icon,0"
    $shortcut.Description = 'Pool Construction Simulator - standalone video research'
    $shortcut.WindowStyle = 1
    $shortcut.Save()
    Write-Host "Desktop shortcut created: $shortcutPath" -ForegroundColor Green
    Write-Host 'Open the app from your Desktop like any other program.'
    Start-Sleep -Seconds 2
} catch {
    Write-Error $_
    exit 1
}
