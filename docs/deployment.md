# Local deployment and rollback

## Pipeline behavior

The existing `build-lint-test` job remains the gate. A separate `deploy` job
runs only after that job succeeds on a `push` to `main`; it does not run for
`pull_request` events. The Windows self-hosted runner checks out the full Git
history, then runs `scripts/deploy.ps1` with Windows PowerShell.

The script requires a clean checkout, runs
`docker compose -p paylink-deploy up -d --build`, and polls
`http://localhost:8000/health` for up to 90 seconds. It accepts only the JSON
response `{"status":"up","database":"up"}`. On success it writes the
checked-out commit SHA to `last-good-sha` and prints it. On failure it prints
the last 50 lines from the deployment Compose project, attempts rollback to the
saved SHA, and exits with code 1. If no saved SHA exists, it prints
`no previous good deploy` and exits 1.

The persistent SHA file is outside the ephemeral Actions checkout:
`C:\ProgramData\PayLink\deploy\last-good-sha`. Set
`PAYLINK_DEPLOY_STATE_DIR` to a different persistent directory if needed. The
runner account must be able to create and update this directory. For example,
from an elevated PowerShell, create it and grant Modify permission to the
account that will run the runner:

```powershell
$stateDir = 'C:\ProgramData\PayLink\deploy'
New-Item -ItemType Directory -Path $stateDir -Force
icacls $stateDir /grant 'COMPUTER\RUNNER_ACCOUNT:(OI)(CI)M'
```

Replace `COMPUTER\RUNNER_ACCOUNT` with the actual Windows account. If using a
custom state directory, configure `PAYLINK_DEPLOY_STATE_DIR` as a machine
environment variable so the runner service can see it, then restart the
service. For an interactive `run.cmd` runner, set it in the same PowerShell
session before starting the runner.

## Register the Windows runner

1. In the GitHub repository, open **Settings → Actions → Runners → New
   self-hosted runner**, then choose **Windows** and the laptop's architecture.
2. Follow GitHub's displayed download and extraction commands in an
   administrator PowerShell. GitHub recommends `C:\actions-runner` for a
   Windows runner.
3. Run the displayed `config.cmd` command with the repository URL and the
   short-lived registration token shown by GitHub. Do not store that token in
   this repository, a script, or a prompt log. Choose a distinct runner name
   and the `self-hosted`, `Windows`, and `X64` labels when prompted or when
   configuring labels.
4. During configuration, choose whether to install the runner as a Windows
   service. Installing a service requires administrator privileges. Ensure
   the service account can access Docker Desktop, the persistent state
   directory, and the repository runner files. The default runner labels
   include `self-hosted`, so the workflow can select it.
5. For a service, confirm it is running in **Services**. For interactive use,
   start `run.cmd` from the runner directory and keep that terminal and user
   session open. Do not start `run.cmd` while the same runner is running as a
   service.
6. Confirm the runner appears **Online** in the repository's Runners page.

GitHub's current instructions are in its guides for [adding a self-hosted
runner](https://docs.github.com/en/actions/how-tos/manage-runners/self-hosted-runners/add-runners)
and [configuring it as a service](https://docs.github.com/en/actions/how-tos/manage-runners/self-hosted-runners/configure-the-application?platform=windows).

## Run deployment by hand

Use a clean, committed checkout and make sure Docker Desktop is running. From
the repository root:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\deploy.ps1
$LASTEXITCODE
```

The script uses the same `paylink-deploy` Compose project as the pipeline. Its
containers and `dbdata` volume stay separate from the ordinary local Compose
project. Check the result with:

```powershell
Invoke-RestMethod http://localhost:8000/health
docker compose -p paylink-deploy ps
Get-Content C:\ProgramData\PayLink\deploy\last-good-sha
```

To request rollback by hand:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\rollback.ps1
$LASTEXITCODE
```

Rollback reads the saved SHA, checks it out in a uniquely named temporary Git
worktree under the system temp directory, and runs
`docker compose -p paylink-deploy up -d --build` from that worktree. It removes
the temporary worktree afterward. It never checks out another revision in or
changes files in the working tree used to launch the script. The saved SHA is
not changed by rollback.

Automatic rollback uses the same procedure after a failed deployment, after
printing the deployment project's last 50 log lines. Both rollback modes need
the saved commit to exist in local Git history; the Actions checkout fetches
full history for this reason.

## Requirements and limitations

- Ports **8000** (API) and **5532** (PostgreSQL) must be free on the laptop.
  The project name isolates Compose resources, but cannot prevent host-port
  collisions with another stack. Check listening ports with
  `Get-NetTCPConnection -LocalPort 8000,5532 -State Listen`.
- The laptop, Docker Desktop, and the runner must be on and available. An
  interactive runner stops when `run.cmd` or its user session stops. A service
  can start with Windows, but Docker Desktop must also be available to that
  service account before the deployment runs.
- The health endpoint has no authentication. It only checks that the API can
  execute `SELECT 1` against its database; it does not verify every service or
  integration.
- If the first deployment fails, there is no known-good SHA to restore. The
  deployment exits 1 and reports `no previous good deploy`.
- Rollback restores application files and rebuilds the containers. It does
  not restore or downgrade database data/schema. Keep future schema changes
  compatible with the previous application version during rollback.
- A manual deploy requires a clean working tree so the recorded commit SHA
  identifies the code that was built.
