// Compile alongside the Add-Type C# extracted from qwen-agent.ps1.
class GuardTests {
    static void Check(string actual,string expected) {
        if (actual!=expected) throw new System.Exception(actual+" != "+expected);
    }
    public static void Main() {
        long m=System.TimeSpan.TicksPerMinute,now=m*100;
        Check(LocalGuard.Classify(false,0,0,true,m,m,now),"sessions");
        Check(LocalGuard.Classify(false,4,1,true,m*71,m,now),"recent");
        Check(LocalGuard.Classify(false,4,1,true,m*70,m,now),"away");
        Check(LocalGuard.Classify(false,4,1,true,m,m*92,now),"recent");
        Check(LocalGuard.Classify(false,4,1,true,0,m,now),"unknown");
        Check(LocalGuard.Classify(false,4,1,true,now+1,m,now),"unknown");
        Check(LocalGuard.Classify(true,0,1,true,0,m,now),"unlocked");
        Check(LocalGuard.Classify(true,0,0,true,0,m,now),"locked");
        Check(LocalGuard.Classify(true,0,0,true,0,now,now),"recent");
        Check(LocalGuard.Classify(true,0,-1,true,0,m,now),"unknown");
        Check(LocalGuard.Classify(true,1,0,false,0,0,now),"vacant");
        Check(LocalGuard.Combine("vacant","none"),"unknown");
        Check(LocalGuard.Combine("vacant","away"),"away");
        Check(LocalGuard.Combine("unlocked","away"),"unlocked");
        Check(LocalGuard.Combine("unknown","away"),"unknown");
        Check(LocalGuard.Combine("locked","away"),"sessions");
        Check(LocalGuard.Combine("locked","none"),"locked");
        Check(LocalGuard.Retained("none","away"),"away");
        Check(LocalGuard.Retained("away","away"),"sessions");
        Check(LocalGuard.Classify(false,4,1,true,m,0,now),"unknown");
        Check(LocalGuard.Classify(false,4,1,true,m*99,m,now,true),"away");
        Check(LocalGuard.Classify(true,0,0,true,0,m*99,now,true),"locked");
        Check(LocalGuard.Classify(false,0,1,true,m,m,now,true),"sessions");
        Check(LocalGuard.Classify(true,0,1,true,0,m,now,true),"unlocked");
        Check(LocalGuard.Classify(false,4,1,true,0,m,now,true),"unknown");
        Check(LocalGuard.SignInScreen(1,1,1,"Console","","",0,70*m,now,now),"prelogin");
        Check(LocalGuard.SignInScreen(1,1,1,"Console","","",0,71*m,now,now),"recent");
        Check(LocalGuard.SignInScreen(1,1,1,"Console","","",0,0,now,now),"unknown");
        Check(LocalGuard.SignInScreen(1,1,1,"Console","","",0,now+1,now,now),"unknown");
        Check(LocalGuard.SignInScreen(1,1,1,"Console","","",0,m,now,now+m),"unknown");
        Check(LocalGuard.SignInScreen(1,2,1,"Console","","",0,m,now,now),"unknown");
        Check(LocalGuard.SignInScreen(1,1,0,"Console","","",0,m,now,now),"unknown");
        Check(LocalGuard.SignInScreen(1,1,1,"RDP","","",0,m,now,now),"unknown");
        Check(LocalGuard.SignInScreen(1,1,1,"Console","user","",0,m,now,now),"unknown");
        Check(LocalGuard.SignInScreen(1,1,1,"Console","","domain",0,m,now,now),"unknown");
        Check(LocalGuard.SignInScreen(1,1,1,"Console","","",m,m,now,now),"unknown");
        foreach (string start in new[]{"locked","away","unlocked","sessions","unknown","recent","override","prelogin"})
        foreach (string finish in new[]{"locked","away","unlocked","sessions","unknown","recent","override","prelogin"})
        foreach (string action in new[]{"shutdownnow","shutdown","sleep","hibernate","none","guardedoff"})
        foreach (bool quiet in new[]{true,false}) {
            bool expected = start==finish && (start=="locked" || start=="away") &&
                (action=="shutdownnow" || action=="shutdown" || quiet && (action=="guardedoff" || action=="hibernate" || action=="sleep" && start=="locked"));
            if (start=="prelogin") expected=finish==start && quiet && action=="guardedoff";
            if (LocalGuard.MayExecute(action,start,finish,quiet)!=expected)
                throw new System.Exception(action+" "+start+" "+finish);
        }
        var type=typeof(LocalGuard).GetNestedType("Level1",System.Reflection.BindingFlags.NonPublic);
        if(System.Runtime.InteropServices.Marshal.OffsetOf(type,"disconnect").ToInt32()!=176) throw new System.Exception("layout");
        System.Console.WriteLine("Session cases, 768 action combinations and x64 offset passed");
    }
}
