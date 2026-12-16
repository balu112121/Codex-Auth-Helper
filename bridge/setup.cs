using System;
using System.IO;
using System.Reflection;
using System.Diagnostics;
using System.Text;

class CodexCloudBridgeSetup {
    static readonly string[] Files = new string[] {
        "codex-cloud-appserver.exe",
        "codex-cloud-appserver.py",
        "codex-cloud.py",
        "codex-cloud.cmd",
        "launcher.cs",
        "requirements.txt",
        "install-bridge.bat",
        "LICENSE",
        "TUTORIAL.md"
    };

    static void Main(string[] args) {
        try { Console.OutputEncoding = Encoding.UTF8; } catch {}
        bool dryRun = false;
        foreach (string a in args) {
            if (a == "--dry-run") dryRun = true;
        }
        try {
            string target;
            if (dryRun) {
                target = Path.Combine(Path.GetTempPath(), "CodexCloudBridgeSetupTest");
            } else {
                target = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "CodexCloudBridge");
            }
            Directory.CreateDirectory(target);
            Console.WriteLine("安装目录: " + target);

            Assembly asm = Assembly.GetExecutingAssembly();
            foreach (string f in Files) {
                string resName = "bridge." + f;
                using (Stream s = asm.GetManifestResourceStream(resName)) {
                    if (s == null) {
                        Console.WriteLine("跳过缺失资源: " + f);
                        continue;
                    }
                    string dest = Path.Combine(target, f);
                    using (FileStream fs = new FileStream(dest, FileMode.Create, FileAccess.Write)) {
                        s.CopyTo(fs);
                    }
                }
            }
            Console.WriteLine("[1/3] 文件已解压");

            if (dryRun) {
                Console.WriteLine("dry-run: 跳过依赖安装和环境变量设置");
                return;
            }

            string pythonExe = FindPython();
            if (pythonExe != null) {
                Console.WriteLine("[2/3] 安装 Python 依赖 websocket-client ...");
                Run(pythonExe, "-m pip install --user websocket-client");
            } else {
                Console.WriteLine("[2/3] 未找到 python，跳过依赖安装；请先安装 Python 3.10+ 并勾选 Add python.exe to PATH，然后重新运行本安装程序。");
            }

            string bridgeExe = Path.Combine(target, "codex-cloud-appserver.exe");
            Console.WriteLine("[3/3] 设置环境变量 CODEX_CLI_PATH ...");
            Environment.SetEnvironmentVariable("CODEX_CLI_PATH", bridgeExe, EnvironmentVariableTarget.User);
            Console.WriteLine("CODEX_CLI_PATH = " + bridgeExe);
            Console.WriteLine();
            Console.WriteLine("安装完成！请完全退出并重新启动 ChatGPT 桌面应用。");
            Console.WriteLine("Chrome 插件安装与登录步骤见安装目录下的 TUTORIAL.md。");
        } catch (Exception ex) {
            Console.WriteLine("安装失败: " + ex.Message);
        }
        Console.WriteLine("按任意键退出...");
        try { Console.ReadKey(true); } catch {}
    }

    static string FindPython() {
        string path = Environment.GetEnvironmentVariable("PATH") ?? "";
        foreach (string dir in path.Split(';')) {
            if (dir.Trim().Length == 0) continue;
            try {
                string cand = Path.Combine(dir.Trim(), "python.exe");
                if (File.Exists(cand)) return cand;
            } catch {}
        }
        string pyOut = RunCapture("py", "-3 -c \"import sys; print(sys.executable)\"");
        if (!string.IsNullOrEmpty(pyOut)) {
            string[] lines = pyOut.Split(new char[] {'\r', '\n'}, StringSplitOptions.RemoveEmptyEntries);
            foreach (string l in lines) {
                string t = l.Trim();
                if (t.EndsWith("python.exe") && File.Exists(t)) return t;
            }
        }
        return null;
    }

    static void Run(string file, string args) {
        try {
            ProcessStartInfo psi = new ProcessStartInfo(file, args);
            psi.UseShellExecute = false;
            psi.CreateNoWindow = true;
            psi.RedirectStandardOutput = true;
            psi.RedirectStandardError = true;
            using (Process p = Process.Start(psi)) {
                p.WaitForExit();
            }
        } catch (Exception ex) {
            Console.WriteLine("运行失败: " + ex.Message);
        }
    }

    static string RunCapture(string file, string args) {
        try {
            ProcessStartInfo psi = new ProcessStartInfo(file, args);
            psi.UseShellExecute = false;
            psi.CreateNoWindow = true;
            psi.RedirectStandardOutput = true;
            psi.RedirectStandardError = true;
            using (Process p = Process.Start(psi)) {
                string output = p.StandardOutput.ReadToEnd();
                p.WaitForExit(5000);
                return output;
            }
        } catch {
            return "";
        }
    }
}
