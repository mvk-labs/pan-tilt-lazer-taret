using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Runtime.InteropServices;
using System.Windows.Forms;

[assembly: System.Reflection.AssemblyTitle("Pan-Tilt Lazer Taret — Kontrol Merkezi")]
[assembly: System.Reflection.AssemblyDescription("Acik kaynak baslatici (Python + Kontrol Merkezi)")]
[assembly: System.Reflection.AssemblyVersion("26.0.0.0")]

static class Program
{
    [DllImport("shcore.dll")]
    private static extern int SetProcessDpiAwareness(int awareness);

    [DllImport("user32.dll", SetLastError = true, CharSet = CharSet.Unicode)]
    private static extern IntPtr FindWindow(string lpClassName, string lpWindowName);

    [DllImport("user32.dll")]
    private static extern bool SetForegroundWindow(IntPtr hWnd);

    [DllImport("user32.dll")]
    private static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);

    private const int SW_RESTORE = 9;
    private const string PanelTitle = "Pan-Tilt Lazer Taret — Canlı 3D Kontrol Merkezi";

    [STAThread]
    static void Main()
    {
        try { SetProcessDpiAwareness(2); } catch { }
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);

        // Tek ornek: pencere zaten aciksa one getir
        IntPtr existing = FindWindow(null, PanelTitle);
        if (existing != IntPtr.Zero)
        {
            ShowWindow(existing, SW_RESTORE);
            SetForegroundWindow(existing);
            return;
        }

        string exeDir = AppDomain.CurrentDomain.BaseDirectory.TrimEnd(Path.DirectorySeparatorChar);
        string scriptPath = FindPanelScript(exeDir);
        if (scriptPath == null)
        {
            MessageBox.Show(
                "kontrol_paneli.py bulunamadi!\n\n" +
                "LazerTaret.exe dosyasini projenin ana klasorunde " +
                "(software\\kontrol_paneli.py ile birlikte) calistirin.",
                "Pan-Tilt Lazer Taret",
                MessageBoxButtons.OK,
                MessageBoxIcon.Error
            );
            return;
        }

        string scriptDir = Path.GetDirectoryName(scriptPath);
        string pythonExe = FindPythonExe(exeDir, scriptDir);
        if (pythonExe == null)
        {
            MessageBox.Show(
                "Bu bilgisayarda Python bulunamadi!\n\n" +
                "1) Python 3.11+ kurun (kurulumda 'Add python.exe to PATH' isaretleyin).\n" +
                "2) Proje klasorunde terminal acip su komutlari calistirin:\n" +
                "   python -m venv .venv\n" +
                "   .venv\\Scripts\\pip install -r requirements.txt\n" +
                "   .venv\\Scripts\\python scripts\\download_models.py\n" +
                "3) Ardindan LazerTaret.exe dosyasina tekrar cift tiklayin.",
                "Pan-Tilt Lazer Taret — Python Gerekli",
                MessageBoxButtons.OK,
                MessageBoxIcon.Warning
            );
            return;
        }

        using (Form splash = CreateSplash(exeDir))
        {
            splash.Show();
            Application.DoEvents();

            try
            {
                var psi = new ProcessStartInfo
                {
                    FileName = pythonExe,
                    Arguments = "\"" + scriptPath + "\"",
                    WorkingDirectory = scriptDir,
                    UseShellExecute = false,
                    CreateNoWindow = true,
                };
                psi.EnvironmentVariables["PYTHONUTF8"] = "1";
                psi.EnvironmentVariables["PYTHONIOENCODING"] = "utf-8";
                Process proc = Process.Start(psi);

                // Pencere acilana kadar veya en fazla 12 sn splash goster
                var sw = Stopwatch.StartNew();
                while (sw.ElapsedMilliseconds < 12000)
                {
                    if (proc != null && proc.HasExited)
                    {
                        splash.Close();
                        if (proc.ExitCode != 0)
                        {
                            MessageBox.Show(
                                "Kontrol Merkezi acilamadi (cikis kodu: " + proc.ExitCode + ").\n\n" +
                                "Kullanilan Python:\n" + pythonExe + "\n\n" +
                                "Detayi gormek icin klasordeki baslat.bat dosyasini calistirin.",
                                "Pan-Tilt Lazer Taret",
                                MessageBoxButtons.OK,
                                MessageBoxIcon.Error
                            );
                        }
                        return;
                    }
                    if (FindWindow(null, PanelTitle) != IntPtr.Zero)
                        break;
                    Application.DoEvents();
                    System.Threading.Thread.Sleep(80);
                }
            }
            catch (Exception ex)
            {
                splash.Close();
                MessageBox.Show(
                    "Baslatma hatasi:\n" + ex.Message,
                    "Pan-Tilt Lazer Taret",
                    MessageBoxButtons.OK,
                    MessageBoxIcon.Error
                );
            }
            finally
            {
                splash.Close();
            }
        }
    }

    private static string FindPanelScript(string exeDir)
    {
        string[] candidates = {
            Path.Combine(exeDir, "software", "kontrol_paneli.py"),
            Path.Combine(exeDir, "kontrol_paneli.py"),
        };
        foreach (string c in candidates)
        {
            if (File.Exists(c)) return c;
        }
        return null;
    }

    private static bool IsUsablePython(string path)
    {
        if (string.IsNullOrEmpty(path) || !File.Exists(path)) return false;
        // Microsoft Store bos stub dosyasini atla
        if (path.IndexOf("\\WindowsApps\\", StringComparison.OrdinalIgnoreCase) >= 0) return false;
        return true;
    }

    private static string FindPythonExe(string exeDir, string scriptDir)
    {
        string[] fixedCandidates = {
            Path.Combine(exeDir, ".venv", "Scripts", "pythonw.exe"),
            Path.Combine(exeDir, ".venv", "Scripts", "python.exe"),
            Path.Combine(scriptDir, ".venv", "Scripts", "pythonw.exe"),
            Path.Combine(scriptDir, ".venv", "Scripts", "python.exe"),
            Path.Combine(scriptDir, "tasinabilir_python", "pythonw.exe"),
            Path.Combine(scriptDir, "tasinabilir_python", "python.exe"),
            Path.Combine(exeDir, "tasinabilir_python", "pythonw.exe"),
            Path.Combine(exeDir, "tasinabilir_python", "python.exe"),
        };
        foreach (string c in fixedCandidates)
        {
            if (IsUsablePython(c)) return c;
        }

        string pathEnv = Environment.GetEnvironmentVariable("PATH") ?? "";
        string[] pathNames = { "pythonw.exe", "python.exe" };
        foreach (string name in pathNames)
        {
            foreach (string rawDir in pathEnv.Split(Path.PathSeparator))
            {
                string dir = rawDir.Trim().Trim('"');
                if (string.IsNullOrEmpty(dir)) continue;
                try
                {
                    string cand = Path.Combine(dir, name);
                    if (IsUsablePython(cand)) return cand;
                }
                catch { }
            }
        }

        // Yaygin Windows Python kurulum klasorleri
        string[] roots = {
            Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Programs", "Python"),
            Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles),
        };
        foreach (string root in roots)
        {
            if (!Directory.Exists(root)) continue;
            try
            {
                string[] dirs = Directory.GetDirectories(root, "Python*");
                Array.Sort(dirs);
                Array.Reverse(dirs);
                foreach (string d in dirs)
                {
                    string pw = Path.Combine(d, "pythonw.exe");
                    if (IsUsablePython(pw)) return pw;
                    string px = Path.Combine(d, "python.exe");
                    if (IsUsablePython(px)) return px;
                }
            }
            catch { }
        }
        return null;
    }

    private static Form CreateSplash(string exeDir)
    {
        var f = new Form
        {
            Text = "Pan-Tilt Lazer Taret",
            FormBorderStyle = FormBorderStyle.None,
            StartPosition = FormStartPosition.CenterScreen,
            BackColor = Color.FromArgb(12, 17, 26),
            Size = new Size(420, 128),
            ShowInTaskbar = false,
            TopMost = true,
        };
        string ico = Path.Combine(exeDir, "software", "lazer_taret", "assets", "taret_app.ico");
        if (!File.Exists(ico)) ico = Path.Combine(exeDir, "lazer_taret", "assets", "taret_app.ico");
        if (File.Exists(ico)) { try { f.Icon = new Icon(ico); } catch { } }

        var panel = new Panel { Dock = DockStyle.Fill, BackColor = Color.FromArgb(20, 29, 43) };
        panel.Paint += (s, e) =>
        {
            using (var pen = new Pen(Color.FromArgb(42, 59, 85), 2))
                e.Graphics.DrawRectangle(pen, 1, 1, panel.Width - 2, panel.Height - 2);
        };
        var title = new Label
        {
            Text = "PAN-TILT LAZER TARET",
            ForeColor = Color.FromArgb(241, 245, 249),
            Font = new Font("Segoe UI", 13, FontStyle.Bold),
            AutoSize = false,
            TextAlign = ContentAlignment.MiddleCenter,
            Bounds = new Rectangle(12, 24, 396, 34),
        };
        var sub = new Label
        {
            Text = "Kontrol Merkezi baslatiliyor...",
            ForeColor = Color.FromArgb(158, 178, 204),
            Font = new Font("Segoe UI", 9.5f, FontStyle.Regular),
            AutoSize = false,
            TextAlign = ContentAlignment.MiddleCenter,
            Bounds = new Rectangle(12, 66, 396, 26),
        };
        panel.Controls.Add(title);
        panel.Controls.Add(sub);
        f.Controls.Add(panel);
        return f;
    }
}
