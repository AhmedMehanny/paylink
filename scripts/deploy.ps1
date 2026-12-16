$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "deployment-common.ps1")

$repositoryRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$stateDirectory = Get-DeployStateDirectory
$shaFile = Join-Path $stateDirectory "last-good-sha"

try {
    New-Item -ItemType Directory -Path $stateDirectory -Force | Out-Null
    $workingTreeStatus = Invoke-Git -WorkingDirectory $repositoryRoot -Arguments @(
        "status", "--porcelain"
    )
    if (-not [string]::IsNullOrWhiteSpace($workingTreeStatus)) {
        throw "deployment requires a clean Git working tree"
    }

    Invoke-Compose -WorkingDirectory $repositoryRoot -Arguments @("up", "-d", "--build")

    $deadline = (Get-Date).AddSeconds(90)
    $healthy = $false
    while ((Get-Date) -lt $deadline) {
        try {
            $health = Invoke-RestMethod -Uri "http://localhost:8000/health" -TimeoutSec 2
            if ($health.status -eq "up" -and $health.database -eq "up") {
                $healthy = $true
                break
            }
        }
        catch {
            # The service may still be starting; retry until the deadline.
        }

        Start-Sleep -Seconds 2
    }

    if (-not $healthy) {
        throw "health check did not report up within 90 seconds"
    }

    $sha = Invoke-Git -WorkingDirectory $repositoryRoot -Arguments @("rev-parse", "HEAD")
    Set-Content -LiteralPath $shaFile -Value $sha -NoNewline -Encoding ASCII
    Write-Output "last good deploy: $sha"
    exit 0
}
catch {
    Write-Output "deployment failed: $($_.Exception.Message)"
    try {
        Invoke-Compose -WorkingDirectory $repositoryRoot -Arguments @("logs", "--tail", "50")
    }
    catch {
        Write-Output "could not read compose logs: $($_.Exception.Message)"
    }

    $null = Invoke-LastGoodRollback -RepositoryRoot $repositoryRoot
    exit 1
}
