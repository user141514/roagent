param(
    [string]$RepoRoot = ""
)

$ErrorActionPreference = "Stop"

if ([string]::IsNullOrWhiteSpace($RepoRoot)) {
    $RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
}
else {
    $RepoRoot = (Resolve-Path $RepoRoot).Path
}

$frontendDir = Join-Path $RepoRoot "frontend"
$pythonw = Join-Path $RepoRoot ".venv\Scripts\pythonw.exe"
$dbPath = Join-Path $RepoRoot ".roagent\runtime.sqlite3"

if (-not (Test-Path -LiteralPath $frontendDir -PathType Container)) {
    throw "Frontend directory not found: $frontendDir"
}
if (-not (Test-Path -LiteralPath $pythonw -PathType Leaf)) {
    throw "Windowless Python executable not found: $pythonw"
}
if (-not (Get-Command npm -ErrorAction SilentlyContinue)) {
    throw "npm is required to build Mission Control before installing the shortcut."
}

& npm --prefix $frontendDir run build
if ($LASTEXITCODE -ne 0) {
    throw "Mission Control production build failed with exit code $LASTEXITCODE."
}

$indexPath = Join-Path $frontendDir "dist\index.html"
if (-not (Test-Path -LiteralPath $indexPath -PathType Leaf)) {
    throw "Mission Control build did not produce: $indexPath"
}

$desktop = [Environment]::GetFolderPath("Desktop")
if ([string]::IsNullOrWhiteSpace($desktop)) {
    throw "Windows Desktop folder could not be resolved."
}

$shortcutPath = Join-Path $desktop "RoAgent.lnk"
$arguments = "-m roagent.cli --db `"$dbPath`" launch --repo-root `"$RepoRoot`""

$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($shortcutPath)
$shortcut.TargetPath = $pythonw
$shortcut.Arguments = $arguments
$shortcut.WorkingDirectory = $RepoRoot
$shortcut.Description = "RoAgent Mission Control"
$shortcut.WindowStyle = 7
$shortcut.Save()

$installed = $shell.CreateShortcut($shortcutPath)
if ($installed.TargetPath -ne $pythonw) {
    throw "Shortcut target verification failed: $($installed.TargetPath)"
}
if ($installed.Arguments -ne $arguments) {
    throw "Shortcut arguments verification failed."
}
if ($installed.WorkingDirectory -ne $RepoRoot) {
    throw "Shortcut working-directory verification failed: $($installed.WorkingDirectory)"
}

Write-Output "RoAgent shortcut installed: $shortcutPath"
Write-Output "Target: $($installed.TargetPath)"
Write-Output "Arguments: $($installed.Arguments)"
