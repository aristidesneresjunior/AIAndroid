# Cria o atalho "Junior Chat" na área de trabalho.
param([string]$Script = "Iniciar-Chat.ps1", [string]$Nome = "Junior Chat")
$ws  = New-Object -ComObject WScript.Shell
$lnk = $ws.CreateShortcut((Join-Path ([Environment]::GetFolderPath('Desktop')) "$Nome.lnk"))
$lnk.TargetPath       = "powershell.exe"
$lnk.Arguments        = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$PSScriptRoot\$Script`""
$lnk.WorkingDirectory = $PSScriptRoot
$lnk.Save()
Write-Host "Atalho '$Nome' criado na área de trabalho." -ForegroundColor Green
