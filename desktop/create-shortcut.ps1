$ErrorActionPreference = "Stop"

$appUrl = "https://savings-goal-calculator-mu.vercel.app/login"
$edgeCandidates = @(
    (Join-Path $env:ProgramW6432 "Microsoft\Edge\Application\msedge.exe"),
    (Join-Path ${env:ProgramFiles(x86)} "Microsoft\Edge\Application\msedge.exe"),
    (Join-Path $env:LOCALAPPDATA "Microsoft\Edge\Application\msedge.exe")
)

$edgePath = $edgeCandidates | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
if (-not $edgePath) {
    throw "Microsoft Edge was not found. Install or repair Edge, then try again."
}

$outputDirectory = Join-Path $PSScriptRoot "dist"
New-Item -ItemType Directory -Force -Path $outputDirectory | Out-Null
$profileDirectory = Join-Path $env:LOCALAPPDATA "SavingsGoalPlanner\EdgeProfile"
New-Item -ItemType Directory -Force -Path $profileDirectory | Out-Null

$shortcutPath = Join-Path $outputDirectory "Savings Goal Planner.lnk"
$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($shortcutPath)
$shortcut.TargetPath = $edgePath
$shortcut.Arguments = "--no-first-run --user-data-dir=`"$profileDirectory`" --app=$appUrl"
$shortcut.WorkingDirectory = Split-Path -Parent $edgePath
$shortcut.IconLocation = "$edgePath,0"
$shortcut.Description = "Open Savings Goal Planner"
$shortcut.Save()

Write-Output "Desktop app shortcut created: $shortcutPath"
