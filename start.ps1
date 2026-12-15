# Starts ConvGuard on http://127.0.0.1:8000 and opens it in the default browser.
# If a WSL distro with Ollama is present, it is kept awake so the real model stays available.
# Optional: -Port 8080, -OllamaHost http://127.0.0.1:11434, -NoBrowser
param(
  [int]$Port = 8000,
  [string]$OllamaHost = "",
  [switch]$NoBrowser
)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
if ($OllamaHost) { $env:OLLAMA_HOST = $OllamaHost }
$env:PYTHONIOENCODING = "utf-8"

# Keep the WSL VM (and the Ollama service inside it) from idling out.
try {
  $distro = (wsl.exe -l -q 2>$null | ForEach-Object { ($_ -replace "`0", "").Trim() } | Where-Object { $_ -and $_ -notlike "docker-desktop*" } | Select-Object -First 1)
  if ($distro) {
    $alive = Get-CimInstance Win32_Process -Filter "Name='wsl.exe'" | Where-Object { $_.CommandLine -like "*sleep*infinity*" }
    if (-not $alive) { Start-Process wsl.exe -ArgumentList "-d", $distro, "-e", "sleep", "infinity" -WindowStyle Hidden }
  }
} catch { }

# Windows' localhost relay for WSL is sometimes missing (for example after a native Windows
# Ollama held port 11434). If localhost has no models, talk to the WSL VM's address directly.
if (-not $OllamaHost) {
  $hasModels = $false
  try { $hasModels = ((Invoke-RestMethod -Uri "http://127.0.0.1:11434/api/tags" -TimeoutSec 3).models.Count -gt 0) } catch { }
  if (-not $hasModels) {
    try {
      $ip = ((wsl.exe -e hostname -I) -split "\s+" | Where-Object { $_ -match "^\d+\.\d+\.\d+\.\d+$" } | Select-Object -First 1)
      if ($ip -and ((Invoke-RestMethod -Uri "http://${ip}:11434/api/tags" -TimeoutSec 3).models.Count -gt 0)) {
        $env:OLLAMA_HOST = "http://${ip}:11434"
        Write-Host "Using Ollama in WSL at $env:OLLAMA_HOST"
      }
    } catch { }
  }
}

Write-Host "ConvGuard: http://127.0.0.1:$Port"
if (-not $NoBrowser) { Start-Process "http://127.0.0.1:$Port" }
python -m convguard serve --host 127.0.0.1 --port $Port
