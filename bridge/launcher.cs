using System;
using System.Diagnostics;
using System.IO;
using System.Text;
using System.Threading;

// codex-cloud-appserver.exe — 转发 stdio 到 python codex-cloud-appserver.py 的轻量启动器
// 编译（Windows .NET Framework 自带 csc）：
//   C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe /out:codex-cloud-appserver.exe launcher.cs
// 可选环境变量：
//   CODEX_CLOUD_PYTHON            指定 python.exe（默认从 PATH 查找 python.exe）
//   CODEX_CLOUD_APPSERVER_SCRIPT  指定 codex-cloud-appserver.py（默认同目录下）
class Program
{
    static void Pump(Stream src, Stream dst)
    {
        try
        {
            byte[] buf = new byte[65536];
            int n;
            while ((n = src.Read(buf, 0, buf.Length)) > 0)
            {
                dst.Write(buf, 0, n);
                dst.Flush();
            }
        }
        catch { }
        try { dst.Close(); } catch { }
    }

    static string Q(string a)
    {
        if (a.Length > 0 && a.IndexOfAny(new char[] { ' ', '\t', '"', '\n', '\v' }) < 0) return a;
        StringBuilder sb = new StringBuilder("\"");
        int bs = 0;
        foreach (char c in a)
        {
            if (c == '\\') { bs++; }
            else if (c == '"') { sb.Append('\\', bs * 2 + 1); sb.Append('"'); bs = 0; }
            else { if (bs > 0) { sb.Append('\\', bs); bs = 0; } sb.Append(c); }
        }
        sb.Append('\\', bs * 2);
        sb.Append('"');
        return sb.ToString();
    }

    static int Main(string[] args)
    {
        string py = Environment.GetEnvironmentVariable("CODEX_CLOUD_PYTHON");
        if (string.IsNullOrEmpty(py)) py = "python.exe";
        string script = Environment.GetEnvironmentVariable("CODEX_CLOUD_APPSERVER_SCRIPT");
        if (string.IsNullOrEmpty(script))
        {
            string exeDir = AppDomain.CurrentDomain.BaseDirectory;
            script = Path.Combine(exeDir, "codex-cloud-appserver.py");
            if (!File.Exists(script)) script = Path.Combine(Directory.GetCurrentDirectory(), "codex-cloud-appserver.py");
        }
        var sb = new StringBuilder();
        sb.Append(Q(script));
        foreach (string a in args) { sb.Append(' '); sb.Append(Q(a)); }
        var psi = new ProcessStartInfo();
        psi.FileName = py;
        psi.Arguments = sb.ToString();
        psi.UseShellExecute = false;
        psi.RedirectStandardInput = true;
        psi.RedirectStandardOutput = true;
        psi.RedirectStandardError = true;
        psi.CreateNoWindow = true;
        psi.WorkingDirectory = Path.GetDirectoryName(script);
        var p = Process.Start(psi);
        var stdin = Console.OpenStandardInput();
        var stdout = Console.OpenStandardOutput();
        var stderr = Console.OpenStandardError();
        var tIn = new Thread(delegate() { Pump(stdin, p.StandardInput.BaseStream); });
        tIn.IsBackground = true; tIn.Start();
        var tErr = new Thread(delegate() { Pump(p.StandardError.BaseStream, stderr); });
        tErr.IsBackground = true; tErr.Start();
        Pump(p.StandardOutput.BaseStream, stdout);
        p.WaitForExit();
        return p.ExitCode;
    }
}
