param()

# Repair ONLY a missing per-user codex:// shell handler. This is not OAuth,
# token editing, application reset, or a global proxy change.
$ErrorActionPreference = "Stop"
$package = Get-AppxPackage -Name "OpenAI.Codex" |
    Where-Object { $_.PackageFamilyName -eq "OpenAI.Codex_2p2nqsd0c76g0" } |
    Select-Object -First 1
if (-not $package) { throw "Installed Microsoft Store Codex application was not found." }
$manifest = Get-AppxPackageManifest -Package $package.PackageFullName
$app = @($manifest.Package.Applications.Application) |
    Where-Object { $_.Id -eq "App" } | Select-Object -First 1
if (-not $app -or $app.Executable -notmatch "ChatGPT\.exe$") {
    throw "Codex AppX identity changed; refusing to guess an app launch target."
}
$protocol = @($app.Extensions.Extension) | Where-Object {
    $_.Category -eq "windows.protocol" -and $_.Protocol.Name -eq "codex"
}
if (-not $protocol) {
    throw "Codex package does not declare a codex:// protocol."
}
$parent = "HKCU:\Software\Classes\codex"
$commandKey = Join-Path $parent "shell\open\command"
if (-not (Test-Path $parent)) {
    throw "The codex:// registration parent is missing; require a different repair."
}
if (Test-Path $commandKey) {
    $existing = (Get-Item $commandKey).GetValue("")
    if (-not [string]::IsNullOrWhiteSpace($existing)) {
        Write-Output "CODEX_HANDLER_ALREADY_PRESENT=true"
        Write-Output "NO_REGISTRY_CHANGE=true"
        exit 0
    }
}

# Back up the exact existing per-user registration before adding the missing
# subkey. This backup is outside RoAgent's Git worktree.
$backupDir = Join-Path ([Environment]::GetFolderPath("LocalApplicationData")) "RoAgent\backups"
New-Item -Path $backupDir -ItemType Directory -Force | Out-Null
$stamp = Get-Date -Format "yyyyMMdd_HHmmss"
$backup = Join-Path $backupDir "codex-protocol-before-$stamp.reg"
& reg.exe export "HKCU\Software\Classes\codex" $backup /y | Out-Null
if ($LASTEXITCODE -ne 0 -or -not (Test-Path $backup -PathType Leaf)) {
    throw "Could not back up the existing codex:// registry key; no handler was changed."
}
$expected = 'explorer.exe shell:AppsFolder\' + $package.PackageFamilyName + '!' + $app.Id + ' "%1"'
New-Item -Path $commandKey -Force | Out-Null
# Get-Item returns a read-only RegistryKey handle in Windows PowerShell.
# Open a dedicated writable handle so this does not fail with
# UnauthorizedAccessException when the ACL itself permits writes.
$registryRelative = "Software\Classes\codex\shell\open\command"
$writable = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey($registryRelative, $true)
if ($null -eq $writable) {
    throw "Codex protocol handler is not writable; do not attempt elevated changes."
}
try {
    $writable.SetValue("", $expected, [Microsoft.Win32.RegistryValueKind]::String)
}
finally {
    $writable.Close()
}
$actual = (Get-Item $commandKey).GetValue("")
if ($actual -cne $expected) { throw "Handler verification failed; check the registry backup." }
# Let Windows update its association cache without restarting Explorer or
# closing a currently open Codex session.
Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class RoAgentProtocolAssocChange {
  [DllImport("shell32.dll")]
  public static extern void SHChangeNotify(uint eventId, uint flags, IntPtr item1, IntPtr item2);
}
'@ -ErrorAction Stop
[RoAgentProtocolAssocChange]::SHChangeNotify(
    [uint32]0x08000000, [uint32]0,
    [IntPtr]::Zero, [IntPtr]::Zero
)

Write-Output "CODEX_PROTOCOL_REPAIR_APPLIED=true"
Write-Output "PACKAGE_FAMILY_VERIFIED=$($package.PackageFamilyName)"
Write-Output "APP_ID_VERIFIED=$($app.Id)"
Write-Output "HANDLER_VALUE_VERIFIED=true"
Write-Output "REGISTRY_BACKUP=$backup"
Write-Output "OAUTH_CALLBACK_TESTED=false"
