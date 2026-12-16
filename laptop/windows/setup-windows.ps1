<#
  The laptop's Windows side, for the outreach robots (laptop/README.md, steps 1 and 2).
  Run it in PowerShell AS ADMINISTRATOR (Start menu > type PowerShell > right-click > Run as administrator):

    Set-ExecutionPolicy -Scope Process Bypass -Force
    irm https://raw.githubusercontent.com/dasravik444-cpu/worldreach/laptop/laptop/windows/setup-windows.ps1 -OutFile $env:TEMP\setup-windows.ps1
    & $env:TEMP\setup-windows.ps1

  It shows each change and asks before making it. Safe to run again. What it does:
    1. Ubuntu 24.04 inside Windows (WSL2): the robots run there, as on the tablet but without Termux.
       (The first time Windows has to restart once; then run this again.)
    2. Ubuntu is never shut down for being idle (.wslconfig: vmIdleTimeout=-1).
    3. A Windows task that starts Ubuntu (and with it the robots) as soon as you sign in, and keeps it running.
    4. Plugged in, the laptop never sleeps and closing the lid does nothing (on battery nothing changes).
  It changes nothing else: no account, no password, no other setting.
#>
$ErrorActionPreference = "Stop"
$Distro = "Ubuntu-24.04"
$TaskName = "Robots - keep Ubuntu running"

function Say($t)  { Write-Host $t -ForegroundColor Green }
function Info($t) { Write-Host $t }
function Warn($t) { Write-Host $t -ForegroundColor Yellow }
function Ask($question) {
    $a = Read-Host "$question [Y/n]"
    return ($a -eq "" -or $a -match "^[yY]")
}

$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $admin) {
    Warn "Please run this in PowerShell as administrator (right-click PowerShell > Run as administrator)."
    exit 1
}
$build = [Environment]::OSVersion.Version.Build
if ($build -lt 22000) { Warn "This is not Windows 11 (build $build). WSL2 may still work; carrying on." }

# ------------------------------------------------------------------ 1. Ubuntu (WSL2)
Info ""
Say "1/4  Ubuntu inside Windows (WSL2)"
$haveWsl = $true
try { $list = (wsl.exe --list --quiet) 2>$null } catch { $haveWsl = $false }
$list = ($list | Out-String) -replace "`0", ""
if (-not $haveWsl -or $LASTEXITCODE -ne 0) {
    Info "  WSL is not installed yet."
    if (Ask "  Install WSL and $Distro now? (about 1 GB; Windows restarts once afterwards)") {
        wsl.exe --install -d $Distro
        Warn "  Restart Windows now. After the restart, Ubuntu opens and asks for a user name and password:"
        Warn "  choose them (they are only for Ubuntu), then run this script again."
        exit 0
    }
    exit 1
}
wsl.exe --update 2>$null | Out-Null
if ($list -notmatch [regex]::Escape($Distro)) {
    if (Ask "  Install $Distro? (about 1 GB)") {
        wsl.exe --install -d $Distro
        Warn "  When Ubuntu's window asks, choose a user name and password (only for Ubuntu), then run this script again."
        exit 0
    }
    exit 1
}
wsl.exe --set-default $Distro | Out-Null
Info "  $Distro is installed."
$version = (wsl.exe --list --verbose | Out-String) -replace "`0", ""
if ($version -match "$([regex]::Escape($Distro))\s+\w+\s+1") {
    if (Ask "  $Distro runs as WSL1; switch it to WSL2 (needed)?") { wsl.exe --set-version $Distro 2 }
}

# ------------------------------------------------------------------ 2. never idle
Info ""
Say "2/4  Ubuntu stays on (.wslconfig)"
$cfg = Join-Path $env:USERPROFILE ".wslconfig"
$text = ""
if (Test-Path $cfg) { $text = Get-Content $cfg -Raw }
if ($text -match "(?m)^\s*vmIdleTimeout\s*=\s*-1") {
    Info "  already set"
} elseif (Ask "  Add vmIdleTimeout=-1 to $cfg ?") {
    if ($text -match "(?m)^\s*vmIdleTimeout\s*=") {
        $text = $text -replace "(?m)^\s*vmIdleTimeout\s*=.*$", "vmIdleTimeout=-1"
    } elseif ($text -match "(?m)^\[wsl2\]") {
        $text = $text -replace "(?m)^\[wsl2\]\s*$", "[wsl2]`r`nvmIdleTimeout=-1"
    } else {
        $text = $text.TrimEnd() + "`r`n[wsl2]`r`nvmIdleTimeout=-1`r`n"
    }
    Set-Content -Path $cfg -Value $text.TrimStart() -Encoding ASCII
    Info "  written (it counts from the next start of Ubuntu)"
}

# ------------------------------------------------------------------ 3. start with Windows
Info ""
Say "3/4  Ubuntu (and the robots) start when you sign in to Windows"
$existing = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
if ($existing) {
    Info "  the task is there"
} elseif (Ask "  Create the task '$TaskName'? (it runs hidden, only for your Windows account)") {
    $user = "$env:USERDOMAIN\$env:USERNAME"
    # conhost --headless: no window. 'sleep infinity' inside Ubuntu keeps it running; the robots are its services.
    $action = New-ScheduledTaskAction -Execute "$env:WINDIR\System32\conhost.exe" `
        -Argument "--headless $env:WINDIR\System32\wsl.exe -d $Distro --exec /bin/sleep infinity"
    $trigger = New-ScheduledTaskTrigger -AtLogOn -User $user
    $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
        -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) `
        -StartWhenAvailable -MultipleInstances IgnoreNew
    $principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
    Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings `
        -Principal $principal -Description "Keeps Ubuntu (WSL) running so the outreach robots work. laptop/README.md" | Out-Null
    Start-ScheduledTask -TaskName $TaskName
    Info "  created and started"
}

# ------------------------------------------------------------------ 4. power
Info ""
Say "4/4  Plugged in: never sleep, lid does nothing"
Info "  (On battery the laptop still sleeps as before. The screen may still switch itself off: that is fine.)"
if (Ask "  Change these two power settings?") {
    powercfg /change standby-timeout-ac 0
    powercfg /change hibernate-timeout-ac 0
    powercfg /setacvalueindex SCHEME_CURRENT SUB_BUTTONS LIDACTION 0
    powercfg /setactive SCHEME_CURRENT
    Info "  done"
}

Info ""
Say "Windows is ready."
Info "Next: open Ubuntu (Start menu > Ubuntu 24.04) and paste this line there (laptop/README.md, step 3):"
Info ""
Info "  curl -fsSL https://raw.githubusercontent.com/dasravik444-cpu/worldreach/laptop/laptop/install.sh | bash"
Info ""
Warn "Two things only you can do: keep the laptop plugged in, and sign in to Windows after every restart"
Warn "(Windows updates restart it sometimes; the robots start again by themselves once you have signed in)."
