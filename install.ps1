# Copies ThumbnailStudio.exe to the Desktop and adds a Start menu shortcut so Windows search finds "Thumbnail Studio".
$src = Join-Path $PSScriptRoot "dist\ThumbnailStudio.exe"
$desktop = [Environment]::GetFolderPath("Desktop")
$exe = Join-Path $desktop "ThumbnailStudio.exe"
Get-Process ThumbnailStudio -ErrorAction SilentlyContinue | Stop-Process -Force
Start-Sleep -Milliseconds 500
Copy-Item $src $exe -Force

$lnk = Join-Path ([Environment]::GetFolderPath("Programs")) "Thumbnail Studio.lnk"
$s = (New-Object -ComObject WScript.Shell).CreateShortcut($lnk)
$s.TargetPath = $exe
$s.WorkingDirectory = $desktop
$s.IconLocation = "$exe,0"
$s.Description = "Thumbnail Studio - make thumbnails that get clicked"
$s.Save()

Write-Host "Exe:      $exe  (exists: $(Test-Path $exe))"
Write-Host "Shortcut: $lnk  (exists: $(Test-Path $lnk))"
Start-Process $exe
