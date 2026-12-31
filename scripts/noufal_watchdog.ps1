<#
.SYNOPSIS
    NOUFAL Trading System — Auto-Start & Network-Recovery Watchdog (Windows PowerShell 5.1)
.DESCRIPTION
    Single-instance supervisor that keeps all 5 NOUFAL Demo services alive without ever
    spawning duplicate processes:
      1. Modular Dashboard Server (dashboard/app.py on port 8503)
      2. Telegram Signal Listener (@XAUUSDGOLDMASTER64, Magic 270004, --execute-demo)
      3. SR_SHIFT MT5 Demo Runner (Magic 270002)
      4. EMA_PULL12 MT5 Demo Worker (Magic 270003)
      5. AMD_SMC MT5 Demo Worker (Magic 270001)

    Enforces DEMO_ONLY=True strictly (Live/Contest accounts remain hard-blocked inside Python).
    Waits cleanly until MT5 terminal & internet are reachable before starting trading workers,
    and detects network-drop recovery automatically.
#>
[CmdletBinding()]
param(
    [switch]$Once,
    [int]$IntervalSeconds = 20
)

$ErrorActionPreference = "Continue"

# ------------------------------------------------------------------
# Paths & Constants
# ------------------------------------------------------------------
$RepoRoot     = Split-Path -Parent $PSScriptRoot
$ManagerDir   = Join-Path $RepoRoot "manager"
$StatusPath    = Join-Path $ManagerDir "watchdog_status.json"
$ThermalPath   = Join-Path $ManagerDir "thermal_status.json"
$ThermalCfg    = Join-Path $ManagerDir "thermal_config.json"
$ThermalTest   = Join-Path $ManagerDir "thermal_test_override.json"
$LockPidPath   = Join-Path $ManagerDir "watchdog_lock.pid"
$LogPath       = Join-Path $ManagerDir "watchdog.log"
$DashboardRel  = "manager\agent_training_ui\Trading_System_Dashboard_Modular_Starter (1)\Trading_System_Dashboard\dashboard\app.py"
$Mt5ExePath    = "C:\Program Files\MetaTrader 5\terminal64.exe"
$TaskName      = "NOUFAL_Trading_Watchdog"
$PythonExe     = "C:\Users\User\AppData\Local\Python\pythoncore-3.14-64\python.exe"
if (-not (Test-Path $PythonExe)) {
    $PythonExe = "py"
}

# Thermal Protection Thresholds (overridable via manager/thermal_config.json)
$WarmTempC            = 78.0
$PauseTempC           = 88.0
$ResumeTempC          = 75.0
$FallbackWarmCpuPct   = 78
$FallbackPauseCpuPct  = 92
$FallbackResumeCpuPct = 65
$FallbackHighCycles   = 3
$PauseableServices    = @("sr_shift", "ema_pull12", "amd_smc")

if (-not (Test-Path $ManagerDir)) {
    New-Item -ItemType Directory -Path $ManagerDir -Force | Out-Null
}

# Enforce DEMO_ONLY guard in child environment
$env:NOUFAL_DEMO_ONLY = "1"
if (-not $env:NOUFAL_TG_API_ID)   { $env:NOUFAL_TG_API_ID   = "37803076" }
if (-not $env:NOUFAL_TG_API_HASH) { $env:NOUFAL_TG_API_HASH = "7fc3af77a7a28a08a8aca7361a9f5f72" }

# ------------------------------------------------------------------
# Logging Helper (bounded size)
# ------------------------------------------------------------------
function Write-WatchdogLog {
    param([string]$Message, [string]$Level = "INFO")
    try {
        if ((Test-Path $LogPath) -and ((Get-Item $LogPath).Length -gt 2097152)) {
            $tail = Get-Content -Path $LogPath -Tail 500 -ErrorAction SilentlyContinue
            [System.IO.File]::WriteAllLines($LogPath, $tail, (New-Object System.Text.UTF8Encoding($false)))
        }
        $ts = (Get-Date).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ssZ")
        $line = "[$ts] [$Level] [PID:$PID] $Message"
        Add-Content -Path $LogPath -Value $line -Encoding UTF8
    } catch {
        # Never crash on logging
    }
}

# ------------------------------------------------------------------
# Single-Instance Mutex Guard
# ------------------------------------------------------------------
$createdNew = $false
$mutex = $null
try {
    $mutex = New-Object System.Threading.Mutex($true, "Local\NOUFAL_Trading_Watchdog_Mutex", [ref]$createdNew)
} catch {
    $createdNew = $false
}

if (-not $createdNew) {
    Write-WatchdogLog "Another NOUFAL Watchdog instance is already running. Exiting cleanly without duplicates." "INFO"
    exit 0
}

try {
    [System.IO.File]::WriteAllText($LockPidPath, "$PID", (New-Object System.Text.UTF8Encoding($false)))
} catch {}

# ------------------------------------------------------------------
# Helper Functions
# ------------------------------------------------------------------
function Test-InternetReachable {
    $targets = @(
        @{ Host = "1.1.1.1"; Port = 443 },
        @{ Host = "8.8.8.8"; Port = 443 }
    )
    foreach ($t in $targets) {
        $client = $null
        try {
            $client = New-Object System.Net.Sockets.TcpClient
            $iar = $client.BeginConnect($t.Host, $t.Port, $null, $null)
            $ok = $iar.AsyncWaitHandle.WaitOne(2000, $false)
            if ($ok -and $client.Connected) {
                $client.EndConnect($iar)
                return $true
            }
        } catch {
            # Try next target
        } finally {
            if ($client) { try { $client.Close() } catch {} }
        }
    }
    return $false
}

function Get-PythonProcesses {
    try {
        return @(Get-CimInstance Win32_Process -Filter "Name like 'python%'" -ErrorAction SilentlyContinue)
    } catch {
        return @()
    }
}

function Find-ServiceProcess {
    param(
        [array]$PythonProcs,
        [string[]]$MustContain
    )
    foreach ($p in $PythonProcs) {
        $cmd = [string]$p.CommandLine
        if (-not $cmd) { continue }
        $matched = $true
        foreach ($needle in $MustContain) {
            if ($cmd.IndexOf($needle, [System.StringComparison]::OrdinalIgnoreCase) -lt 0) {
                $matched = $false
                break
            }
        }
        if ($matched) {
            return [int]$p.ProcessId
        }
    }
    return $null
}

function Ensure-Mt5TerminalRunning {
    $mt5 = Get-Process -Name "terminal64" -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($mt5) {
        return [int]$mt5.Id
    }
    if (Test-Path $Mt5ExePath) {
        try {
            Write-WatchdogLog "MT5 terminal64.exe not running; launching $Mt5ExePath" "WARN"
            $proc = Start-Process -FilePath $Mt5ExePath -WorkingDirectory (Split-Path -Parent $Mt5ExePath) -PassThru
            return [int]$proc.Id
        } catch {
            Write-WatchdogLog "Failed to launch MT5 terminal64.exe: $($_.Exception.Message)" "ERROR"
        }
    }
    return $null
}

function Start-ManagedPython {
    param(
        [string]$ServiceName,
        [string[]]$ArgList
    )
    try {
        $stdoutLog = Join-Path $ManagerDir ("watchdog_" + $ServiceName + "_out.log")
        $stderrLog = Join-Path $ManagerDir ("watchdog_" + $ServiceName + "_err.log")
        # PowerShell 5.1 Start-Process does not auto-quote array items containing spaces
        $quotedArgs = ($ArgList | ForEach-Object {
            if ($_ -match '\s') { '"' + $_ + '"' } else { $_ }
        }) -join ' '
        $proc = Start-Process -FilePath $PythonExe `
            -ArgumentList $quotedArgs `
            -WorkingDirectory $RepoRoot `
            -WindowStyle Hidden `
            -RedirectStandardOutput $stdoutLog `
            -RedirectStandardError $stderrLog `
            -PassThru
        Write-WatchdogLog "Started $ServiceName (PID $($proc.Id))" "INFO"
        return [int]$proc.Id
    } catch {
        Write-WatchdogLog "Failed to start ${ServiceName}: $($_.Exception.Message)" "ERROR"
        return $null
    }
}

function Test-TaskRegistered {
    try {
        $t = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
        if ($t) { return $true }
    } catch {}
    $startupVbs = Join-Path ([Environment]::GetFolderPath("Startup")) "NOUFAL_Trading_Watchdog.vbs"
    return (Test-Path $startupVbs)
}

function Load-ThermalConfigOverrides {
    if (-not (Test-Path $ThermalCfg)) { return }
    try {
        $cfg = Get-Content -Path $ThermalCfg -Raw -ErrorAction Stop | ConvertFrom-Json
        if ($null -ne $cfg.warm_c)   { $script:WarmTempC   = [double]$cfg.warm_c }
        if ($null -ne $cfg.pause_c)  { $script:PauseTempC  = [double]$cfg.pause_c }
        if ($null -ne $cfg.resume_c) { $script:ResumeTempC = [double]$cfg.resume_c }
        if ($null -ne $cfg.fallback_pause_cpu_pct)  { $script:FallbackPauseCpuPct  = [int]$cfg.fallback_pause_cpu_pct }
        if ($null -ne $cfg.fallback_resume_cpu_pct) { $script:FallbackResumeCpuPct = [int]$cfg.fallback_resume_cpu_pct }
    } catch {}
}

function Get-LaptopThermalTelemetry {
    $tempC = $null
    $sensorSource = "CPU_LOAD_FALLBACK"
    $simulated = $false

    # Optional safe simulation file for testing pause/resume without overheating hardware
    if (Test-Path $ThermalTest) {
        try {
            $sim = Get-Content -Path $ThermalTest -Raw -ErrorAction Stop | ConvertFrom-Json
            if ($null -ne $sim.simulated_temp_c) {
                $tempC = [math]::Round([double]$sim.simulated_temp_c, 1)
                $sensorSource = "TEST_OVERRIDE"
                $simulated = $true
            }
        } catch {}
    }

    # 1) LibreHardwareMonitor / OpenHardwareMonitor WMI bridge (if installed)
    if ($null -eq $tempC) {
        foreach ($ns in @("root/LibreHardwareMonitor", "root/OpenHardwareMonitor")) {
            try {
                $sensors = Get-CimInstance -Namespace $ns -ClassName Sensor -ErrorAction Stop |
                    Where-Object { $_.SensorType -eq "Temperature" -and ($_.Name -match "CPU Package|Core Max|CPU Core") }
                if ($sensors) {
                    $maxT = ($sensors | Measure-Object -Property Value -Maximum).Maximum
                    if ($maxT -gt 10 -and $maxT -lt 125) {
                        $tempC = [math]::Round([double]$maxT, 1)
                        $sensorSource = $ns
                        break
                    }
                }
            } catch {}
        }
    }

    # 2) Windows ThermalZoneInformation Perf Counter
    if ($null -eq $tempC) {
        try {
            $tz = Get-CimInstance -ClassName Win32_PerfFormattedData_Counters_ThermalZoneInformation -ErrorAction Stop
            if ($tz) {
                $vals = @()
                foreach ($z in $tz) {
                    if ($z.HighPrecisionTemperature -and $z.HighPrecisionTemperature -gt 2000) {
                        $vals += ([double]$z.HighPrecisionTemperature / 10.0) - 273.15
                    } elseif ($z.Temperature -and $z.Temperature -gt 200) {
                        $vals += ([double]$z.Temperature) - 273.15
                    }
                }
                if ($vals.Count -gt 0) {
                    $maxT = ($vals | Measure-Object -Maximum).Maximum
                    if ($maxT -gt 10 -and $maxT -lt 125) {
                        $tempC = [math]::Round($maxT, 1)
                        $sensorSource = "WIN_THERMAL_ZONE"
                    }
                }
            }
        } catch {}
    }

    # 3) ACPI Thermal Zone
    if ($null -eq $tempC) {
        try {
            $acpi = Get-CimInstance -Namespace root/wmi -ClassName MSAcpi_ThermalZoneTemperature -ErrorAction Stop
            if ($acpi) {
                $maxK = ($acpi | Measure-Object -Property CurrentTemperature -Maximum).Maximum
                $cVal = ([double]$maxK / 10.0) - 273.15
                if ($cVal -gt 10 -and $cVal -lt 125) {
                    $tempC = [math]::Round($cVal, 1)
                    $sensorSource = "ACPI_WMI"
                }
            }
        } catch {}
    }

    # CPU Utilization
    $cpuPct = $null
    try {
        $cpu = Get-CimInstance Win32_Processor -ErrorAction SilentlyContinue | Measure-Object -Property LoadPercentage -Average
        if ($cpu -and $null -ne $cpu.Average) {
            $cpuPct = [int][math]::Round([double]$cpu.Average)
        }
    } catch {}

    # Battery & AC Charging State
    $batPct = $null
    $acPlugged = $true
    $chargingState = "AC_POWER"
    try {
        $bat = Get-CimInstance Win32_Battery -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($bat) {
            $batPct = [int]$bat.EstimatedChargeRemaining
            $st = [int]$bat.BatteryStatus
            # 2=AC/Plugged, 6/7/8/9=Charging, 1=Discharging on battery
            if ($st -in @(2, 6, 7, 8, 9)) {
                $acPlugged = $true
                $chargingState = if ($batPct -ge 99) { "AC_FULL" } else { "AC_CHARGING" }
            } elseif ($st -eq 1) {
                $acPlugged = $false
                $chargingState = "ON_BATTERY"
            } else {
                $acPlugged = $true
                $chargingState = "AC_POWER"
            }
        }
    } catch {}

    return [ordered]@{
        temp_c         = $tempC
        sensor_source  = $sensorSource
        simulated      = $simulated
        cpu_load_pct   = $cpuPct
        battery_pct    = $batPct
        ac_plugged     = $acPlugged
        charging_state = $chargingState
    }
}

function Write-WatchdogStatus {
    param(
        [bool]$NetworkOnline,
        [bool]$Mt5Running,
        [hashtable]$ServiceMap,
        [hashtable]$ThermalInfo,
        [string]$LastEvent
    )
    $runningCount = 0
    foreach ($k in $ServiceMap.Keys) {
        if ($ServiceMap[$k].running) { $runningCount++ }
    }
    $nowIso = (Get-Date).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ssZ")
    $ThermalInfo["updated_at_utc"] = $nowIso

    $payload = [ordered]@{
        armed                = $true
        status               = if ($ThermalInfo.thermal_paused) { "THERMAL_PAUSED" } else { "ARMED" }
        demo_only            = $true
        watchdog_pid         = $PID
        task_name            = $TaskName
        autostart_registered = (Test-TaskRegistered)
        network_online       = $NetworkOnline
        mt5_running          = $Mt5Running
        services_running     = $runningCount
        services_total       = $ServiceMap.Count
        services             = $ServiceMap
        thermal              = $ThermalInfo
        last_event           = $LastEvent
        updated_at_utc       = $nowIso
    }
    try {
        $json = $payload | ConvertTo-Json -Depth 6
        $tmpPath = "$StatusPath.$PID.tmp"
        [System.IO.File]::WriteAllText($tmpPath, $json, (New-Object System.Text.UTF8Encoding($false)))
        Move-Item -Path $tmpPath -Destination $StatusPath -Force

        $tJson = $ThermalInfo | ConvertTo-Json -Depth 5
        $tTmp  = "$ThermalPath.$PID.tmp"
        [System.IO.File]::WriteAllText($tTmp, $tJson, (New-Object System.Text.UTF8Encoding($false)))
        Move-Item -Path $tTmp -Destination $ThermalPath -Force
    } catch {
        Write-WatchdogLog "Status write warning: $($_.Exception.Message)" "WARN"
    }
}

# ------------------------------------------------------------------
# Managed Service Definitions
# ------------------------------------------------------------------
$Services = @(
    @{
        Key           = "dashboard"
        RequiresNet   = $false
        RequiresMt5   = $false
        MustContain   = @("dashboard\app.py")
        Args          = @("-u", $DashboardRel)
    },
    @{
        Key           = "tg_signal"
        RequiresNet   = $true
        RequiresMt5   = $true
        MustContain   = @("manager.telegram_signal_runner")
        Args          = @("-u", "-m", "manager.telegram_signal_runner", "--chat-id", "-1003945761528", "--chat-title", "XAUUSD GOLD MASTER", "--execute-demo")
    },
    @{
        Key           = "sr_shift"
        RequiresNet   = $true
        RequiresMt5   = $true
        MustContain   = @("manager.demo_runner", "sr_shift")
        Args          = @("-u", "-m", "manager.demo_runner", "--strategy", "sr_shift")
    },
    @{
        Key           = "ema_pull12"
        RequiresNet   = $true
        RequiresMt5   = $true
        MustContain   = @("manager.demo_engine_worker", "ema_pull12")
        Args          = @("-u", "-m", "manager.demo_engine_worker", "--strategy", "ema_pull12", "--lot", "0.01")
    },
    @{
        Key           = "amd_smc"
        RequiresNet   = $true
        RequiresMt5   = $true
        MustContain   = @("manager.demo_engine_worker", "amd_smc")
        Args          = @("-u", "-m", "manager.demo_engine_worker", "--strategy", "amd_smc", "--lot", "0.01")
    },
    @{
        Key           = "mtf_srbo_270005"
        RequiresNet   = $true
        RequiresMt5   = $true
        MustContain   = @("manager.mtf_session_range_worker", "270005")
        Args          = @("-u", "-m", "manager.mtf_session_range_worker", "--magic", "270005", "--dry-run")
    }
)

# ------------------------------------------------------------------
# Main Supervision Loop
# ------------------------------------------------------------------
Write-WatchdogLog "NOUFAL Watchdog ARMED (Repo=$RepoRoot, Interval=${IntervalSeconds}s, Once=$Once, PauseC=${PauseTempC}, ResumeC=${ResumeTempC})" "INFO"
$prevNet = $null
$thermalPaused = $false
$highCpuStreak = 0
$lastEvent = "Watchdog armed; monitoring 5 services + laptop thermal protection"

try {
    while ($true) {
        try {
            Load-ThermalConfigOverrides
            $netOnline = Test-InternetReachable
            $mt5Pid    = Ensure-Mt5TerminalRunning
            $mt5Up     = ($null -ne $mt5Pid)

            # Evaluate Laptop Thermal & Power Protection State
            $tel = Get-LaptopThermalTelemetry
            $tempC = $tel.temp_c
            $cpuPct = $tel.cpu_load_pct

            if ($null -ne $tempC) {
                $highCpuStreak = 0
                if ((-not $thermalPaused) -and ($tempC -ge $PauseTempC)) {
                    $thermalPaused = $true
                    $lastEvent = "THERMAL_PAUSED triggered (${tempC}C >= ${PauseTempC}C); pausing heavy runners until <= ${ResumeTempC}C"
                    Write-WatchdogLog $lastEvent "WARN"
                } elseif ($thermalPaused -and ($tempC -le $ResumeTempC)) {
                    $thermalPaused = $false
                    $lastEvent = "Thermal cooldown complete (${tempC}C <= ${ResumeTempC}C); auto-resuming paused Demo runners"
                    Write-WatchdogLog $lastEvent "INFO"
                }
            } else {
                # Safe fallback when direct OEM temperature sensor is unavailable
                if ($null -ne $cpuPct -and $cpuPct -ge $FallbackPauseCpuPct) {
                    $highCpuStreak++
                } else {
                    $highCpuStreak = 0
                }
                if ((-not $thermalPaused) -and ($highCpuStreak -ge $FallbackHighCycles)) {
                    $thermalPaused = $true
                    $lastEvent = "THERMAL_PAUSED triggered via CPU fallback (${cpuPct}% >= ${FallbackPauseCpuPct}% for ${highCpuStreak} cycles)"
                    Write-WatchdogLog $lastEvent "WARN"
                } elseif ($thermalPaused -and ($null -ne $cpuPct -and $cpuPct -le $FallbackResumeCpuPct)) {
                    $thermalPaused = $false
                    $lastEvent = "Thermal CPU cooldown complete (${cpuPct}% <= ${FallbackResumeCpuPct}%); auto-resuming Demo runners"
                    Write-WatchdogLog $lastEvent "INFO"
                }
            }

            $thermalStatus = "NORMAL"
            if ($thermalPaused) {
                $thermalStatus = "THERMAL_PAUSED"
            } elseif (($null -ne $tempC -and $tempC -ge $WarmTempC) -or ($null -eq $tempC -and $null -ne $cpuPct -and $cpuPct -ge $FallbackWarmCpuPct)) {
                $thermalStatus = "WARM"
            }

            if ($prevNet -eq $false -and $netOnline -eq $true) {
                $lastEvent = "Network restored; verifying all listeners and Demo runners"
                Write-WatchdogLog $lastEvent "INFO"
            } elseif ($prevNet -eq $true -and $netOnline -eq $false) {
                $lastEvent = "Network offline; waiting for connection recovery"
                Write-WatchdogLog $lastEvent "WARN"
            }
            $prevNet = $netOnline

            $pyProcs = Get-PythonProcesses
            $serviceMap = [ordered]@{}
            $pausedList = @()

            foreach ($svc in $Services) {
                $key = $svc.Key
                $existingPid = Find-ServiceProcess -PythonProcs $pyProcs -MustContain $svc.MustContain

                # Respect THERMAL_PAUSED for pauseable CPU-polling runners (do NOT fight/re-spawn)
                if ($thermalPaused -and ($PauseableServices -contains $key)) {
                    $pausedList += $key
                    if ($null -ne $existingPid) {
                        try {
                            Stop-Process -Id $existingPid -Force -ErrorAction SilentlyContinue
                            Write-WatchdogLog "Thermal pause stopped $key (PID $existingPid) to protect laptop" "WARN"
                        } catch {}
                    }
                    $serviceMap[$key] = [ordered]@{
                        running = $false
                        pid     = $null
                        state   = "THERMAL_PAUSED"
                    }
                    continue
                }

                if ($null -ne $existingPid) {
                    $serviceMap[$key] = [ordered]@{
                        running = $true
                        pid     = $existingPid
                        state   = "RUNNING"
                    }
                    continue
                }

                # Missing process — check dependencies before spawning
                if ($svc.RequiresNet -and (-not $netOnline)) {
                    $serviceMap[$key] = [ordered]@{
                        running = $false
                        pid     = $null
                        state   = "WAITING_NETWORK"
                    }
                    continue
                }
                if ($svc.RequiresMt5 -and (-not $mt5Up)) {
                    $serviceMap[$key] = [ordered]@{
                        running = $false
                        pid     = $null
                        state   = "WAITING_MT5"
                    }
                    continue
                }

                $startedPid = Start-ManagedPython -ServiceName $key -ArgList $svc.Args
                $lastEvent = "Auto-recovered $key (PID $startedPid)"
                $serviceMap[$key] = [ordered]@{
                    running = ($null -ne $startedPid)
                    pid     = $startedPid
                    state   = if ($null -ne $startedPid) { "STARTED" } else { "START_FAILED" }
                }
                Start-Sleep -Milliseconds 1200
                $pyProcs = Get-PythonProcesses
            }

            $thermalInfo = [ordered]@{
                status          = $thermalStatus
                thermal_paused  = $thermalPaused
                temp_c          = $tempC
                sensor_source   = $tel.sensor_source
                simulated       = $tel.simulated
                cpu_load_pct    = $cpuPct
                battery_pct     = $tel.battery_pct
                ac_plugged      = $tel.ac_plugged
                charging_state  = $tel.charging_state
                paused_services = $pausedList
                thresholds      = [ordered]@{
                    warm_c                  = $WarmTempC
                    pause_c                 = $PauseTempC
                    resume_c                = $ResumeTempC
                    fallback_warm_cpu_pct   = $FallbackWarmCpuPct
                    fallback_pause_cpu_pct  = $FallbackPauseCpuPct
                    fallback_resume_cpu_pct = $FallbackResumeCpuPct
                }
            }

            Write-WatchdogStatus -NetworkOnline $netOnline -Mt5Running $mt5Up -ServiceMap $serviceMap -ThermalInfo $thermalInfo -LastEvent $lastEvent
        } catch {
            Write-WatchdogLog "Watchdog cycle error (continuing safely): $($_.Exception.Message)" "ERROR"
        }

        if ($Once) {
            break
        }
        Start-Sleep -Seconds $IntervalSeconds
    }
} finally {
    if ($mutex) {
        try { $mutex.ReleaseMutex() } catch {}
        try { $mutex.Dispose() } catch {}
    }
}
