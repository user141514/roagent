param(
    [string]$RepoRoot = "",
    [switch]$SkipBuild
)

# Installs the source-checkout Electron desktop entry.
# It will not overwrite a shortcut unrelated to this RoAgent checkout.
$ErrorActionPreference = "Stop"
if ([string]::IsNullOrWhiteSpace($RepoRoot)) {
    $RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
}
else {
    $RepoRoot = (Resolve-Path -LiteralPath $RepoRoot).Path
}

$frontend = Join-Path $RepoRoot "frontend"
$entry = Join-Path $frontend "desktop\main.cjs"
$electron = Join-Path $frontend "node_modules\electron\dist\electron.exe"
$legacy = Join-Path $RepoRoot ".venv\Scripts\pythonw.exe"
$index = Join-Path $frontend "dist\index.html"
if (-not (Test-Path -LiteralPath $entry -PathType Leaf)) {
    throw "RoAgent Electron entry point is missing."
}
if (-not (Test-Path -LiteralPath $electron -PathType Leaf)) {
    throw "Electron executable is missing; install frontend dependencies first."
}
if (-not $SkipBuild) {
    & npm --prefix $frontend run build
    if ($LASTEXITCODE -ne 0) {
        throw "RoAgent Electron production frontend failed to build."
    }
}
if (-not (Test-Path -LiteralPath $index -PathType Leaf)) {
    throw "Desktop frontend build is missing."
}

$desktop = [Environment]::GetFolderPath("Desktop")
if ([string]::IsNullOrWhiteSpace($desktop)) {
    throw "Windows Desktop directory is unavailable."
}
$shortcutPath = Join-Path $desktop "RoAgent.lnk"
$backupPath = Join-Path $desktop "RoAgent.previous-browser.lnk"
$shell = New-Object -ComObject WScript.Shell
$expectedArgument = '"' + $entry + '"'

if (Test-Path -LiteralPath $shortcutPath -PathType Leaf) {
    $old = $shell.CreateShortcut($shortcutPath)
    $allowed = @($legacy, $electron) |
        Where-Object { -not [string]::IsNullOrWhiteSpace($_) } |
        ForEach-Object { [System.IO.Path]::GetFullPath($_).ToLowerInvariant() }
    $observed = [System.IO.Path]::GetFullPath($old.TargetPath).ToLowerInvariant()
    if ($observed -notin $allowed) {
        throw "Existing RoAgent shortcut belongs to a different executable; refusing overwrite."
    }
    if ($observed -eq [System.IO.Path]::GetFullPath($legacy).ToLowerInvariant() -and
        -not (Test-Path -LiteralPath $backupPath)) {
        Copy-Item -LiteralPath $shortcutPath -Destination $backupPath
    }
}

$shortcut = $shell.CreateShortcut($shortcutPath)
$shortcut.TargetPath = $electron
$shortcut.Arguments = $expectedArgument
$shortcut.WorkingDirectory = $RepoRoot
$shortcut.Description = "RoAgent Electron Desktop"
$shortcut.IconLocation = "$electron,0"
$shortcut.WindowStyle = 1
$shortcut.Save()

$actual = $shell.CreateShortcut($shortcutPath)
if ($actual.TargetPath -ne $electron -or
    $actual.Arguments -ne $expectedArgument -or
    $actual.WorkingDirectory -ne $RepoRoot) {
    throw "RoAgent desktop shortcut verification failed."
}

Write-Output "ROAGENT_ELECTRON_SHORTCUT_VERIFIED=true"
Write-Output "Shortcut: $shortcutPath"
Write-Output "Executable: $($actual.TargetPath)"
Write-Output "Arguments: $($actual.Arguments)"
Write-Output "Previous browser shortcut preserved: $(Test-Path -LiteralPath $backupPath)"
