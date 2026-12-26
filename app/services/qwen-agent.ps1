# Windows PowerShell 5.1, x64. No inbound Windows ports.
param([switch]$Install,[switch]$Check)
$ErrorActionPreference = 'Stop'
$base = Join-Path $env:ProgramFiles 'NasdaqQwenPower'
$keyFile = Join-Path $base 'pair'
$target = Join-Path $base 'agent.ps1'
if (-not [Environment]::Is64BitProcess) { throw 'Use 64-bit PowerShell.' }
if ($Install) {
    if (-not ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw 'Run from elevated Windows PowerShell.'
    }
    if (Test-Path $base) { throw "Existing installation at $base. Stop and inspect before replacing." }
    $inputKey = Read-Host 'NAS pairing key (hidden)' -AsSecureString
    $plain = [Net.NetworkCredential]::new('', $inputKey).Password.Trim()
    if ($plain -cnotmatch '^[0-9a-f]{64}$') { throw 'Invalid key format' }
    New-Item -ItemType Directory -Path $base | Out-Null
    & "$env:SystemRoot\System32\icacls.exe" $base /inheritance:r /grant:r '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-544:(OI)(CI)F' | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'ACL setup failed' }
    [IO.File]::WriteAllText($keyFile,$plain)
    $plain = $null
    Copy-Item -LiteralPath $PSCommandPath -Destination $target
    $task = New-ScheduledTaskAction -Execute "$PSHOME\powershell.exe" -Argument ('-NoProfile -NonInteractive -ExecutionPolicy RemoteSigned -File "'+$target+'"')
    $settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 5 -RestartInterval (New-TimeSpan -Minutes 1) -MultipleInstances IgnoreNew
    Register-ScheduledTask -TaskName NasdaqQwenPower -Action $task -Trigger (New-ScheduledTaskTrigger -AtStartup) -User SYSTEM -RunLevel Highest -Settings $settings | Out-Null
    Start-ScheduledTask -TaskName NasdaqQwenPower
    Write-Output 'Agent started. Check System Health for pairing. No Windows login settings changed.'
    return
}
Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class LocalGuard {
    [StructLayout(LayoutKind.Sequential)]
    struct Session { public int id; public IntPtr name; public int state; }
    [DllImport("wtsapi32.dll")] static extern bool WTSEnumerateSessionsW(IntPtr h,int r,int v,out IntPtr p,out int n);
    [DllImport("wtsapi32.dll")] static extern bool WTSQuerySessionInformationW(IntPtr h,int id,int field,out IntPtr p,out int n);
    [DllImport("wtsapi32.dll")] static extern void WTSFreeMemory(IntPtr p);
    [DllImport("kernel32.dll")] static extern int WTSGetActiveConsoleSessionId();
    [DllImport("powrprof.dll")]
    [return: MarshalAs(UnmanagedType.U1)]
    public static extern bool SetSuspendState(byte hibernate,byte force,byte disableWake);
    public static string State() {
        int console=WTSGetActiveConsoleSessionId(), n;
        IntPtr p;
        if (console<=0 || !WTSEnumerateSessionsW(IntPtr.Zero,0,1,out p,out n)) return "unknown";
        bool found=false;
        try {
            for(int i=0;i<n;i++) {
                Session s=(Session)Marshal.PtrToStructure(IntPtr.Add(p,i*Marshal.SizeOf(typeof(Session))),typeof(Session));
                if(s.id==0 || s.state==6) continue; // services and listener
                if(s.id!=console || s.state!=0 || Marshal.PtrToStringUni(s.name)!="Console") return "sessions";
                found=true;
            }
        } finally { WTSFreeMemory(p); }
        if (!found || !WTSQuerySessionInformationW(IntPtr.Zero,console,25,out p,out n)) return "unknown";
        try {
            // x64 WTSINFOEXW level 1. Verify the session identity and connection state.
            if(n<24 || Marshal.ReadInt32(p)!=1 || Marshal.ReadInt32(p,8)!=console || Marshal.ReadInt32(p,12)!=0) return "unknown";
            int flag=Marshal.ReadInt32(p,16);
            return flag==0 ? "locked" : flag==1 ? "unlocked" : "unknown";
        } finally { WTSFreeMemory(p); }
    }
}
'@
function Get-LocalGuard {
    if (Test-Path "$base\keep-awake") { return 'override' }
    $state=[LocalGuard]::State()
    if ($state -ne 'locked') { return $state }
    $requests = @(& "$env:SystemRoot\System32\powercfg.exe" /requests)
    if ($LASTEXITCODE -ne 0 -or @($requests -match '^None\.$').Count -lt 6 -or
        @($requests -notmatch '^(?:[A-Z]+:|None\.|\s*)$').Count) { return 'workload' }
    $cpu = Get-CimInstance Win32_PerfFormattedData_PerfOS_Processor -Filter "Name='_Total'" -OperationTimeoutSec 5
    if ($null -eq $cpu.PercentProcessorTime) { return 'unknown' }
    $gpu = & "$env:SystemRoot\System32\nvidia-smi.exe" --query-gpu=utilization.gpu --format=csv,noheader,nounits
    if ($LASTEXITCODE -ne 0 -or "$gpu" -notmatch '^\d+$') { return 'unknown' }
    if ([int]$cpu.PercentProcessorTime -ge 15 -or [int]$gpu -ge 10) { return 'workload' }
    return 'ready'
}
if ($Check) { Get-LocalGuard; return }
$hex=[IO.File]::ReadAllText($keyFile).Trim()
if ($hex -cnotmatch '^[a-f0-9]{64}$') { throw 'Invalid pairing' }
$key=[byte[]](0..31 | ForEach-Object { [Convert]::ToByte($hex.Substring(2*$_,2),16) })
$hmac=[Security.Cryptography.HMACSHA256]::new($key)
function Get-Tag([string]$Message) {
    [BitConverter]::ToString($hmac.ComputeHash([Text.Encoding]::ASCII.GetBytes($Message))).Replace('-','').ToLowerInvariant()
}
Add-Type -AssemblyName System.Net.Http
$handler=[Net.Http.HttpClientHandler]::new()
$handler.UseProxy=$false
$handler.AllowAutoRedirect=$false
$client=[Net.Http.HttpClient]::new($handler)
$client.Timeout=[TimeSpan]::FromSeconds(4)
$quiet=[Diagnostics.Stopwatch]::StartNew()
$gap=[Diagnostics.Stopwatch]::StartNew()
while ($true) {
    try {
        $guard='unknown'
        try { $guard=Get-LocalGuard } catch { $guard='unknown' }
        if ($guard -ne 'ready' -or $gap.Elapsed.TotalSeconds -gt 30) { $quiet.Restart() }
        $gap.Restart()
        if ($guard -eq 'ready' -and $quiet.Elapsed.TotalSeconds -lt 300) { $guard='recent' }
        $nonce=[Guid]::NewGuid().ToString('N')
        $stamp=[DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
        $msg="$stamp $nonce $guard"
        $content=[Net.Http.StringContent]::new("$msg $(Get-Tag "poll $msg")")
        $response=$client.PostAsync('http://192.168.0.5:9123/poll',$content).GetAwaiter().GetResult()
        try {
            $response.EnsureSuccessStatusCode() | Out-Null
            $reply=$response.Content.ReadAsStringAsync().GetAwaiter().GetResult()
        } finally { $response.Dispose(); $content.Dispose() }
        if ($reply -cnotmatch '^(none|sleep|hibernate|shutdown) ([0-9a-f]{64})$') { throw 'Invalid response' }
        $action=$Matches[1]
        if ($Matches[2] -cne (Get-Tag "reply $nonce $action")) { throw 'Authentication failed' }
        if ($action -ne 'none' -and $guard -eq 'ready' -and (Get-LocalGuard) -eq 'ready' -and
            $gap.Elapsed.TotalSeconds -lt 10 -and [LocalGuard]::State() -eq 'locked') {
            $quiet.Restart()
            if ($action -eq 'shutdown') {
                & "$env:SystemRoot\System32\shutdown.exe" /s /t 0
            } else {
                if (-not [LocalGuard]::SetSuspendState([byte]($action -eq 'hibernate'),0,0)) { throw 'Suspend failed' }
            }
        }
    } catch { $quiet.Restart() }
    Start-Sleep -Seconds 10
}
