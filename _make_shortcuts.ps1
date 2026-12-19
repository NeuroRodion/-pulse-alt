$appDir = "$env:LOCALAPPDATA\PulseAlt"
$target = "$appDir\app_icon_v2.ico"
$exe = "$appDir\PulseAlt.exe"
$ws = New-Object -ComObject WScript.Shell

function Make-Link($lnkPath){
  $sc = $ws.CreateShortcut($lnkPath)
  $sc.TargetPath = $exe
  $sc.WorkingDirectory = [System.IO.Path]::GetDirectoryName($exe)
  $sc.Description = "Пульс Альт - ИИ ассистент"
  $sc.IconLocation = "$target,0"
  $sc.Save()
  Write-Output "Shortcut updated: $lnkPath  -> IconLoc: $target,0"
}

$desktop = [Environment]::GetFolderPath('Desktop')
Make-Link (Join-Path $desktop "Пульс Альт.lnk")

$startProgs = (Get-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders').'Programs'
if(-not $startProgs){ $startProgs = "$env:APPDATA\Microsoft\Windows\Start Menu\Programs" }
Make-Link (Join-Path $startProgs "Пульс Альт.lnk")

Write-Output "done"