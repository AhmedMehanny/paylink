$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "deployment-common.ps1")

$repositoryRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
if (Invoke-LastGoodRollback -RepositoryRoot $repositoryRoot) {
    exit 0
}

exit 1
