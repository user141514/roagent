param(
    [string]$RepoRoot = "",
    [switch]$DryRun,
    [switch]$StartNow
)

# Single-instance Orca worker cleanup after Windows sign-in.
# Never kills processes by name and never changes Codex credentials or PATH.
$ErrorActionPreference = "Stop"
$taskName = "RoAgentOrcaWorkerReaper"
if ([string]::IsNullOrWhiteSpace($RepoRoot)) {
    $RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
} else {
    $RepoRoot = (Resolve-Path -LiteralPath $RepoRoot).Path
}
$python = Join-Path $RepoRoot ".venv\Scripts\pythonw.exe"
$stateDir = Join-Path $RepoRoot ".roagent"
$program = Join-Path $RepoRoot "src\roagent\orca_reaper_service.py"
if (-not (Test-Path -LiteralPath $python -PathType Leaf) -or
    -not (Test-Path -LiteralPath $program -PathType Leaf)) {
    throw "RoAgent's Python runtime and cleanup service must exist."
}
$journal = Join-Path $stateDir "runtime-orca-reaper.sqlite3"
$lock = Join-Path $stateDir "runtime-orca-reaper.lock"
$heartbeat = Join-Path $stateDir "runtime-orca-reaper-heartbeat.json"
$arguments = '-m roagent.orca_reaper_service --journal "' + $journal +
    '" --lock "' + $lock + '" --heartbeat "' + $heartbeat + '"'
$currentUser = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$settingsArgs = @{
    MultipleInstances = "IgnoreNew"
    ExecutionTimeLimit = [TimeSpan]::Zero
    StartWhenAvailable = $true
    AllowStartIfOnBatteries = $true
    DontStopIfGoingOnBatteries = $true
    Priority = 7
    RestartCount = 3
    RestartInterval = [TimeSpan]::FromMinutes(5)
}
$settings = New-ScheduledTaskSettingsSet @settingsArgs
$existing = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
if ($existing) {
    $actions = @($existing.Actions)
    if ($actions.Count -ne 1 -or
        $actions[0].Execute -ine $python -or
        $actions[0].Arguments -cne $arguments -or
        $actions[0].WorkingDirectory -ine $RepoRoot) {
        throw "A different scheduled task owns this name; refusing overwrite."
    }
    Write-Output "ORCA_REAPER_SCHEDULE_ALREADY_INSTALLED=true"
    if (-not $DryRun -and (
        $existing.Settings.RestartCount -ne 3 -or
        $existing.Settings.MultipleInstances -ne "IgnoreNew"
    )) {
        Set-ScheduledTask -TaskName $taskName -Settings $settings -ErrorAction Stop |
            Out-Null
    }
} elseif (-not $DryRun) {
    if (-not (Test-Path -LiteralPath $stateDir)) {
        New-Item -ItemType Directory -Path $stateDir -Force | Out-Null
    }
    $actionArgs = @{
        Execute = $python
        Argument = $arguments
        WorkingDirectory = $RepoRoot
    }
    $action = New-ScheduledTaskAction @actionArgs
    $trigger = New-ScheduledTaskTrigger -AtLogOn -User $currentUser
    $principalArgs = @{
        UserId = $currentUser
        LogonType = "Interactive"
        RunLevel = "Limited"
    }
    $principal = New-ScheduledTaskPrincipal @principalArgs
    $taskArgs = @{
        TaskName = $taskName
        Action = $action
        Trigger = $trigger
        Principal = $principal
        Settings = $settings
        Description = "RoAgent-owned Orca worker release: 5-min settled-resource proof, crash-safe journal."
    }
    Register-ScheduledTask @taskArgs | Out-Null
}
if ($DryRun) {
    Write-Output "ORCA_REAPER_DRY_RUN=true"
    Write-Output "TASK_NAME=$taskName"
    Write-Output "PYTHON_RUNTIME_EXISTS=true"
    Write-Output "LOGON_USER=$currentUser"
    Write-Output "JOURNAL=$journal"
    Write-Output "EXISTING_TASK_WILL_NOT_BE_OVERWRITTEN=true"
    exit 0
}
$installed = Get-ScheduledTask -TaskName $taskName -ErrorAction Stop
$act = @($installed.Actions)[0]
if ($act.Execute -ine $python -or $act.Arguments -cne $arguments) {
    throw "Scheduled task verification failed."
}
if ($StartNow) {
    Start-ScheduledTask -TaskName $taskName -ErrorAction Stop
}
Write-Output "ORCA_REAPER_LOGON_SCHEDULE_INSTALLED=true"
Write-Output "TASK_NAME=$taskName"
Write-Output "AT_MOST_ONE_TASK_INSTANCE_CONFIGURED=true"
Write-Output "MAX_RESTART_ATTEMPTS=3"
Write-Output "STARTED_NOW=$([bool]$StartNow)"
Write-Output "STATUS_FILE=$heartbeat"
Write-Output "EXISTING_WINDOWS_TASKS_UNCHANGED=true"
