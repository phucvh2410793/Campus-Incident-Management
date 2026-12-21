<#
.SYNOPSIS
    N5-NC10 helper: configure n8n Header Auth credential outside Git, import and publish workflows.
.DESCRIPTION
    Reads CIM_INTERNAL_SERVICE_BEARER_TOKENS (first token if comma-separated) from the current
    environment or untracked .env file, imports the 'CIM Internal Service Bearer' credential
    into the running n8n container using a temporary file that is immediately deleted, imports
    all 4 N5 workflows, publishes the 3 production workflows, and restarts n8n.
.EXAMPLE
    $env:CIM_INTERNAL_SERVICE_BEARER_TOKENS = "replace-with-your-local-service-token"
    .\scripts\setup-n5-n8n.ps1
#>
[CmdletBinding()]
param(
    [string]$EnvFile = ".env",
    [switch]$SkipRestart
)

$ErrorActionPreference = "Stop"

function Get-ServiceToken {
    param([string]$Path)
    if ($env:CIM_INTERNAL_SERVICE_BEARER_TOKENS) {
        return ($env:CIM_INTERNAL_SERVICE_BEARER_TOKENS -split ",")[0].Trim()
    }
    if (Test-Path $Path) {
        foreach ($line in Get-Content $Path) {
            if ($line -match '^\s*CIM_INTERNAL_SERVICE_BEARER_TOKENS\s*=\s*(.+)$') {
                $raw = $Matches[1].Trim().Trim('"').Trim("'")
                return ($raw -split ",")[0].Trim()
            }
        }
    }
    throw "CIM_INTERNAL_SERVICE_BEARER_TOKENS not found in environment or '$Path'. Keep secrets outside Git."
}

$token = Get-ServiceToken -Path $EnvFile
if (-not $token) {
    throw "Service token is empty."
}

$ready = $false
for ($attempt = 0; $attempt -lt 15; $attempt++) {
    docker compose exec -T n8n node -e "fetch('http://127.0.0.1:5678/healthz/readiness').then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))"
    if ($LASTEXITCODE -eq 0) {
        $ready = $true
        break
    }
    Start-Sleep -Seconds 2
}
if (-not $ready) {
    throw "n8n is not ready. Check 'docker compose logs n8n' before importing."
}

Write-Host "[1/4] Importing n8n Header Auth credential outside Git (temporary file auto-deleted)..."
$credPayload = @(
    @{
        id   = "cim-internal-service-bearer"
        name = "CIM Internal Service Bearer"
        type = "httpHeaderAuth"
        data = @{
            name  = "Authorization"
            value = "Bearer $token"
        }
    }
)
$credPayload = ConvertTo-Json -InputObject $credPayload -Depth 5 -Compress

$tempLocal = [System.IO.Path]::GetTempFileName()
try {
    [System.IO.File]::WriteAllText($tempLocal, $credPayload, [System.Text.UTF8Encoding]::new($false))
    docker compose cp $tempLocal n8n:/tmp/cim-n5-cred.json
    if ($LASTEXITCODE -ne 0) { throw "Failed to copy temp credential into n8n container." }
    docker compose exec -T -e N8N_RUNNERS_BROKER_PORT=5680 n8n n8n import:credentials --input=/tmp/cim-n5-cred.json
    if ($LASTEXITCODE -ne 0) { throw "Failed to import credential into n8n." }
}
finally {
    if (Test-Path $tempLocal) { Remove-Item -Force $tempLocal }
    docker compose exec -T n8n rm -f /tmp/cim-n5-cred.json 2>$null | Out-Null
}

Write-Host "[2/4] Copying and importing 4 N5 workflows..."
$workflows = @(
    "health-check.json",
    "event-processor.json",
    "notification-processor.json",
    "sla-check.json"
)
foreach ($wf in $workflows) {
    docker compose cp "workflows/$wf" "n8n:/tmp/$wf"
    if ($LASTEXITCODE -ne 0) { throw "Failed to copy workflows/$wf" }
    docker compose exec -T -e N8N_RUNNERS_BROKER_PORT=5680 n8n n8n import:workflow --input="/tmp/$wf"
    if ($LASTEXITCODE -ne 0) { throw "Failed to import workflows/$wf" }
}

Write-Host "[3/4] Publishing active N5 workflows..."
$publishIds = @(
    "CIMEventProcessor001",
    "CIMNotificationProcessor001",
    "CIMSlaScheduleCheck001"
)
foreach ($id in $publishIds) {
    docker compose exec -T -e N8N_RUNNERS_BROKER_PORT=5680 n8n n8n publish:workflow --id=$id
    if ($LASTEXITCODE -ne 0) { throw "Failed to publish workflow $id" }
}

if (-not $SkipRestart) {
    Write-Host "[4/4] Restarting n8n to register production webhooks..."
    docker compose restart n8n
    if ($LASTEXITCODE -ne 0) { throw "Failed to restart n8n" }
}

Write-Host "DONE: n8n credentials configured outside Git and workflows published."
