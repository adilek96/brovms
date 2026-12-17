using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Threading;
using System.Windows.Forms;
using System.Reflection;
[assembly: AssemblyTitle("broVMS")]
[assembly: AssemblyCompany("broTech")]
[assembly: AssemblyProduct("broVMS")]
[assembly: AssemblyFileVersion("1.0.0.0")]
[assembly: AssemblyVersion("1.0.0.0")]

class Tray : ApplicationContext {
    const string Url="http://127.0.0.1:8787/";
    readonly NotifyIcon icon = new NotifyIcon();
    readonly Process server = new Process();
    readonly System.Windows.Forms.Timer timer = new System.Windows.Forms.Timer();
    readonly EventWaitHandle activate;
    readonly string home=AppDomain.CurrentDomain.BaseDirectory;
    readonly string data=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"broVMS");
    readonly Stopwatch elapsed=Stopwatch.StartNew();
    volatile bool ready;
    bool opened,requested,quitting;
    readonly bool check;
    public Tray(EventWaitHandle signal,bool background,bool test) {
        check=test;
        activate=signal;
        requested=!background;
        Directory.CreateDirectory(data);
        icon.Icon=Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        icon.Text="broVMS · Запуск…";
        icon.DoubleClick+=(sender,args)=>Open("live.html");
        var menu=new ContextMenuStrip();
        menu.Items.Add("Открыть broVMS",null,(s,e)=>Open("live.html"));
        menu.Items.Add("Видеоархив",null,(s,e)=>Open(""));
        menu.Items.Add("Настройки хранения",null,(s,e)=>Open("settings.html"));
        menu.Items.Add("Папка журнала",null,(s,e)=>Process.Start("explorer.exe",data));
        menu.Items.Add(new ToolStripSeparator());
        menu.Items.Add("Завершить broVMS",null,(s,e)=>CloseApp());
        icon.ContextMenuStrip=menu;
        icon.Visible=!check;
        server.StartInfo=new ProcessStartInfo(Path.Combine(home,"runtime","python.exe"),"-B server.py"){
            WorkingDirectory=home, UseShellExecute=false, CreateNoWindow=true,
            RedirectStandardInput=true,RedirectStandardOutput=true,RedirectStandardError=true
        };
        server.OutputDataReceived+=(s,e)=>{if(e.Data=="READY")ready=true;};
        server.ErrorDataReceived+=(s,e)=>{};
        server.Start();
        server.BeginOutputReadLine();
        server.BeginErrorReadLine();
        timer.Interval=300;
        timer.Tick+=Tick;
        timer.Start();
        Microsoft.Win32.SystemEvents.SessionEnding+=Ending;
    }
    void Ending(object s,Microsoft.Win32.SessionEndingEventArgs e){Shutdown();}
    void Open(string path){
        if(!ready){requested=true;return;}
        Process.Start(new ProcessStartInfo(Url+path){UseShellExecute=true});
    }
    void Tick(object sender,EventArgs args){
        if(quitting)return;
        if(check&&(server.HasExited||elapsed.Elapsed.TotalSeconds>90||ready)){
            Environment.ExitCode=(ready&&!server.HasExited)?0:1;
            Shutdown();
            return;
        }
        if(server.HasExited||(!ready&&elapsed.Elapsed.TotalSeconds>120)){
            timer.Stop();
            MessageBox.Show("Сервер broVMS не запущен. Проверьте, свободен ли порт 8787.\n\nЖурнал: "+Path.Combine(data,"server.log"),"broVMS",MessageBoxButtons.OK,MessageBoxIcon.Error);
            Shutdown();
            return;
        }
        if(activate.WaitOne(0))requested=true;
        if(ready&&!opened){
            opened=true;
            icon.Text="broVMS · Сервер работает";
        }
        if(ready&&requested){requested=false;Open("live.html");}
    }
    void CloseApp(){
        if(MessageBox.Show("Завершить broVMS? Активные записи будут остановлены.","broVMS",MessageBoxButtons.YesNo,MessageBoxIcon.Question)==DialogResult.Yes)Shutdown();
    }
    void Shutdown(){
        if(quitting)return;
        quitting=true;
        timer.Stop();
        icon.Text="broVMS · Завершение записи…";
        if(!server.HasExited){
            try{server.StandardInput.WriteLine("stop");server.StandardInput.Close();}catch(IOException){}
            if(!server.WaitForExit(30000))server.Kill();
        }
        icon.Visible=false;
        icon.Dispose();
        server.Dispose();
        ExitThread();
    }
    [STAThread]
    static void Main(string[] args){
        Application.EnableVisualStyles();
        bool first;
        using(var mutex=new Mutex(true,@"Local\broVMS.Desktop.1",out first))
        using(var signal=new EventWaitHandle(false,EventResetMode.AutoReset,@"Local\broVMS.Open.1")){
            bool check=Array.IndexOf(args,"--self-test")>=0;
            if(!first){if(check)Environment.ExitCode=2;else signal.Set();return;}
            try{Application.Run(new Tray(signal,Array.IndexOf(args,"--background")>=0,check));}
            catch(Exception ex){Environment.ExitCode=1;if(!check)MessageBox.Show(ex.Message,"broVMS",MessageBoxButtons.OK,MessageBoxIcon.Error);}
        }
    }
}
