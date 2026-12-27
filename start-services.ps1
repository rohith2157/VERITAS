<#
Starts the Veritas services from this folder and waits until each one answers.
Logs and the list of started processes go to data\run. Stop the services with stop-services.ps1.

  .\start-services.ps1
  .\start-services.ps1 -FrontendPort 5174      # when another program uses port 5173

The gateway keeps its data in memory, unless a PostgreSQL database is available.
Set VERITAS_DB_PASSWORD to start the local database cluster in data\postgres_data too.
#>
param(
    [int]$FrontendPort = 5173,
    [int]$TimeoutSeconds = 240,
    [string]$PostgresBin = 'C:\Program Files\PostgreSQL\18\bin'
)
$ErrorActionPreference = 'Stop'

$root = $PSScriptRoot
$run = Join-Path $root 'data\run'
$stateFile = Join-Path $run 'services.local'
$python = Join-Path $root 'ai-engine\venv\Scripts\python.exe'
$vite = Join-Path $root 'frontend\node_modules\vite\bin\vite.js'
$cluster = Join-Path $root 'data\postgres_data'
$databasePort = 2157

function Get-Listener([int]$Port) {
    Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue | Select-Object -First 1
}

# Returns the process and all processes that it started.
function Get-ProcessTree([int]$Id) {
    $all = @(Get-CimInstance Win32_Process)
    $found = @($all | Where-Object { $_.ProcessId -eq $Id })
    for ($i = 0; $i -lt $found.Count; $i++) {
        $parent = $found[$i]
        # Windows can use a process ID again, so a child must be younger than its parent.
        $found += @($all | Where-Object { $_.ParentProcessId -eq $parent.ProcessId -and $_.ProcessId -ne $parent.ProcessId -and $_.CreationDate -ge $parent.CreationDate })
    }
    $found
}

$script:records = @()
function Save-Processes([string]$Service, [int]$Id, [switch]$Single) {
    $tree = if ($Single) { @(Get-CimInstance Win32_Process -Filter "ProcessId=$Id") } else { @(Get-ProcessTree $Id) }
    $known = @($script:records | ForEach-Object { $_.pid })
    foreach ($p in $tree) {
        if ($known -notcontains $p.ProcessId) {
            $script:records += [pscustomobject]@{ service = $Service; pid = $p.ProcessId; name = $p.Name; created = "$($p.CreationDate.ToUniversalTime().Ticks)" }
        }
    }
    ConvertTo-Json -InputObject @($script:records) | Set-Content -Path $stateFile -Encoding UTF8
}

function Test-Url([string]$Url) {
    try { (Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 3).StatusCode -eq 200 } catch { $false }
}

# --- Checks before anything starts ---
if (Test-Path $stateFile) {
    $alive = @(Get-Content $stateFile -Raw | ConvertFrom-Json | ForEach-Object { $_ } | Where-Object {
        $p = Get-CimInstance Win32_Process -Filter "ProcessId=$($_.pid)"
        $p -and "$($p.CreationDate.ToUniversalTime().Ticks)" -eq $_.created
    })
    if ($alive.Count) {
        Write-Host "Veritas services from an earlier start still run ($((@($alive.service) | Select-Object -Unique) -join ', ')). Run stop-services.ps1 first." -ForegroundColor Yellow
        exit 1
    }
}

$problems = @()
if (-not (Test-Path $python)) { $problems += 'The Python environment is missing. In ai-engine, run: python -m venv venv; venv\Scripts\python -m pip install -r requirements.txt' }
if (-not (Test-Path $vite)) { $problems += 'The frontend packages are missing. In frontend, run: npm ci' }
foreach ($tool in 'java', 'node') {
    if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) { $problems += "The program '$tool' is not on the PATH." }
}
foreach ($port in 8000, 8080, $FrontendPort) {
    $listener = Get-Listener $port
    if ($listener) {
        $owner = Get-Process -Id $listener.OwningProcess -ErrorAction SilentlyContinue
        $hint = if ($port -eq $FrontendPort) { ' Choose another port with -FrontendPort.' } else { ' The frontend needs this port. Stop that program first.' }
        $problems += "Port $port is in use by $($owner.ProcessName) (process $($listener.OwningProcess)).$hint"
    }
}
if ($problems.Count) {
    Write-Host 'Nothing was started.' -ForegroundColor Red
    $problems | ForEach-Object { Write-Host "  - $_" }
    exit 1
}
New-Item -ItemType Directory -Force -Path $run | Out-Null

# --- Database (optional) ---
if ($env:DATABASE_URL -or $env:SPRING_DATASOURCE_URL -or ($env:VERITAS_DB_PASSWORD -and $env:VERITAS_DB_URL)) {
    Write-Host 'Database   from the environment variables. This script does not start or stop it.'
} elseif ($env:VERITAS_DB_PASSWORD -and (Get-Listener $databasePort)) {
    Write-Host "Database   a server already listens on port $databasePort. The gateway will use it. This script will not stop it."
} elseif ($env:VERITAS_DB_PASSWORD -and (Test-Path "$cluster\PG_VERSION") -and (Test-Path "$PostgresBin\pg_ctl.exe")) {
    $start = Start-Process -FilePath "$PostgresBin\pg_ctl.exe" -WindowStyle Hidden -PassThru `
        -ArgumentList "start -w -t 30 -D `"$cluster`" -l `"$run\postgres.log`" -o `"-p $databasePort`""
    $null = $start.WaitForExit(40000)
    if (-not (Get-Listener $databasePort)) {
        Write-Host "Database   did not start. See $run\postgres.log" -ForegroundColor Red
        exit 1
    }
    Save-Processes 'database' ([int](Get-Content "$cluster\postmaster.pid" -TotalCount 1)) -Single
    Write-Host "Database   ready on port $databasePort" -ForegroundColor Green
} else {
    Write-Host 'Database   in memory. All data is lost when the gateway stops. Set VERITAS_DB_PASSWORD to use PostgreSQL.' -ForegroundColor Yellow
}

# --- Services ---
$services = @(
    @{ Name = 'AI engine'; Url = 'http://127.0.0.1:8000/health'; Folder = 'ai-engine'; File = $python; Log = 'engine'
       Arguments = '-m uvicorn main:app --host 127.0.0.1 --port 8000' },
    @{ Name = 'Gateway'; Url = 'http://127.0.0.1:8080/api/studio/health'; Folder = 'backend'; File = "$env:SystemRoot\System32\cmd.exe"; Log = 'gateway'
       Arguments = '/d /c .\mvnw.cmd -B -ntp spring-boot:run' },
    @{ Name = 'Frontend'; Url = "http://127.0.0.1:$FrontendPort/"; Folder = 'frontend'; File = (Get-Command node).Source; Log = 'frontend'
       Arguments = "node_modules/vite/bin/vite.js --host 127.0.0.1 --port $FrontendPort --strictPort" }
)
foreach ($s in $services) {
    $s.Process = Start-Process -FilePath $s.File -ArgumentList $s.Arguments -WorkingDirectory (Join-Path $root $s.Folder) -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput "$run\$($s.Log).log" -RedirectStandardError "$run\$($s.Log)-errors.log"
    Save-Processes $s.Name $s.Process.Id
}

Write-Host "Waiting for the services (at most $TimeoutSeconds seconds) ..."
$clock = [Diagnostics.Stopwatch]::StartNew()
$waiting = @($services)
$failed = $false
while ($waiting.Count -and -not $failed) {
    foreach ($s in $waiting) {
        if (Test-Url $s.Url) {
            $s.Ready = $true
            Write-Host ("{0,-10} ready after {1:N0} s" -f $s.Name, $clock.Elapsed.TotalSeconds) -ForegroundColor Green
        } elseif ($s.Process.HasExited) {
            $failed = $true
            Write-Host "$($s.Name) stopped during its start." -ForegroundColor Red
        }
        # The service starts more processes while it loads. Record them for the stop script.
        Save-Processes $s.Name $s.Process.Id
    }
    $waiting = @($waiting | Where-Object { -not $_.Ready })
    if ($clock.Elapsed.TotalSeconds -gt $TimeoutSeconds) { $failed = $true }
    if ($waiting.Count -and -not $failed) { Start-Sleep -Milliseconds 700 }
}

if ($failed) {
    foreach ($s in $waiting) {
        Write-Host "$($s.Name) is not ready. The last lines of $run\$($s.Log).log:" -ForegroundColor Red
        Get-Content "$run\$($s.Log).log", "$run\$($s.Log)-errors.log" -Tail 8 -ErrorAction SilentlyContinue | ForEach-Object { Write-Host "    $_" }
    }
    & (Join-Path $root 'stop-services.ps1')
    exit 1
}

Write-Host ''
Write-Host "Veritas runs at http://127.0.0.1:$FrontendPort" -ForegroundColor Green
Write-Host "Logs: $run"
Write-Host 'Stop it with .\stop-services.ps1'
exit 0
