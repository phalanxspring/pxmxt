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
        Check(LocalGuard.Combine("locked","away"),"away");
        Check(LocalGuard.Combine("locked","none"),"locked");
        var type=typeof(LocalGuard).GetNestedType("Level1",System.Reflection.BindingFlags.NonPublic);
        if(System.Runtime.InteropServices.Marshal.OffsetOf(type,"disconnect").ToInt32()!=176) throw new System.Exception("layout");
        System.Console.WriteLine("17 session guard cases and x64 offset passed");
    }
}
