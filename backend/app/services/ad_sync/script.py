"""
The PowerShell script the portal generates for a company (docs/AD_SYNC.md § Скрипт). Windows PowerShell 5.1, nothing to install:
- reads users with ADSI (System.DirectoryServices — built into Windows; no RSAT / ActiveDirectory module needed), paged;
- sends ALL users (enabled or not, with objectGUID) — a full snapshot, so the portal sees who left;
- outbound HTTPS only, TLS 1.2 forced, the body as UTF-8 bytes (Hebrew survives PowerShell 5.1), the token in the Authorization header;
- the token is not in the script: «-Install -Token …» writes it to %ProgramData%\\CloudApps\\ADSync\\token.txt (SYSTEM and
  Administrators only, by SID — works on any Windows language) and registers the task «CloudApps AD Sync» as SYSTEM
  (the computer account reads the domain — no stored password); a log of the last 500 lines next to it.
"""
SCRIPT_VERSION = "1.0"

TEMPLATE = r"""<#
  CloudApps portal - Active Directory users push
  Company: __COMPANY__        Generated: __DATE__        Script version: __VERSION__

  READ-ONLY. Reads the users of this domain with ADSI (built into Windows - nothing to install) and sends them
  over outbound HTTPS (443) to the CloudApps portal. The portal never connects into this network.

  Install once, as an administrator, on a domain controller or any server joined to the domain:
      powershell -NoProfile -ExecutionPolicy Bypass -File .\cloudapps-ad-sync.ps1 -Install -Token <token from the portal>
  It then runs every __HOURS__ hour(s) as SYSTEM (Task Scheduler: "CloudApps AD Sync") and once right away.
  Run by hand:  ... -File "%ProgramData%\CloudApps\ADSync\cloudapps-ad-sync.ps1" -RunNow
  Remove:       ... -File "%ProgramData%\CloudApps\ADSync\cloudapps-ad-sync.ps1" -Uninstall
#>
param([switch]$Install, [switch]$Uninstall, [switch]$RunNow, [string]$Token)

$ErrorActionPreference = 'Stop'
$Version    = '__VERSION__'
$PortalUrl  = '__URL__/api/integrations/ad/sync'
$SearchBase = '__SEARCH_BASE__'
$EveryHours = __HOURS__
$Dir        = Join-Path $env:ProgramData 'CloudApps\ADSync'
$TokenFile  = Join-Path $Dir 'token.txt'
$LogFile    = Join-Path $Dir 'ad-sync.log'
$Self       = Join-Path $Dir 'cloudapps-ad-sync.ps1'
$TaskName   = 'CloudApps AD Sync'

function Write-Log([string]$Text) {
    $line = '{0:yyyy-MM-dd HH:mm:ss}  {1}' -f (Get-Date), $Text
    Write-Output $line
    try {
        $old = @()
        if (Test-Path $LogFile) { $old = @(Get-Content $LogFile -Tail 499) }
        Set-Content -Path $LogFile -Value ($old + $line) -Encoding UTF8
    } catch { }
}

function Get-Value($Props, [string]$Name) {
    if ($Props[$Name] -and $Props[$Name].Count -gt 0) { return [string]$Props[$Name][0] }
    return $null
}

if ($Uninstall) {
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction SilentlyContinue
    Remove-Item -Path $Dir -Recurse -Force -ErrorAction SilentlyContinue
    Write-Output 'CloudApps AD Sync removed.'
    return
}

if ($Install) {
    if (-not $Token) { throw 'The token is required: -Install -Token <token from the portal>' }
    New-Item -ItemType Directory -Force -Path $Dir | Out-Null
    if ($PSCommandPath -ne $Self) { Copy-Item -Path $PSCommandPath -Destination $Self -Force }
    Set-Content -Path $TokenFile -Value $Token.Trim() -Encoding ASCII
    # SYSTEM (S-1-5-18) and local Administrators (S-1-5-32-544) only - by SID, so any Windows language works
    & icacls.exe $Dir /inheritance:r /grant:r '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-544:(OI)(CI)F' | Out-Null
    $action    = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$Self`" -RunNow"
    $trigger   = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(5) -RepetitionInterval (New-TimeSpan -Hours $EveryHours) -RepetitionDuration (New-TimeSpan -Days 3650)
    $principal = New-ScheduledTaskPrincipal -UserId 'S-1-5-18' -LogonType ServiceAccount -RunLevel Highest
    $settings  = New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Minutes 30) -MultipleInstances IgnoreNew
    Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force | Out-Null
    Write-Log "Installed: task '$TaskName' every $EveryHours hour(s) as SYSTEM. First push now."
    $RunNow = $true
}

if (-not $RunNow) {
    Write-Output 'Use: -Install -Token <token>   |   -RunNow   |   -Uninstall'
    return
}

try {
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
    if ($Token) { $tok = $Token.Trim() } else { $tok = (Get-Content -Path $TokenFile -Raw).Trim() }

    if ($SearchBase) { $root = New-Object System.DirectoryServices.DirectoryEntry("LDAP://$SearchBase") }
    else { $root = New-Object System.DirectoryServices.DirectoryEntry }
    $ds = New-Object System.DirectoryServices.DirectorySearcher($root)
    $ds.Filter = '(&(objectCategory=person)(objectClass=user))'
    $ds.PageSize = 500
    $names = 'objectGUID','sAMAccountName','userPrincipalName','displayName','givenName','sn','mail','mobile','telephoneNumber',
             'title','department','company','physicalDeliveryOfficeName','l','employeeID','manager','userAccountControl',
             'whenChanged','lastLogonTimestamp','distinguishedName'
    foreach ($n in $names) { [void]$ds.PropertiesToLoad.Add($n) }

    $users = New-Object System.Collections.Generic.List[object]
    $found = $ds.FindAll()
    foreach ($r in $found) {
        $p = $r.Properties
        if (-not $p['objectguid'] -or $p['objectguid'].Count -eq 0) { continue }
        $uac = 0
        if ($p['useraccountcontrol'].Count -gt 0) { $uac = [int]$p['useraccountcontrol'][0] }
        $manager = Get-Value $p 'manager'
        if ($manager -and $manager -match '^CN=((?:\\,|[^,])+)') { $manager = $Matches[1] -replace '\\,', ',' }
        $lastLogon = $null
        if ($p['lastlogontimestamp'].Count -gt 0) { $lastLogon = [DateTime]::FromFileTimeUtc([int64]$p['lastlogontimestamp'][0]).ToString('o') }
        $changed = $null
        if ($p['whenchanged'].Count -gt 0) { $changed = ([DateTime]$p['whenchanged'][0]).ToUniversalTime().ToString('o') }
        $users.Add([ordered]@{
            guid         = (New-Object Guid (,[byte[]]$p['objectguid'][0])).ToString()
            sam          = Get-Value $p 'samaccountname'
            upn          = Get-Value $p 'userprincipalname'
            display_name = Get-Value $p 'displayname'
            given_name   = Get-Value $p 'givenname'
            surname      = Get-Value $p 'sn'
            mail         = Get-Value $p 'mail'
            mobile       = Get-Value $p 'mobile'
            phone        = Get-Value $p 'telephonenumber'
            title        = Get-Value $p 'title'
            department   = Get-Value $p 'department'
            company      = Get-Value $p 'company'
            office       = Get-Value $p 'physicaldeliveryofficename'
            city         = Get-Value $p 'l'
            employee_id  = Get-Value $p 'employeeid'
            manager      = $manager
            dn           = Get-Value $p 'distinguishedname'
            enabled      = (($uac -band 2) -eq 0)
            when_changed = $changed
            last_logon   = $lastLogon
        })
    }
    $found.Dispose()

    try { $domain = [System.DirectoryServices.ActiveDirectory.Domain]::GetComputerDomain().Name } catch { $domain = $env:USERDNSDOMAIN }
    $body = [ordered]@{ version = $Version; host = $env:COMPUTERNAME; domain = $domain; search_base = $SearchBase; full = $true; users = $users.ToArray() }
    $json = ConvertTo-Json -InputObject $body -Depth 4 -Compress
    $bytes = [System.Text.Encoding]::UTF8.GetBytes($json)
    $res = Invoke-RestMethod -Uri $PortalUrl -Method Post -Body $bytes -ContentType 'application/json; charset=utf-8' `
                             -Headers @{ Authorization = "Bearer $tok" } -TimeoutSec 180 -UseBasicParsing
    Write-Log ("OK: {0} users sent from {1} ({2}); portal: {3}" -f $users.Count, $env:COMPUTERNAME, $domain, ($res | ConvertTo-Json -Compress -Depth 3))
} catch {
    $msg = $_.Exception.Message
    if ($_.ErrorDetails -and $_.ErrorDetails.Message) { $msg = "$msg - $($_.ErrorDetails.Message)" }
    Write-Log "ERROR: $msg"
    exit 1
}
"""


def render(company_name: str, portal_url: str, opts: dict, generated: str) -> str:
    safe = (company_name or "").replace("#>", "").replace("\r", " ").replace("\n", " ")[:120]
    out = (TEMPLATE.replace("__COMPANY__", safe).replace("__DATE__", generated).replace("__VERSION__", SCRIPT_VERSION)
           .replace("__URL__", portal_url.rstrip("/").replace("'", "")).replace("__SEARCH_BASE__", opts["search_base"])
           .replace("__HOURS__", str(int(opts["interval_hours"]))))
    return out.replace("\n", "\r\n")          # Windows line endings


UNINSTALL = r"""<#
  CloudApps portal - REMOVE the Active Directory users push from this server
  Company: __COMPANY__        Generated: __DATE__

  Stops and deletes the scheduled task "CloudApps AD Sync" and deletes %ProgramData%\CloudApps\ADSync
  (the script, the token file and the log). Nothing is read or sent any more. Changes nothing in Active Directory.
  Run as an administrator:
      powershell -NoProfile -ExecutionPolicy Bypass -File .\cloudapps-ad-remove.ps1
#>
$ErrorActionPreference = 'Continue'
$TaskName = 'CloudApps AD Sync'
$Dir      = Join-Path $env:ProgramData 'CloudApps\ADSync'
$Parent   = Join-Path $env:ProgramData 'CloudApps'

$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $admin) { Write-Output 'Run this script as an administrator (PowerShell -> Run as administrator).'; exit 1 }

$task = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
if ($task) {
    Stop-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
    Write-Output "Scheduled task '$TaskName' removed."
} else {
    Write-Output "Scheduled task '$TaskName' was not found."
}

# a run still in progress holds the files for a moment
Get-CimInstance Win32_Process -Filter "Name = 'powershell.exe'" -ErrorAction SilentlyContinue |
    Where-Object { $_.CommandLine -like '*cloudapps-ad-sync.ps1*' } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }

if (Test-Path $Dir) {
    # the folder is SYSTEM / Administrators only: give it back to Administrators, then delete
    & takeown.exe /F $Dir /R /A /D Y 2>$null | Out-Null
    & icacls.exe $Dir /grant '*S-1-5-32-544:(OI)(CI)F' /T /C 2>$null | Out-Null
    Remove-Item -Path $Dir -Recurse -Force -ErrorAction SilentlyContinue
}
if ((Test-Path $Parent) -and -not (Get-ChildItem -Path $Parent -Force -ErrorAction SilentlyContinue)) {
    Remove-Item -Path $Parent -Force -ErrorAction SilentlyContinue
}

$left = @()
if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) { $left += "task '$TaskName'" }
if (Test-Path $Dir) { $left += $Dir }
if ($left.Count) { Write-Output ('NOT fully removed: ' + ($left -join ', ')); exit 1 }
Write-Output 'Done: CloudApps AD Sync is fully removed from this server.'
"""


def render_uninstall(company_name: str, generated: str) -> str:
    safe = (company_name or "").replace("#>", "").replace("\r", " ").replace("\n", " ")[:120]
    return UNINSTALL.replace("__COMPANY__", safe).replace("__DATE__", generated).replace("\n", "\r\n")
