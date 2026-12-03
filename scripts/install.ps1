param([switch]$SkipModel, [switch]$CheckOnly, [switch]$WithLibrary, [string]$PythonPath = '')
$ErrorActionPreference = 'Stop'
$env:PYTHONUTF8 = '1'
$env:PYTHONIOENCODING = 'utf-8'
$ragRoot = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $ragRoot

function Find-CompatiblePython {
    $ragCandidates = @()
    if ($PythonPath) { $ragCandidates += $PythonPath }
    foreach ($ragVersion in @('3.12', '3.11', '3.10')) {
        try {
            $ragDetected = & py "-$ragVersion" -c 'import sys; print(sys.executable)' 2>$null
            if ($LASTEXITCODE -eq 0) { $ragCandidates += $ragDetected }
        } catch {}
    }
    $ragCommand = Get-Command python.exe -ErrorAction SilentlyContinue
    if ($ragCommand) { $ragCandidates += $ragCommand.Source }
    foreach ($ragVersion in @('312', '311', '310')) {
        $ragCandidates += Join-Path $env:LOCALAPPDATA "Programs\Python\Python$ragVersion\python.exe"
    }
    foreach ($ragCandidate in $ragCandidates) {
        if (-not (Test-Path -LiteralPath $ragCandidate)) { continue }
        try {
            $ragValid = & $ragCandidate -c "import sys,struct; print(int((3,10)<=sys.version_info[:2]<(3,13) and struct.calcsize('P')==8))" 2>$null
            if ($LASTEXITCODE -eq 0 -and $ragValid -eq '1') { return $ragCandidate }
        } catch {}
    }
    return $null
}

function Find-Ollama {
    $ragCommand = Get-Command ollama.exe -ErrorAction SilentlyContinue
    if ($ragCommand) { return $ragCommand.Source }
    $ragCandidate = Join-Path $env:LOCALAPPDATA 'Programs\Ollama\ollama.exe'
    if (Test-Path -LiteralPath $ragCandidate) { return $ragCandidate }
    return $null
}

function Install-WingetPackage([string]$PackageId, [string]$ManualUrl) {
    if (-not (Get-Command winget.exe -ErrorAction SilentlyContinue)) {
        throw "Install $PackageId from $ManualUrl, then run setup.bat again."
    }
    Write-Host "Installing $PackageId using Windows Package Manager..."
    & winget.exe install --id $PackageId --exact --source winget --accept-package-agreements --accept-source-agreements --disable-interactivity
    if ($LASTEXITCODE -ne 0) { throw "Install failed. Use $ManualUrl, then run setup.bat again." }
}

try {
    $ragPython = Find-CompatiblePython
    if ($CheckOnly) {
        Write-Output "Python 3.10-3.12 x64: $ragPython"
        Write-Output "Ollama: $(Find-Ollama)"
        Write-Output "Project: $ragRoot"
        exit 0
    }
    Write-Host 'Zhiyi Tavily setup: Python environment, Tavily search, Ollama model.'
    Write-Host 'First setup needs Internet and several GB of disk space. Existing chats are retained.'
    if (-not $ragPython) {
        Install-WingetPackage 'Python.Python.3.11' 'https://www.python.org/downloads/windows/'
        $ragPython = Find-CompatiblePython
        if (-not $ragPython) { throw 'Restart this window after installing 64-bit Python 3.10-3.12, then retry.' }
    }
    $ragVenvPython = Join-Path $ragRoot '.venv\Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $ragVenvPython)) {
        & $ragPython -m venv (Join-Path $ragRoot '.venv')
        if ($LASTEXITCODE -ne 0) { throw 'Could not create the project Python environment.' }
    }
    & $ragVenvPython -m pip install --upgrade pip
    if ($LASTEXITCODE -ne 0) { throw 'pip update failed. Check Internet access and retry.' }
    & $ragVenvPython -m pip install -r requirements-chat.txt
    if ($LASTEXITCODE -ne 0) { throw 'Chat dependencies could not be installed.' }
    if ($WithLibrary) {
        & $ragVenvPython -m pip install 'torch==2.6.0' --index-url https://download.pytorch.org/whl/cpu
        if ($LASTEXITCODE -ne 0) { throw 'CPU Torch download failed. Check Internet access and retry.' }
        & $ragVenvPython -m pip install -r requirements-lock.txt
        if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed. Check the error above and retry.' }
        $ragWeights = Join-Path $ragRoot 'models\bge-small-zh-v1.5\model.safetensors'
        if (-not (Test-Path -LiteralPath $ragWeights)) {
            & $ragVenvPython scripts\download_embedding.py
            if ($LASTEXITCODE -ne 0) { throw 'Embedding download failed. Use the Windows user package which includes the embedding model.' }
        }
        & $ragVenvPython scripts\prepare.py
        if ($LASTEXITCODE -ne 0) { throw 'Knowledge index could not be prepared. Run diagnose.bat for details.' }
    }
    if (-not $SkipModel) {
        $ragOllama = Find-Ollama
        if (-not $ragOllama) {
            Install-WingetPackage 'Ollama.Ollama' 'https://ollama.com/download/windows'
            $ragOllama = Find-Ollama
            if (-not $ragOllama) { throw 'Restart this window after installing Ollama, then retry.' }
        }
        $ragLlmUrl = if ($env:MEDRAG_LLM_URL) { $env:MEDRAG_LLM_URL.TrimEnd('/') } else { 'http://127.0.0.1:11434' }
        $ragReady = $false
        try { $null = Invoke-RestMethod "$ragLlmUrl/api/tags" -TimeoutSec 3; $ragReady = $true } catch {}
        if (-not $ragReady) {
            if ($ragLlmUrl -ne 'http://127.0.0.1:11434') { throw 'The configured model service is unavailable. Start it, then retry.' }
            $env:OLLAMA_HOST = '127.0.0.1:11434'
            $null = New-Item -ItemType Directory -Path (Join-Path $ragRoot 'artifacts') -Force
            Start-Process -FilePath $ragOllama -ArgumentList 'serve' -WindowStyle Hidden -RedirectStandardOutput (Join-Path $ragRoot 'artifacts\ollama.stdout.log') -RedirectStandardError (Join-Path $ragRoot 'artifacts\ollama.stderr.log')
            for ($ragAttempt = 0; $ragAttempt -lt 30; $ragAttempt++) {
                try { $null = Invoke-RestMethod "$ragLlmUrl/api/tags" -TimeoutSec 2; $ragReady = $true; break } catch { Start-Sleep -Seconds 1 }
            }
            if (-not $ragReady) { throw 'Ollama did not start. Open the Ollama application and retry.' }
        }
        $ragModel = if ($env:MEDRAG_LLM_MODEL) { $env:MEDRAG_LLM_MODEL } else { 'qwen3.5:4b' }
        $env:OLLAMA_HOST = $ragLlmUrl
        & $ragOllama pull $ragModel
        if ($LASTEXITCODE -ne 0) { throw 'Model download failed. Retry setup, or use setup.bat -SkipModel to install dependencies only.' }
    }
    if ($SkipModel) { & $ragVenvPython scripts\doctor.py --allow-missing-model } else { & $ragVenvPython scripts\doctor.py }
    if ($LASTEXITCODE -ne 0) { throw 'Environment check failed. See the messages above.' }
    Write-Host 'Setup complete. Double-click start.bat to open the demo.' -ForegroundColor Green
    exit 0
} catch {
    Write-Host $_.Exception.Message -ForegroundColor Red
    exit 1
}
