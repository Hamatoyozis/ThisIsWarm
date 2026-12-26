# Facts about this Windows that are only available through PowerShell, as JSON.
# It reads only, needs no administrator, and changes nothing. A part that Windows does not answer
# becomes an error in its own place, and the others are still there.
param([ValidateSet('security', 'usage', 'startup')][string]$What = 'security')

$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = New-Object Text.UTF8Encoding $false
$answer = [ordered]@{}

function Get-Part([string]$Name, [scriptblock]$Block) {
    try { $script:answer[$Name] = & $Block }
    catch { $script:answer[$Name] = @{ error = "$($_.Exception.Message)".Trim() } }
}

# The same text on every PC: some countries set Windows to a calendar with other years.
function Format-Day([datetime]$Date) {
    $Date.ToString('yyyy-MM-dd', [Globalization.CultureInfo]::InvariantCulture)
}

function Get-Security {
    Get-Part 'defender' {
        $about = @{
            Namespace = 'root/Microsoft/Windows/Defender'
            ClassName = 'MSFT_MpComputerStatus'
        }
        $defender = Get-CimInstance @about
        [ordered]@{
            on = $defender.AntivirusEnabled
            realtime = $defender.RealTimeProtectionEnabled
            tamper = $defender.IsTamperProtected
            mode = $defender.AMRunningMode
            signature_age_days = $defender.AntivirusSignatureAge
            quick_scan_age_days = $defender.QuickScanAge
            full_scan_age_days = $defender.FullScanAge
        }
    }
    Get-Part 'antivirus' {
        $products = Get-CimInstance -Namespace root/SecurityCenter2 -ClassName AntiVirusProduct
        @($products | ForEach-Object { $_.displayName })
    }
    Get-Part 'updates' {
        $last = Get-CimInstance Win32_QuickFixEngineering | Where-Object InstalledOn |
            Sort-Object InstalledOn -Descending | Select-Object -First 1
        if ($last) { @{ last = $last.HotFixID; last_on = Format-Day $last.InstalledOn } }
        else { @{ last = $null; last_on = $null } }
    }
    Get-Part 'disks' {
        $about = @{
            Namespace = 'root/Microsoft/Windows/Storage'
            ClassName = 'MSFT_PhysicalDisk'
        }
        @(Get-CimInstance @about | ForEach-Object {
            @{
                index = [int]$_.DeviceId
                name = "$($_.FriendlyName)".Trim()
                health = [int]$_.HealthStatus
            }
        })
    }
}

# A task that runs when Windows or a person starts, or nothing for any other task.
function Read-Task($Task) {
    $atBoot, $atSignIn = 8, 9
    $about = $Task.Definition
    $when = @($about.Triggers | Where-Object Enabled | ForEach-Object { [int]$_.Type })
    if ($when -notcontains $atBoot -and $when -notcontains $atSignIn) { return }
    $program = $about.Actions | Where-Object Type -eq 0 | Select-Object -First 1
    [ordered]@{
        path = $Task.Path
        enabled = $Task.Enabled
        running = $Task.State -eq 4
        boot = $when -contains $atBoot
        user = $about.Principal.UserId
        highest = $about.Principal.RunLevel -eq 1
        file = $(if ($program) { $program.Path })
        arguments = $(if ($program) { $program.Arguments })
    }
}

# The tasks of this folder, and of the folders in it. A task that is damaged hides no other.
function Read-Tasks($Folder) {
    foreach ($task in $Folder.GetTasks(1)) {
        try { Read-Task $task }
        catch { continue }
    }
    foreach ($inside in $Folder.GetFolders(0)) { Read-Tasks $inside }
}

function Get-Startup {
    Get-Part 'tasks' {
        $service = New-Object -ComObject Schedule.Service
        $service.Connect()
        , @(Read-Tasks $service.GetFolder('\'))
    }
    Get-Part 'links' {
        $shell = New-Object -ComObject WScript.Shell
        $links = foreach ($place in 'Startup', 'CommonStartup') {
            $folder = [Environment]::GetFolderPath($place)
            if (-not $folder) { continue }
            foreach ($file in Get-ChildItem -LiteralPath $folder -File -Force) {
                if ($file.Name -eq 'desktop.ini') { continue }
                $target = $file.FullName
                if ($file.Extension -eq '.lnk') {
                    $target = $shell.CreateShortcut($target).TargetPath
                }
                @{ file = $file.Name; all = $place -eq 'CommonStartup'; target = $target }
            }
        }
        , @($links | Where-Object { $_ })
    }
}

function Get-Usage {
    Get-Part 'usage' {
        Add-Type -AssemblyName System.Runtime.WindowsRuntime
        # naming one type of this part of Windows in the long form makes all of them known
        $part = 'Windows.Networking.Connectivity'
        $network = [type]"$part.NetworkInformation, $part, ContentType=WindowsRuntime"
        $asTask = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
            $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
            $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
        } | Select-Object -First 1

        # The list that an operation of Windows brings, when it is ready.
        function Wait-List($Operation, [type]$Kind) {
            $list = [Collections.Generic.IReadOnlyList`1].MakeGenericType($Kind)
            $task = $asTask.MakeGenericMethod($list).Invoke($null, @($Operation))
            if (-not $task.Wait(20000)) { throw 'Windows did not answer in time' }
            $task.Result
        }
        function Add-Bytes([hashtable]$Table, [string]$Key, $Row) {
            if (-not $Table[$Key]) { $Table[$Key] = @([long]0, [long]0) }
            $Table[$Key][0] += [long]$Row.BytesReceived
            $Table[$Key][1] += [long]$Row.BytesSent
        }

        $any = New-Object Windows.Networking.Connectivity.NetworkUsageStates
        [DateTimeOffset]$now = Get-Date
        [DateTimeOffset]$first = (Get-Date).Date.AddDays(-29)
        [DateTimeOffset]$weekAgo = $now.AddDays(-7)
        $days, $programs, $read = @{}, @{}, 0
        foreach ($connection in $network::GetConnectionProfiles()) {
            try {
                $question = $connection.GetNetworkUsageAsync($first, $now, 'PerDay', $any)
                $list = @(Wait-List $question ([Windows.Networking.Connectivity.NetworkUsage]))
            }
            catch { continue } # a connection that Windows does not count
            $read++
            for ($i = 0; $i -lt $list.Count; $i++) {
                Add-Bytes $days (Format-Day $first.Date.AddDays($i)) $list[$i]
            }
            try {
                $question = $connection.GetAttributedNetworkUsageAsync($weekAgo, $now, $any)
                $kind = [Windows.Networking.Connectivity.AttributedNetworkUsage]
                $list = @(Wait-List $question $kind)
            }
            catch { continue }
            foreach ($row in $list) {
                $name = $row.AttributionName
                if (-not $name) { $name = ("$($row.AttributionId)" -split '\\')[-1] }
                if (-not $name) { $name = '?' }
                Add-Bytes $programs $name $row
            }
        }
        if (-not $read) { throw 'Windows gave no data use for any connection' }
        $most = $programs.GetEnumerator() |
            Sort-Object { $_.Value[0] + $_.Value[1] } -Descending | Select-Object -First 25
        @{
            connections = $read
            days = $days
            programs = @($most | ForEach-Object {
                @{ name = $_.Key; down = $_.Value[0]; up = $_.Value[1] }
            })
        }
    }
}

switch ($What) {
    'security' { Get-Security }
    'startup' { Get-Startup }
    'usage' { Get-Usage }
}
$used = (Get-Process -Id $PID).TotalProcessorTime.TotalSeconds
$answer['cpu_seconds'] = [math]::Round($used, 1)
$answer | ConvertTo-Json -Depth 6 -Compress
