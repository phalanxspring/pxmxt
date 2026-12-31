# Windows PowerShell 5.1, x64. No inbound Windows ports.
param([switch]$Install,[switch]$Check,[switch]$Update)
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
    [StructLayout(LayoutKind.Sequential,CharSet=CharSet.Unicode)]
    struct Level1 {
        public int id,state,flag;
        [MarshalAs(UnmanagedType.ByValTStr,SizeConst=33)] public string station;
        [MarshalAs(UnmanagedType.ByValTStr,SizeConst=21)] public string user;
        [MarshalAs(UnmanagedType.ByValTStr,SizeConst=18)] public string domain;
        public long logon,connect,disconnect,input,now;
    }
    public static string Classify(bool console,int state,int flag,bool user,long disconnected,long input,long now,bool immediate=false) {
        if (console) {
            if (state==1 && !user) return "vacant";
            if (state!=0 || !user) return "unknown";
            if (flag!=0) return flag==1 ? "unlocked" : "unknown";
            if (input<=0 || input>now) return "unknown";
            return !immediate && now-input<TimeSpan.FromMinutes(30).Ticks ? "recent" : "locked";
        }
        if (state!=4 || !user) return "sessions";
        if (disconnected<=0 || input<=0 || now<Math.Max(disconnected,input)) return "unknown";
        return !immediate && now-Math.Max(disconnected,input)<TimeSpan.FromMinutes(30).Ticks ? "recent" : "away";
    }
    public static string Combine(string local,string other) {
        if (local!="locked" && local!="vacant") return local;
        if (other=="none") return local=="locked" ? "locked" : "unknown";
        return local=="vacant" && other=="away" ? "away" : "sessions";
    }
    // Session 0 cannot use GetLastInputInfo to infer console inactivity.
    // Windows sends the initial global presence value and subsequent changes.
    internal sealed class PresenceTimer {
        public int value=-1;
        long since=-1,last=-1;
        int console=-1;
        public void Reset() { since=last=-1; console=-1; }
        public void Notify(int state) {
            value=state;
            if (value!=1 && value!=2) Reset();
        }
        public string Observe(int id,long ms) {
            if (value!=1 && value!=2) { Reset(); return value==0 ? "recent" : "unknown"; }
            if (console!=id || last<0 || ms<last || ms-last>30000) since=ms;
            console=id;
            last=ms;
            return ms-since>=1800000 ? "prelogin" : "recent";
        }
    }
    static readonly PresenceTimer presence=new PresenceTimer();
    static readonly System.Diagnostics.Stopwatch elapsed=System.Diagnostics.Stopwatch.StartNew();
    static readonly Guid globalPresence=new Guid("786E8A1D-B427-4344-9207-09E70BDCBEA9");
    [UnmanagedFunctionPointer(CallingConvention.Winapi)]
    delegate uint NotifyCallback(IntPtr context,uint kind,IntPtr data);
    static readonly NotifyCallback onPresence=Receive;
    static IntPtr registration,subscription;
    static bool registered;
    [DllImport("powrprof.dll")]
    static extern uint PowerSettingRegisterNotification(ref Guid setting,uint flags,IntPtr recipient,out IntPtr handle);
    public static bool WatchPresence() {
        if (subscription!=IntPtr.Zero) return registered;
        try {
            Guid setting=globalPresence;
            // Keep the native callback structure and delegate alive for this task's lifetime.
            subscription=Marshal.AllocHGlobal(2*IntPtr.Size);
            Marshal.WriteIntPtr(subscription,Marshal.GetFunctionPointerForDelegate(onPresence));
            Marshal.WriteIntPtr(subscription,IntPtr.Size,IntPtr.Zero);
            registered=PowerSettingRegisterNotification(ref setting,2,subscription,out registration)==0 && registration!=IntPtr.Zero;
        } catch { registered=false; }
        return registered;
    }
    internal static int DecodePresence(uint kind,IntPtr data) {
        if (kind!=0x8013 || data==IntPtr.Zero || Marshal.ReadInt32(data,16)!=4 ||
            !globalPresence.Equals((Guid)Marshal.PtrToStructure(data,typeof(Guid)))) return -1;
        int value=Marshal.ReadInt32(data,20);
        return value>=0 && value<=2 ? value : -1;
    }
    static uint Receive(IntPtr context,uint kind,IntPtr data) {
        int value=-1;
        try { value=DecodePresence(kind,data); } catch { value=-1; }
        lock(presence) { presence.Notify(value); }
        return 0;
    }
    public static void ResetPresence() { lock(presence) { presence.Reset(); } }
    // Only a connected empty console with no other interactive sessions can enter this path.
    static bool usedPresence;
    public static string ScreenEvidence="unchecked";
    public static string SignInScreen(int expected,int observed,int state,string station,string user,
                                      string domain,long logon,long input,long now,long wall) {
        ScreenEvidence="console="+(observed==expected && state==1 && String.Equals(station,"Console",StringComparison.OrdinalIgnoreCase))
            +" empty="+(user=="" && domain=="" && logon==0)+" validInput="+(input>0 && input<=now)
            +" validClock="+(now>0 && wall>0 && Math.Abs(now-wall)<=TimeSpan.FromSeconds(15).Ticks);
        if (expected<=0 || observed!=expected || state!=1 || !String.Equals(station,"Console",StringComparison.OrdinalIgnoreCase)
            || user!="" || domain!="" || logon!=0 || input<0 || input>now || now<=0 || wall<=0
            || Math.Abs(now-wall)>TimeSpan.FromSeconds(15).Ticks) return "unknown";
        if (input==0) {
            lock(presence) {
                usedPresence=registered;
                ScreenEvidence+=" zeroInput=True subscribed="+registered+" presence="+presence.value;
                return registered ? presence.Observe(expected,elapsed.ElapsedMilliseconds) : "unknown";
            }
        }
        return now-input<TimeSpan.FromMinutes(30).Ticks ? "recent" : "prelogin";
    }
    static string CheckEmpty(int id) {
        ScreenEvidence="query unavailable";
        IntPtr p;
        int n;
        if (!WTSQuerySessionInformationW(IntPtr.Zero,id,25,out p,out n)) return "unknown";
        try {
            if (p==IntPtr.Zero || n<8+Marshal.SizeOf(typeof(Level1)) || Marshal.ReadInt32(p)!=1) return "unknown";
            Level1 x=(Level1)Marshal.PtrToStructure(IntPtr.Add(p,8),typeof(Level1));
            return SignInScreen(id,x.id,x.state,x.station,x.user,x.domain,x.logon,x.input,x.now,DateTime.UtcNow.ToFileTimeUtc());
        } finally { WTSFreeMemory(p); }
    }
    public static bool MayExecute(string action,string initial,string final,bool quietWorkload) {
        if (initial=="prelogin") return final==initial && action=="guardedoff" && quietWorkload;
        if (initial!=final || (final!="locked" && final!="away")) return false;
        // A signed manual shutdown may interrupt background work. Suspend stays strict.
        return action=="shutdownnow" || action=="shutdown" || (quietWorkload &&
            (action=="guardedoff" || action=="hibernate" || (action=="sleep" && final=="locked")));
    }
    public static string Retained(string prior,string next) {
        return prior=="none" && next=="away" ? "away" : "sessions";
    }
    static string Inspect(Session s,bool console,bool immediate) {
        IntPtr p;
        int n;
        if (!console && s.state!=4) return "sessions";
        if (console && !String.Equals(Marshal.PtrToStringUni(s.name),"Console",StringComparison.OrdinalIgnoreCase)) return "unknown";
        if (console && s.state==1) {
            // A connected but empty console is common after an RDP disconnect.
            if (!WTSQuerySessionInformationW(IntPtr.Zero,s.id,5,out p,out n)) return "unknown";
            try { return p!=IntPtr.Zero && n>=2 && Marshal.ReadInt16(p)==0 ? "vacant" : "unknown"; }
            finally { WTSFreeMemory(p); }
        }
        if (!WTSQuerySessionInformationW(IntPtr.Zero,s.id,25,out p,out n)) return "unknown";
        try {
            if (n<8+Marshal.SizeOf(typeof(Level1)) || Marshal.ReadInt32(p)!=1) return "unknown";
            Level1 x=(Level1)Marshal.PtrToStructure(IntPtr.Add(p,8),typeof(Level1));
            if (x.id!=s.id || x.state!=s.state) return "unknown";
            return Classify(console,x.state,x.flag,!String.IsNullOrWhiteSpace(x.user),x.disconnect,x.input,x.now,immediate);
        } finally { WTSFreeMemory(p); }
    }
    public static string State() { return State(false); }
    public static string State(bool immediate) {
        usedPresence=false;
        ScreenEvidence="unchecked";
        string state=InspectAll(immediate);
        if ((state!="recent" && state!="prelogin") || !usedPresence) ResetPresence();
        return state;
    }
    static string InspectAll(bool immediate) {
        int console=WTSGetActiveConsoleSessionId(), n;
        IntPtr p;
        if (console<=0 || !WTSEnumerateSessionsW(IntPtr.Zero,0,1,out p,out n)) return "unknown";
        string local="unknown",other="none";
        try {
            for(int i=0;i<n;i++) {
                Session s=(Session)Marshal.PtrToStructure(IntPtr.Add(p,i*Marshal.SizeOf(typeof(Session))),typeof(Session));
                if(s.id==0 || s.state==6) continue;
                string result=Inspect(s,s.id==console,immediate);
                if(s.id==console) local=result;
                else if(result=="away") {
                    other=Retained(other,result);
                    if(other!="away") return "sessions";
                }
                else return result;
            }
        } finally { WTSFreeMemory(p); }
        if (console!=WTSGetActiveConsoleSessionId()) return "unknown";
        if (local=="vacant" && other=="none") {
            string result=CheckEmpty(console);
            return console==WTSGetActiveConsoleSessionId() ? result : "unknown";
        }
        return Combine(local,other);
    }
}
'@
function Get-SessionGuard([bool]$immediate=$false) {
    if (Test-Path "$base\keep-awake") { return 'override' }
    return [LocalGuard]::State($immediate)
}
function Test-ConnectionIdle {
    $tcp = [Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpConnections()
    $active = @($tcp | Where-Object { $_.LocalEndPoint.Port -in @(1234,3389) -and $_.State -in @('Established','SynReceived','CloseWait') })
    if ($active.Count -eq 0) { return $true }
    $script:detail='model'
    foreach ($c in $active) {
        if ($c.LocalEndPoint.Port -eq 3389) { $script:detail='rdp' }
        elseif ($c.RemoteEndPoint.Address.ToString() -in @('192.168.0.5','::ffff:192.168.0.5')) {
            $script:peer=$c.RemoteEndPoint.Port
        }
    }
    if ($active.Count -gt 1) { $script:detail='multiple' }
    return $false
}
function Get-SuspendGuard {
    $script:detail='unknown'
    if (-not (Test-ConnectionIdle)) { return 'workload' }
    $requests = @(& "$env:SystemRoot\System32\powercfg.exe" /requests)
    if ($LASTEXITCODE -ne 0) { $script:detail='powercheck'; return 'workload' }
    if (@($requests -notmatch '^(?:[A-Z]+:|None\.|\s*)$').Count) {
        $script:detail='powerrequest'
        return 'workload'
    }
    if (@($requests -match '^None\.$').Count -lt 6) { $script:detail='powerformat'; return 'workload' }
    $script:detail='cpucheck'
    $cpu = Get-CimInstance Win32_PerfFormattedData_PerfOS_Processor -Filter "Name='_Total'" -OperationTimeoutSec 5
    if ($null -eq $cpu.PercentProcessorTime) { return 'unknown' }
    $script:cpuPct=[int]$cpu.PercentProcessorTime
    if ($script:cpuPct -lt 0 -or $script:cpuPct -gt 100) { $script:cpuPct=-1; return 'unknown' }
    $script:detail='gpucheck'
    $gpu = & "$env:SystemRoot\System32\nvidia-smi.exe" --query-gpu=utilization.gpu --format=csv,noheader,nounits
    if ($LASTEXITCODE -ne 0 -or "$gpu" -notmatch '^\d+$') { return 'unknown' }
    $script:gpuPct=[int]$gpu
    if ($script:gpuPct -gt 100) { $script:gpuPct=-1; return 'unknown' }
    if ($script:cpuPct -ge 15) { $script:detail='cpu'; return 'workload' }
    if ($script:gpuPct -ge 10) { $script:detail='gpu'; return 'workload' }
    $script:detail='quiet'
    return 'ready'
}
if ($Check) {
    Write-Output "Session guard: $(Get-SessionGuard)"
    Write-Output "Sleep and hibernation workload guard: $(Get-SuspendGuard)"
    return
}
if ($Update) {
    $taskName='NasdaqQwenPower'
    $null=Get-ScheduledTask -TaskName $taskName -TaskPath '\'
    if (-not (Test-Path $target) -or -not (Test-Path $keyFile)) { throw 'Missing existing agent or key' }
    $backup="$target.$([guid]::NewGuid().ToString('N')).bak"
    $stage="$backup.new"
    Copy-Item -LiteralPath $PSCommandPath -Destination $stage
    $replaced=$false
    try {
        Stop-ScheduledTask -TaskName $taskName -TaskPath '\'
        for ($i=0; $i -lt 20; $i++) {
            if ((Get-ScheduledTask -TaskName $taskName -TaskPath '\').State -eq 'Ready') { break }
            Start-Sleep -Milliseconds 500
        }
        if ($i -eq 20) { throw 'Task did not stop' }
        [IO.File]::Replace($stage,$target,$backup)
        $replaced=$true
        Start-ScheduledTask -TaskName $taskName -TaskPath '\'
        Start-Sleep -Seconds 6
        if ((Get-ScheduledTask -TaskName $taskName -TaskPath '\').State -ne 'Running') { throw 'Task failed to run' }
    } catch {
        if ($replaced) { Copy-Item -LiteralPath $backup -Destination $target -Force }
        Start-ScheduledTask -TaskName $taskName -TaskPath '\'
        throw
    }
    Write-Output "Agent updated. Session guard: $([LocalGuard]::State())"
    return
}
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
$suspendQuiet=[Diagnostics.Stopwatch]::StartNew()
$null=[LocalGuard]::WatchPresence()
$previousEvidence=''
$previousState='initial'
$gap=[Diagnostics.Stopwatch]::StartNew()
while ($true) {
    try {
        if ($gap.Elapsed.TotalSeconds -gt 30) { [LocalGuard]::ResetPresence() }
        $sessionState=Get-SessionGuard
        if (($previousState -ne $sessionState -or $previousEvidence -ne [LocalGuard]::ScreenEvidence) -and [LocalGuard]::ScreenEvidence -ne 'unchecked') {
            try {
                $previousEvidence=[LocalGuard]::ScreenEvidence
                $note = "$([DateTime]::UtcNow.ToString('o')) $sessionState $([LocalGuard]::ScreenEvidence)"
                Set-Content -LiteralPath (Join-Path $base 'sign-in-status.txt') -Value $note -Encoding ASCII
            } catch { }
        }
        $script:peer=0
        $script:cpuPct=-1
        $script:gpuPct=-1
        $script:detail='session'
        $guard=$sessionState
        if ($sessionState -in @('locked','away','prelogin')) { $guard='ready' }
        if ($guard -ne 'ready' -or $gap.Elapsed.TotalSeconds -gt 30 -or $previousState -ne $sessionState) {
            $quiet.Restart()
            $suspendQuiet.Restart()
        }
        $previousState=$sessionState
        if ($guard -eq 'ready') {
            try { $workload=Get-SuspendGuard } catch { $workload='unknown' }
            if ($workload -ne 'ready') { $suspendQuiet.Restart() }
        }
        $gap.Restart()
        if ($guard -eq 'ready' -and $quiet.Elapsed.TotalSeconds -lt 300) { $guard='recent' }
        $instant=Get-SessionGuard $true
        if ($sessionState -eq 'prelogin') {
            if ($instant -ne 'prelogin') { $guard='unknown' }
            elseif ($guard -eq 'ready' -and $workload -eq 'ready' -and $suspendQuiet.Elapsed.TotalSeconds -ge 300) {
                $guard='strictready'
            } elseif ($guard -eq 'ready') { $guard='workload' }
        } elseif ($guard -in @('ready','recent') -and $instant -in @('locked','away')) {
            $guard='fast'+$guard
        } elseif ($guard -eq 'ready') { $guard='unknown' }
        if ($guard -eq 'fastready' -and $workload -eq 'ready' -and $suspendQuiet.Elapsed.TotalSeconds -ge 300) {
            $guard='strictready'
        }
        $nonce=[Guid]::NewGuid().ToString('N')
        $stamp=[DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
        $remaining=[int][Math]::Ceiling([Math]::Max(0.0,300.0-$suspendQuiet.Elapsed.TotalSeconds))
        $msg="$stamp $nonce v$guard $script:detail $script:cpuPct $script:gpuPct $remaining $script:peer"
        $content=[Net.Http.StringContent]::new("$msg $(Get-Tag "poll $msg")")
        $response=$client.PostAsync('http://192.168.0.5:9123/poll',$content).GetAwaiter().GetResult()
        try {
            $response.EnsureSuccessStatusCode() | Out-Null
            $reply=$response.Content.ReadAsStringAsync().GetAwaiter().GetResult()
        } finally { $response.Dispose(); $content.Dispose() }
        if ($reply -cnotmatch '^(none|sleep|hibernate|shutdown|shutdownnow|guardedoff) ([0-9a-f]{64})$') { throw 'Invalid response' }
        $action=$Matches[1]
        if ($Matches[2] -cne (Get-Tag "reply $nonce $action")) { throw 'Authentication failed' }
        if ($sessionState -eq 'prelogin' -and $action -notin @('none','guardedoff')) { throw 'Prelogin requires automatic guards' }
        if ($action -eq 'guardedoff' -and $guard -ne 'strictready') { throw 'Guard blocked' }
        if ($guard -eq 'strictready') { $guard='fastready' }
        $immediate=$action -eq 'shutdownnow'
        if ($immediate -and $guard -notin @('fastready','fastrecent')) { throw 'Guard blocked' }
        if ($action -ne 'none' -and ($immediate -or $guard -eq 'fastready')) {
            if ($immediate) { $sessionState=$instant }
            $canSuspend=$false
            if (-not $immediate -and $action -ne 'shutdown' -and $suspendQuiet.Elapsed.TotalSeconds -ge 300) {
                $canSuspend=(Get-SuspendGuard) -eq 'ready'
            }
            $quiet.Restart()
            $suspendQuiet.Restart()
            # A reconnect, unlock, override, or stale response cancels this request.
            if (-not (Test-ConnectionIdle)) { continue }
            $finalState=Get-SessionGuard $immediate
            if ($gap.Elapsed.TotalSeconds -ge 10 -or
                -not [LocalGuard]::MayExecute($action,$sessionState,$finalState,$canSuspend)) {
                Start-Sleep -Seconds 10
                continue
            }
            if ($immediate -or $action -in @('shutdown','guardedoff')) {
                & "$env:SystemRoot\System32\shutdown.exe" /s /t 0
            } else {
                if (-not [LocalGuard]::SetSuspendState([byte]($action -eq 'hibernate'),0,0)) { throw 'Suspend failed' }
            }
        }
    } catch { [LocalGuard]::ResetPresence(); $quiet.Restart(); $suspendQuiet.Restart() }
    Start-Sleep -Seconds 10
}
