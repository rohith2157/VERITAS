<#
Stops the processes that start-services.ps1 recorded in data\run\services.local. It stops nothing else.
A process stops only if its ID, name, and start time still match the record.
#>
param([string]$PostgresBin = 'C:\Program Files\PostgreSQL\18\bin')
$ErrorActionPreference = 'Stop'

$stateFile = Join-Path $PSScriptRoot 'data\run\services.local'
$cluster = Join-Path $PSScriptRoot 'data\postgres_data'

if (-not (Test-Path $stateFile)) {
    Write-Host 'No started services are on record. Nothing was stopped.'
    exit 0
}

# Returns the running process of a record, or nothing when the ID belongs to another process now.
function Get-Recorded($Record) {
    $p = Get-CimInstance Win32_Process -Filter "ProcessId=$($Record.pid)"
    if ($p -and $p.Name -eq $Record.name -and "$($p.CreationDate.ToUniversalTime().Ticks)" -eq $Record.created) { $p }
}

$records = @(Get-Content $stateFile -Raw | ConvertFrom-Json | ForEach-Object { $_ })
$left = @()
foreach ($group in $records | Group-Object service) {
    $running = @($group.Group | Where-Object { Get-Recorded $_ })
    if (-not $running.Count) {
        Write-Host ("{0,-10} was not running" -f $group.Name)
        continue
    }
    if ($group.Name -eq 'database') {
        # A database must close its files, so ask it to stop.
        & "$PostgresBin\pg_ctl.exe" stop -D $cluster -m fast -w -t 30 | Out-Null
    } else {
        foreach ($r in $running) {
            # Check again: a parent can take its child with it.
            if (Get-Recorded $r) { Stop-Process -Id $r.pid -Force -Confirm:$false -ErrorAction SilentlyContinue }
        }
        for ($i = 0; $i -lt 20 -and @($running | Where-Object { Get-Recorded $_ }).Count; $i++) { Start-Sleep -Milliseconds 250 }
    }
    $still = @($running | Where-Object { Get-Recorded $_ })
    if ($still.Count) {
        $left += $still
        Write-Host ("{0,-10} still runs: process {1}" -f $group.Name, (@($still.pid) -join ', ')) -ForegroundColor Red
    } else {
        Write-Host ("{0,-10} stopped" -f $group.Name) -ForegroundColor Green
    }
}

if ($left.Count) {
    ConvertTo-Json -InputObject @($left) | Set-Content -Path $stateFile -Encoding UTF8
    exit 1
}
Remove-Item $stateFile -Confirm:$false
exit 0
