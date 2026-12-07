param([switch]$Apply)

# Graceful owner-only RoAgent Desktop restart after Work repairs.
# Never terminate unrelated Electron/Codex/Orca processes or change Git state.
$ErrorActionPreference = "Stop"
$repo = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$entry = Join-Path $repo "frontend\desktop\main.cjs"
$electron = Join-Path $repo "frontend\node_modules\electron\dist\electron.exe"
if (-not (Test-Path $entry -PathType Leaf) -or
    -not (Test-Path $electron -PathType Leaf)) {
    throw "RoAgent Electron files were not found."
}
$processes = @(Get-CimInstance Win32_Process)
$mainMatches = @($processes | Where-Object {
    $_.Name -eq "electron.exe" -and
    $_.ExecutablePath -ieq $electron -and
    $_.CommandLine -and $_.CommandLine.Replace('/', '\').Contains($entry)
})
if ($mainMatches.Count -ne 1) { throw "Expected exactly one RoAgent Electron owner." }
$owner = $mainMatches[0]
$backendMatches = @($processes | Where-Object {
    $_.ParentProcessId -eq $owner.ProcessId -and
    $_.Name -in @("python.exe","pythonw.exe") -and
    $_.CommandLine -match 'frontend[\\/]desktop[\\/]backend_host\.py'
})
if ($backendMatches.Count -ne 1 -or
    $backendMatches[0].CommandLine -notmatch '--port\s+(\d+)') {
    throw "Unable to identify RoAgent's exact backend process."
}
$port = [int]$Matches[1]
if ($port -lt 1024 -or $port -gt 65535) { throw "Invalid backend port." }
$origin = "http://127.0.0.1:$port"
$ticket = Invoke-RestMethod -Uri "$origin/studio/terminal-access" -TimeoutSec 6
$token = $ticket.token
if (-not $token) { throw "Owner API authorization failed." }
$header = @{"X-RoAgent-Terminal-Key" = $token}
# In Windows PowerShell 5, Invoke-RestMethod returns a JSON array as a
# single Object[] pipeline value. Wrapping that pipeline in @() creates one
# nested element even for []. Check the actual array length instead.
function RowCount($result) {
    if ($null -eq $result) { return 0 }
    if ($result -is [array]) { return $result.Length }
    return 1
}
$sessions = Invoke-RestMethod -Uri "$origin/studio/terminals" -Headers $header -TimeoutSec 7
$conversations = Invoke-RestMethod -Uri "$origin/studio/chat/conversations" -Headers $header -TimeoutSec 7
$tasks = Invoke-RestMethod -Uri "$origin/tasks" -TimeoutSec 7
$terminalCount = RowCount $sessions
$conversationCount = RowCount $conversations
$active = @($tasks | Where-Object { $_.state -in @("running","queued","cancelling") })
if ($terminalCount -gt 0 -or $conversationCount -gt 0 -or $active.Count -gt 0) {
    throw "Existing Work/Chat/Task sessions are present; refusing restart."
}
Write-Output "VERIFIED_OWNER_AND_ZERO_ACTIVE_SESSIONS=true"
Write-Output "RESTART_MODE=$(if($Apply){'apply'}else{'dry-run'})"
if (-not $Apply) { exit 0 }

$running = Get-Process -Id $owner.ProcessId -ErrorAction Stop
if (-not $running.MainWindowHandle -or -not $running.CloseMainWindow()) {
    throw "Could not request a graceful RoAgent window close; no process forced."
}
$limit = (Get-Date).AddSeconds(20)
while ((Get-Date) -lt $limit) {
    if (-not (Get-Process -Id $owner.ProcessId -ErrorAction SilentlyContinue)) { break }
    Start-Sleep -Milliseconds 300
}
if (Get-Process -Id $owner.ProcessId -ErrorAction SilentlyContinue) {
    throw "Old RoAgent instance did not exit; refusing forced termination."
}
Write-Output "OLD_OWNER_GRACEFUL_EXIT_CONFIRMED=true"
$spawnArgs = @{
    FilePath = $electron
    ArgumentList = ('"' + $entry + '"')
    WorkingDirectory = $repo
    PassThru = $true
}
$newProcess = Start-Process @spawnArgs
if (-not $newProcess) { throw "New Electron process was not started." }

$limit = (Get-Date).AddSeconds(28)
$newBackend = $null
while ((Get-Date) -lt $limit) {
    Start-Sleep -Milliseconds 450
    $all = @(Get-CimInstance Win32_Process)
    $owners = @($all | Where-Object {
        $_.Name -eq "electron.exe" -and
        $_.ExecutablePath -ieq $electron -and
        $_.CommandLine -and $_.CommandLine.Replace('/', '\').Contains($entry) -and
        $_.ProcessId -ne $owner.ProcessId
    })
    if ($owners.Count -ne 1) { continue }
    $children = @($all | Where-Object {
        $_.ParentProcessId -eq $owners[0].ProcessId -and
        $_.CommandLine -match 'frontend[\\/]desktop[\\/]backend_host\.py'
    })
    if ($children.Count -ne 1 -or
        $children[0].CommandLine -notmatch '--port\s+(\d+)') { continue }
    $candidatePort = [int]$Matches[1]
    try {
        $git = Invoke-RestMethod -Uri (
            "http://127.0.0.1:$candidatePort/integrations/local-git"
        ) -TimeoutSec 4
        if ($git.available -and
            $git.reason -eq "source_root_verified_without_git_cli") {
            $newBackend = $candidatePort
            break
        }
    }
    catch { }
}
if (-not $newBackend) {
    throw "New RoAgent UI launched but repaired backend could not be verified."
}
Write-Output "REPAIRED_BACKEND_VERIFIED=true"
Write-Output "NEW_BACKEND_PORT=$newBackend"
Write-Output "GIT_SOURCE_ROOT_NOW_NONBLOCKING=true"
Write-Output "NO_UNRELATED_PROCESSES_TERMINATED=true"
