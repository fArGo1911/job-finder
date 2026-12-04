# Install-Helper.ps1: the talking part of Install.bat (welcome screen, where to install, "still working" messages, the summary box).
# Windows PowerShell 5.1 (on every Windows 10 and 11), plain ASCII only, so it reads the same in cmd and PowerShell at the default code page; colour only when
# the console can show it. Nothing here downloads or installs anything: Install.bat does that, after the person has said Yes.
# Borrowed ideas (patterns only, no code copied): Inno Setup's install-mode choice (PrivilegesRequiredOverridesAllowed=dialog: "only for me" or "for all
# users", the all-users choice asks for administrator rights), its welcome, folder and finish pages (jrsoftware.org/ishelp); uv's installer, which says in one
# line per step what it does and ends with one clear line; winget and the Ollama installer, which show one progress line per download.
#   -Mode welcome  -Target <file>    banner, what is needed (size and source), where to put it; writes "<scope>|<folder>" to <file>; exit 0 = Yes, 2 = No
#   -Mode beat     -Exe <exe> -ArgList <string> -Label <text>   runs the program in this window and says "still working" every 10 s; exit code = the program's
#   -Mode summary  -Folder <dir> [-Scope user|all]              the tidy box at the end
#   -Mode check    -Folder <dir>     prints the reason a folder is refused (empty when fine); exit 1 when refused
#   -Mode parts-task -Label <task>   registers the temporary Inno dependency worker for the current Windows user
param(
    [string]$Mode = "welcome", [string]$Target = "", [string]$Exe = "", [string]$ArgList = "", [string]$Label = "", [string]$Folder = "", [string]$Scope = "user", [int]$Every = 10
)
$ErrorActionPreference = "Stop"
$OutputEncoding = [Console]::OutputEncoding

function Say([string]$t, [string]$colour = "") {
    if ($colour -and -not $env:NO_COLOR -and $Host.UI.SupportsVirtualTerminal) { Write-Host $t -ForegroundColor $colour } else { Write-Host $t }
}

function Test-JfFolder([string]$p, [bool]$allUsers = $false) {
    # -> the plain reason a folder is refused, or "" when it is fine
    if (-not $p) { return "No folder was typed." }
    if ($p -notmatch '^[A-Za-z]:\\') { return "Type the whole folder name, starting with a drive letter, for example C:\Programs\Job Finder (network folders are not supported)." }
    try { $full = [IO.Path]::GetFullPath($p).TrimEnd('\') } catch { return "That is not a folder name Windows accepts." }
    if (-not (Test-Path ($full.Substring(0, 2) + '\'))) { return "That drive is not available on this PC." }
    $inside = { param($a, $b) $b = $b.TrimEnd('\'); ($a -eq $b) -or $a.StartsWith($b + '\', [StringComparison]::OrdinalIgnoreCase) }
    if ($full.Length -le 3) { return "A drive root (like C:\) is not a good place for a program: it mixes Job Finder into everything else on the drive." }
    $win = $env:SystemRoot.TrimEnd('\')
    if (& $inside $full $win) { return "The Windows folder belongs to Windows, not to programs you add." }
    foreach ($n in "OneDrive", "OneDriveConsumer", "OneDriveCommercial") {
        $o = [Environment]::GetEnvironmentVariable($n)
        if ($o -and (& $inside $full $o)) { return "OneDrive syncs this folder, and Job Finder's private environment is thousands of small files that would be uploaded again and again." }
    }
    $pf = @($env:ProgramFiles, ${env:ProgramFiles(x86)}) | Where-Object { $_ }
    if ($env:LOCALAPPDATA -and (& $inside $full (Join-Path $env:LOCALAPPDATA "JobFinder"))) { return "That is where your own data lives (CVs, searches, results). The program goes somewhere else so removing it can never touch your data." }
    if ($env:JF_HERE -and (& $inside $full $env:JF_HERE)) { return "That is inside the folder you unpacked Job Finder into: the files would be copied into themselves." }
    foreach ($f in $pf) { if (-not $allUsers -and (& $inside $full $f)) { return "A folder under Program Files needs administrator rights: choose 'For everyone on this PC' for that." } }
    return ""
}

function Show-Banner {
    Say ""
    Say '        _  ___  ___    ___ ___ _  _ ___  ___ ___' Cyan
    Say '     _ | |/ _ \| _ )  | __|_ _| \| |   \| __| _ \' Cyan
    Say '    | || | (_) | _ \  | _| | || .` | |) | _||   /' Cyan
    Say '     \__/ \___/|___/  |_| |___|_|\_|___/|___|_|_\' Cyan
    Say '     -------------------------------------------' Cyan
    Say '     J O B   F I N D E R   /   Windows setup'
    Say ""
}

function Test-JfRunning([string]$program) {
    try {
        $profile = "$env:JOBFINDER_PROFILE".Trim()
        $pointer = Join-Path $program 'profile.txt'
        if (-not $profile -and (Test-Path -LiteralPath $pointer -PathType Leaf)) {
            $profile = Get-Content -LiteralPath $pointer -Encoding UTF8 | ForEach-Object { $_.Trim() } | Where-Object { $_ } | Select-Object -First 1
            if ($profile -and -not [IO.Path]::IsPathRooted($profile)) { $profile = Join-Path $program $profile }
        }
        if (-not $profile -and (Test-Path -LiteralPath (Join-Path $program 'config.json') -PathType Leaf)) { $profile = $program }
        if (-not $profile) { $profile = Join-Path $env:LOCALAPPDATA 'JobFinder\profiles\default' }
        $lock = Get-Content -LiteralPath (Join-Path $profile 'state\program.lock') -Raw | ConvertFrom-Json
        $ownerPid = [int]$lock.pid
        if ($ownerPid -le 0 -or [double]$lock.started -le 0) { return $false }
        $running = Get-Process -Id $ownerPid
        if ($running.ProcessName -notmatch '^pythonw?(?:3(?:\.\d+)?)?$') { return $false }
        $started = ([DateTimeOffset]$running.StartTime).ToUnixTimeSeconds()
        if ($started -gt ([double]$lock.started + 5)) { return $false }
        $instance = Get-CimInstance -ClassName Win32_Process -Filter "ProcessId = $ownerPid"
        $owner = Invoke-CimMethod -InputObject $instance -MethodName GetOwnerSid
        $mySid = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
        return $owner.ReturnValue -eq 0 -and $owner.Sid -eq $mySid
    } catch { return $false }
}

switch ($Mode) {
    "parts-task" {
        # schtasks /create /tr caps the whole command at 261 characters. Keep the
        # app directory in the task's working-directory field, separate from the command.
        $runner = Join-Path $env:SystemRoot 'System32\wscript.exe'
        $argument = '//B //Nologo "Run-Hidden.vbs" "Install-Parts.cmd" work'
        $action = New-ScheduledTaskAction -Execute $runner -Argument $argument -WorkingDirectory $PSScriptRoot
        $identity = [Security.Principal.WindowsIdentity]::GetCurrent().Name
        $principal = New-ScheduledTaskPrincipal -UserId $identity -LogonType Interactive -RunLevel Limited
        Register-ScheduledTask -TaskName $Label -Action $action -Principal $principal -Force | Out-Null
        exit 0
    }
    "check" {
        $r = Test-JfFolder $Folder ($Scope -eq "all")
        if ($r) { Write-Output $r; exit 1 } else { exit 0 }
    }
    "welcome" {
      try {
        Show-Banner
        Say "  Job Finder includes free job search and optional premium paid search."
        Say "  This setup brings what it needs. Nothing is downloaded until you say Yes."
        Say ""
        $have = $env:JF_PYVER
        Say "  What Job Finder needs                    Size        From"
        Say "  ---------------------------------------  ----------  ---------------"
        if ($have) { Say ("  " + ("Python 3.12 ($have)").PadRight(41) + "  already on this PC") Green }
        else { Say "  Python 3.12 (the language it runs in)    about 30 MB  python.org" }
        Say "  Program parts (add-ons it uses)          about 200 MB pypi.org"
        Say "  Job Finder includes built-in title suggestions."
        Say "  Install optional tools, such as private AI, later from inside Job Finder."
        Say ""
        if ($env:JF_OLD_HOME) { Say "  An earlier Job Finder is installed in:" Green; Say ("    {0}" -f $env:JF_OLD_HOME) Green; Say "  It will be updated there; your data is not touched." Green; Say "" }
        $default = Join-Path $env:LOCALAPPDATA "Programs\Job Finder"
        $scope = "user"; $dir = if ($env:JF_OLD_HOME) { $env:JF_OLD_HOME } else { $default }
        $interactive = -not $env:JOBFINDER_NOPAUSE -and -not $env:JF_INSTALL_DRYRUN
        if ($interactive) {
            if (-not $env:JF_OLD_HOME) {
                Say "  Where should Job Finder go?"
                Say "    1  Just for me (recommended): no administrator rights"
                Say "       $default"
                Say "    2  For everyone on this PC: Windows asks for administrator permission"
                Say ("       {0}" -f (Join-Path $env:ProgramFiles "Job Finder"))
                Say "    3  Another folder"
                while ($true) {
                    $a = "$(Read-Host '  Choose 1, 2 or 3 and press Enter (just Enter = 1)')".Trim()
                    if (-not $a -or $a -eq "1") { break }
                    if ($a -eq "2") { $scope = "all"; $dir = Join-Path $env:ProgramFiles "Job Finder"; break }
                    if ($a -eq "3") {
                        $p = "$(Read-Host '  Type the folder')".Trim().Trim('"')
                        $why = Test-JfFolder $p $false
                        if ($why) { Say "  Not that folder: $why" Yellow; continue }
                        $dir = [IO.Path]::GetFullPath($p).TrimEnd('\'); break
                    }
                }
            }
        }
        if (-not $env:JF_INSTALL_DRYRUN -and (Test-JfRunning $dir)) {
            Say "  Job Finder is open in this profile. Choose Quit in its menu before updating." Yellow
            if ($interactive) { $null = Read-Host '  Press Enter when Job Finder has closed' }
        }
        if ($interactive) {
            Say ""
            Say "  Your own data (CVs, searches, results) stays in:"
            Say "    $env:LOCALAPPDATA\JobFinder"
            Say "  Removing Job Finder never deletes it."
            $y = "$(Read-Host '  Download and install these now? Y = Yes, N = No (just Enter = No)')".Trim()
            if ($y -notmatch '^(y|yes)$') {
                Say ""
                Say "  Nothing was downloaded or installed. Job Finder will not work until set up."
                Say "  To install later, double-click Install.bat again."
                exit 2
            }
        } else {
            Say "  [setup is running without questions] Folder:"; Say ("    {0}" -f $dir)
        }
        if ($Target) {
            # the console's own code page, never with a byte-order mark: GetEncoding(65001) adds EF BB BF, which cmd then reads as part of the first word
            $cp = [Console]::OutputEncoding.CodePage
            $enc = if ($cp -eq 65001) { New-Object Text.UTF8Encoding($false) } else { [Text.Encoding]::GetEncoding($cp) }
            [IO.File]::WriteAllText($Target, ("{0}|{1}" -f $scope, $dir), $enc)
        }
        exit 0
      } catch {
        Say ""
        Say ("  The setup screen could not run ({0}). Nothing was downloaded or installed." -f $_.Exception.Message) Yellow
        exit 3
      }
    }
    "beat" {
        $sw = [Diagnostics.Stopwatch]::StartNew()
        $p = Start-Process -FilePath $Exe -ArgumentList $ArgList -NoNewWindow -PassThru
        $null = $p.Handle      # keeps the process handle so ExitCode is not null in Windows PowerShell 5.1
        while (-not $p.WaitForExit($Every * 1000)) {
            $t = $sw.Elapsed
            Say ("  ... still working on {0}: {1}:{2:00} so far" -f $Label, [int][math]::Floor($t.TotalMinutes), $t.Seconds) DarkGray
        }
        $p.WaitForExit()
        exit ([int]$p.ExitCode)
    }
    "summary" {
        $Folder = $Folder.Trim().Trim('"').TrimEnd('\', '.')
        $rows = @("Job Finder is ready.", "", "Program:  $Folder", "Your data: $env:LOCALAPPDATA\JobFinder (kept when you remove Job Finder)", "", "Open it:  the 'Job Finder' shortcut on your desktop or in the Start menu")
        $w = [math]::Max(62, ($rows | ForEach-Object { $_.Length } | Measure-Object -Maximum).Maximum)
        $bar = "  +" + ("-" * ($w + 2)) + "+"
        Say ""; Say $bar Green
        foreach ($r in $rows) { Say ("  | {0} |" -f $r.PadRight($w)) Green }
        Say $bar Green
        Say ""
        Say "  Done: Job Finder is on your desktop." Green
        exit 0
    }
}
