param([string]$RepoRoot = "", [switch]$DryRun)

# Remove only the exact RoAgent-owned scheduled task. Preserves SQLite audit.
$ErrorActionPreference = "Stop"
if ([string]::IsNullOrWhiteSpace($RepoRoot)) {
    $RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
} else {
    $RepoRoot = (Resolve-Path -LiteralPath $RepoRoot).Path
}
$taskName = "RoAgentOrcaWorkerReaper"
$task = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
if (-not $task) {
    Write-Output "ORCA_REAPER_SCHEDULE_NOT_PRESENT=true"
    exit 0
}
$python = Join-Path $RepoRoot ".venv\Scripts\pythonw.exe"
$act = @($task.Actions)
if ($act.Count -ne 1 -or
    $act[0].Execute -ine $python -or
    $act[0].Arguments -notlike '*-m roagent.orca_reaper_service*' -or
    $act[0].WorkingDirectory -ine $RepoRoot) {
    throw "Existing task identity cannot be proven to belong to this RoAgent checkout."
}
if ($DryRun) {
    Write-Output "ORCA_REAPER_REMOVE_DRY_RUN=true"
    Write-Output "OWNER_VERIFIED=true"
    exit 0
}
Stop-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
Unregister-ScheduledTask -TaskName $taskName -Confirm:$false -ErrorAction Stop
if (Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue) {
    throw "Orca reaper scheduled task remains registered after removal."
}
Write-Output "ORCA_REAPER_SCHEDULE_UNREGISTERED=true"
Write-Output "JOURNAL_AND_AUDIT_PRESERVED=true"
