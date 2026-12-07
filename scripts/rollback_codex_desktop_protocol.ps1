param(
    [string]$BackupFile = ""
)
# Opt-in rollback for the single missing codex:// shell command created by
# repair_codex_desktop_protocol.ps1. NEVER runs automatically.
$ErrorActionPreference = "Stop"
$allowedDir = Join-Path ([Environment]::GetFolderPath("LocalApplicationData")) "RoAgent\backups"
if ([string]::IsNullOrWhiteSpace($BackupFile)) {
    throw "Pass the original codex-protocol-before-*.reg backup path explicitly."
}
$resolved = (Resolve-Path -LiteralPath $BackupFile -ErrorAction Stop).Path
$insideBackupDir = $resolved.StartsWith($allowedDir + "\", [StringComparison]::OrdinalIgnoreCase)
$correctBackupName = (Split-Path $resolved -Leaf) -like "codex-protocol-before-*.reg"
if (-not $insideBackupDir -or -not $correctBackupName) {
    throw "Only the protected RoAgent Codex protocol backup may be restored."
}
$commandKey = "HKCU:\Software\Classes\codex\shell\open\command"
$expected = 'explorer.exe shell:AppsFolder\OpenAI.Codex_2p2nqsd0c76g0!App "%1"'
if (-not (Test-Path $commandKey)) {
    throw "The added protocol handler is already absent."
}
$current = (Get-Item $commandKey).GetValue("")
if ($current -cne $expected) {
    throw "The handler has since changed. Refusing to replace a different registration."
}
Remove-Item -LiteralPath $commandKey -Force
& reg.exe import $resolved | Out-Null
if ($LASTEXITCODE -ne 0) {
    throw "Registry import failed. Original backup is unchanged."
}
Write-Output "CODEX_PROTOCOL_ROLLBACK_REQUESTED=true"
Write-Output "BACKUP_RESTORED=$resolved"
