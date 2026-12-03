# Stop only the process whose PID was recorded by this project.
$ragRoot = Split-Path -Parent $PSScriptRoot
$ragPidFile = Join-Path $ragRoot 'artifacts\server.pid'
if (-not (Test-Path -LiteralPath $ragPidFile)) {
    Write-Host 'No recorded service. Use Ctrl+C in the startup window.'
    exit
}
$ragPidValue = [int](Get-Content -LiteralPath $ragPidFile)
$ragProcess = Get-CimInstance Win32_Process -Filter "ProcessId = $ragPidValue"
if ($ragProcess -and $ragProcess.CommandLine -match '(app\.py|scripts[\\/]run\.py)') {
    Stop-Process -Id $ragPidValue
    Write-Host 'Medical RAG service stopped.'
} else {
    Write-Host 'The recorded PID no longer belongs to the demo; nothing was stopped.'
}
