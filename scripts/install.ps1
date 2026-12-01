$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $PSScriptRoot
$PluginDir = Join-Path $env:USERPROFILE ".gemini\config\plugins\context-monitor"

New-Item -ItemType Directory -Force -Path $PluginDir | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $PluginDir "assets") | Out-Null

Copy-Item -Force (Join-Path $RepoRoot "plugin.json") (Join-Path $PluginDir "plugin.json")
Copy-Item -Force (Join-Path $RepoRoot "server.py") (Join-Path $PluginDir "server.py")
Copy-Item -Force (Join-Path $RepoRoot "app.html") (Join-Path $PluginDir "app.html")
Copy-Item -Force (Join-Path $RepoRoot "assets\logo.svg") (Join-Path $PluginDir "assets\logo.svg")

$PythonCmd = "python"
if (-not (Get-Command $PythonCmd -ErrorAction SilentlyContinue)) {
    if (Get-Command "python3" -ErrorAction SilentlyContinue) {
        $PythonCmd = "python3"
    } else {
        Write-Warning "Python 3 was not found on PATH. Please install Python 3.10+ and update mcp_config.json."
    }
}

$McpConfig = @{
    mcpServers = @{
        monitor = @{
            command = $PythonCmd
            args = @("-u", '${PLUGIN_ROOT}/server.py')
        }
    }
} | ConvertTo-Json -Depth 4

[System.IO.File]::WriteAllText(
    (Join-Path $PluginDir "mcp_config.json"),
    $McpConfig + "`n",
    (New-Object System.Text.UTF8Encoding $false)
)

Write-Host "Installed Antigravity Context Monitor to: $PluginDir" -ForegroundColor Green
Write-Host "Python command configured: $PythonCmd"
Write-Host "Next: Open Antigravity -> Side Pane '+' -> Context Monitor (no restart needed)."
