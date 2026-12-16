$ErrorActionPreference = "Stop"

function Get-DeployStateDirectory {
    if (-not [string]::IsNullOrWhiteSpace($env:PAYLINK_DEPLOY_STATE_DIR)) {
        return $env:PAYLINK_DEPLOY_STATE_DIR
    }

    return Join-Path $env:ProgramData "PayLink\deploy"
}

function Invoke-Compose {
    param(
        [Parameter(Mandatory = $true)]
        [string]$WorkingDirectory,
        [Parameter(Mandatory = $true)]
        [string[]]$Arguments
    )

    Push-Location $WorkingDirectory
    try {
        & docker compose -p paylink-deploy @Arguments
        if ($LASTEXITCODE -ne 0) {
            throw "docker compose failed with exit code $LASTEXITCODE"
        }
    }
    finally {
        Pop-Location
    }
}

function Invoke-Git {
    param(
        [Parameter(Mandatory = $true)]
        [string]$WorkingDirectory,
        [Parameter(Mandatory = $true)]
        [string[]]$Arguments
    )

    $output = & git -C $WorkingDirectory @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "git $($Arguments -join ' ') failed with exit code $LASTEXITCODE"
    }

    return ($output -join [Environment]::NewLine).Trim()
}

function Invoke-LastGoodRollback {
    param(
        [Parameter(Mandatory = $true)]
        [string]$RepositoryRoot
    )

    $stateDirectory = Get-DeployStateDirectory
    $shaFile = Join-Path $stateDirectory "last-good-sha"
    if (-not (Test-Path -LiteralPath $shaFile)) {
        Write-Host "no previous good deploy"
        return $false
    }

    $sha = (Get-Content -LiteralPath $shaFile -Raw).Trim()
    if ([string]::IsNullOrWhiteSpace($sha)) {
        Write-Host "no previous good deploy"
        return $false
    }

    $worktreePath = Join-Path ([IO.Path]::GetTempPath()) "paylink-rollback-$([guid]::NewGuid().ToString('N'))"
    try {
        $null = Invoke-Git -WorkingDirectory $RepositoryRoot -Arguments @(
            "worktree", "add", "--detach", $worktreePath, $sha
        )
        $null = Invoke-Compose -WorkingDirectory $worktreePath -Arguments @(
            "up", "-d", "--build"
        )
        Write-Host "rollback deployed $sha"
        return $true
    }
    catch {
        Write-Host "rollback failed: $($_.Exception.Message)"
        return $false
    }
    finally {
        if (Test-Path -LiteralPath $worktreePath) {
            try {
                $null = Invoke-Git -WorkingDirectory $RepositoryRoot -Arguments @(
                    "worktree", "remove", "--force", $worktreePath
                )
            }
            catch {
                Write-Host "temporary rollback worktree cleanup failed: $($_.Exception.Message)"
            }
        }
    }
}
