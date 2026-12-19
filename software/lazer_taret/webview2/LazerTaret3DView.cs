using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

namespace LazerTaret3DView
{
    internal static class Native
    {
        public const int GWL_STYLE = -16;
        public const int WS_CHILD = 0x40000000;
        public const int WS_VISIBLE = 0x10000000;
        public const int WS_CLIPCHILDREN = 0x02000000;
        public const int WS_CLIPSIBLINGS = 0x04000000;
        public const int WS_POPUP = unchecked((int)0x80000000);
        public const int WS_CAPTION = 0x00C00000;
        public const int WS_THICKFRAME = 0x00040000;
        public const int WS_MINIMIZEBOX = 0x00020000;
        public const int WS_MAXIMIZEBOX = 0x00010000;
        public const int WS_SYSMENU = 0x00080000;

        public const uint SWP_NOSIZE = 0x0001;
        public const uint SWP_NOMOVE = 0x0002;
        public const uint SWP_NOZORDER = 0x0004;
        public const uint SWP_NOACTIVATE = 0x0010;
        public const uint SWP_FRAMECHANGED = 0x0020;
        public const uint SWP_SHOWWINDOW = 0x0040;

        [StructLayout(LayoutKind.Sequential)]
        public struct RECT
        {
            public int Left;
            public int Top;
            public int Right;
            public int Bottom;
        }

        [DllImport("user32.dll", SetLastError = true)]
        public static extern IntPtr SetParent(IntPtr hWndChild, IntPtr hWndNewParent);

        [DllImport("user32.dll", SetLastError = true)]
        public static extern int GetWindowLong(IntPtr hWnd, int nIndex);

        [DllImport("user32.dll", SetLastError = true)]
        public static extern int SetWindowLong(IntPtr hWnd, int nIndex, int dwNewLong);

        [DllImport("user32.dll", SetLastError = true)]
        [return: MarshalAs(UnmanagedType.Bool)]
        public static extern bool GetClientRect(IntPtr hWnd, out RECT lpRect);

        [DllImport("user32.dll", SetLastError = true)]
        [return: MarshalAs(UnmanagedType.Bool)]
        public static extern bool MoveWindow(IntPtr hWnd, int X, int Y, int nWidth, int nHeight, [MarshalAs(UnmanagedType.Bool)] bool bRepaint);

        [DllImport("user32.dll", SetLastError = true)]
        [return: MarshalAs(UnmanagedType.Bool)]
        public static extern bool SetWindowPos(IntPtr hWnd, IntPtr hWndInsertAfter, int X, int Y, int cx, int cy, uint uFlags);

        [DllImport("user32.dll")]
        [return: MarshalAs(UnmanagedType.Bool)]
        public static extern bool IsWindow(IntPtr hWnd);

        [DllImport("shcore.dll")]
        public static extern int SetProcessDpiAwareness(int awareness);

        [DllImport("user32.dll")]
        [return: MarshalAs(UnmanagedType.Bool)]
        public static extern bool SetProcessDPIAware();
    }

    internal sealed class ViewerForm : Form
    {
        private readonly string _initialUrl;
        private readonly string _customTitle;
        private readonly IntPtr _parentHwnd;
        private readonly int _parentPid;
        private readonly WebView2 _webView;
        private readonly System.Windows.Forms.Timer _syncTimer;
        private int _lastW = -1;
        private int _lastH = -1;
        private bool _coreReady = false;
        private string _pendingUrl;

        public ViewerForm(string url, string title, IntPtr parentHwnd, int parentPid, string iconPath)
        {
            _initialUrl = string.IsNullOrWhiteSpace(url) ? "about:blank" : url.Trim();
            _pendingUrl = _initialUrl;
            _customTitle = string.IsNullOrWhiteSpace(title)
                ? "Pan-Tilt Lazer Taret \u2014 3D Dijital \u0130kiz"
                : title.Trim();
            _parentHwnd = parentHwnd;
            _parentPid = parentPid;

            this.Text = _customTitle;
            this.BackColor = Color.FromArgb(15, 23, 42);
            this.DoubleBuffered = true;

            if (!string.IsNullOrEmpty(iconPath) && File.Exists(iconPath))
            {
                try { this.Icon = new Icon(iconPath); } catch { }
            }

            if (_parentHwnd != IntPtr.Zero)
            {
                this.FormBorderStyle = FormBorderStyle.None;
                this.ShowInTaskbar = false;
                this.StartPosition = FormStartPosition.Manual;
                this.Location = new Point(-32000, -32000);
                this.Size = new Size(800, 460);
            }
            else
            {
                this.StartPosition = FormStartPosition.CenterScreen;
                this.Size = new Size(1340, 820);
                this.MinimumSize = new Size(820, 520);
            }

            _webView = new WebView2
            {
                Dock = DockStyle.Fill,
                DefaultBackgroundColor = Color.FromArgb(15, 23, 42)
            };
            this.Controls.Add(_webView);

            _syncTimer = new System.Windows.Forms.Timer { Interval = 45 };
            _syncTimer.Tick += SyncTimer_Tick;

            this.Load += ViewerForm_Load;
            this.FormClosing += ViewerForm_FormClosing;
        }

        private async void ViewerForm_Load(object sender, EventArgs e)
        {
            if (_parentHwnd != IntPtr.Zero)
            {
                AttachToParent();
                _syncTimer.Start();
            }

            StartStdinListener();

            try
            {
                string userDataDir = ResolveSafeUserDataFolder();
                CoreWebView2EnvironmentOptions opts = new CoreWebView2EnvironmentOptions(
                    "--autoplay-policy=no-user-gesture-required --disable-features=msWebOOUI"
                );
                CoreWebView2Environment env = await CoreWebView2Environment.CreateAsync(null, userDataDir, opts);
                await _webView.EnsureCoreWebView2Async(env);

                CoreWebView2 core = _webView.CoreWebView2;
                core.Settings.IsStatusBarEnabled = false;
                core.Settings.AreDefaultContextMenusEnabled = false;
                core.Settings.AreDevToolsEnabled = false;
                core.Settings.AreBrowserAcceleratorKeysEnabled = false;
                core.Settings.IsZoomControlEnabled = false;
                core.Settings.AreHostObjectsAllowed = false;

                core.DocumentTitleChanged += (s2, e2) =>
                {
                    if (!this.IsDisposed)
                        this.Text = _customTitle;
                };
                core.NavigationCompleted += (s2, e2) =>
                {
                    if (!e2.IsSuccess && !this.IsDisposed && _coreReady)
                    {
                        if (e2.WebErrorStatus != CoreWebView2WebErrorStatus.OperationCanceled)
                        {
                            core.NavigateToString(BuildWaitingHtml());
                        }
                    }
                };

                _coreReady = true;
                if (!string.IsNullOrEmpty(_pendingUrl))
                {
                    core.Navigate(_pendingUrl);
                }
            }
            catch (Exception ex)
            {
                try
                {
                    Label lbl = new Label
                    {
                        Dock = DockStyle.Fill,
                        ForeColor = Color.FromArgb(248, 113, 113),
                        BackColor = Color.FromArgb(15, 23, 42),
                        Font = new Font("Segoe UI", 10f, FontStyle.Bold),
                        TextAlign = ContentAlignment.MiddleCenter,
                        Text = "3D St\u00fcdyo g\u00f6r\u00fcnt\u00fcleme motoru ba\u015flat\u0131lamad\u0131.\n" + ex.Message
                    };
                    this.Controls.Add(lbl);
                    lbl.BringToFront();
                }
                catch { }
            }
        }

        private void AttachToParent()
        {
            if (_parentHwnd == IntPtr.Zero || !Native.IsWindow(_parentHwnd))
            {
                BeginInvoke((Action)(() => Application.Exit()));
                return;
            }
            Native.SetParent(this.Handle, _parentHwnd);
            int style = Native.GetWindowLong(this.Handle, Native.GWL_STYLE);
            style = (style & ~(Native.WS_POPUP | Native.WS_CAPTION | Native.WS_THICKFRAME
                               | Native.WS_MINIMIZEBOX | Native.WS_MAXIMIZEBOX | Native.WS_SYSMENU))
                    | Native.WS_CHILD | Native.WS_CLIPCHILDREN | Native.WS_CLIPSIBLINGS;
            Native.SetWindowLong(this.Handle, Native.GWL_STYLE, style);
            Native.SetWindowPos(
                this.Handle, IntPtr.Zero, 0, 0, 0, 0,
                Native.SWP_NOMOVE | Native.SWP_NOSIZE | Native.SWP_NOZORDER | Native.SWP_FRAMECHANGED | Native.SWP_NOACTIVATE
            );
            SyncToParentRect();
        }

        private void SyncToParentRect()
        {
            if (_parentHwnd == IntPtr.Zero) return;
            if (!Native.IsWindow(_parentHwnd))
            {
                _syncTimer.Stop();
                Application.Exit();
                return;
            }
            Native.RECT rc;
            if (Native.GetClientRect(_parentHwnd, out rc))
            {
                int w = Math.Max(64, rc.Right - rc.Left);
                int h = Math.Max(64, rc.Bottom - rc.Top);
                if (w != _lastW || h != _lastH)
                {
                    _lastW = w;
                    _lastH = h;
                    Native.MoveWindow(this.Handle, 0, 0, w, h, true);
                }
            }
        }

        private void SyncTimer_Tick(object sender, EventArgs e)
        {
            if (_parentPid > 0)
            {
                try
                {
                    using (Process p = Process.GetProcessById(_parentPid))
                    {
                        if (p.HasExited)
                        {
                            _syncTimer.Stop();
                            Application.Exit();
                            return;
                        }
                    }
                }
                catch
                {
                    _syncTimer.Stop();
                    Application.Exit();
                    return;
                }
            }
            SyncToParentRect();
        }

        private void StartStdinListener()
        {
            Thread t = new Thread(() =>
            {
                try
                {
                    string line;
                    while ((line = Console.In.ReadLine()) != null)
                    {
                        string cmd = line.Trim();
                        if (cmd.Equals("QUIT", StringComparison.OrdinalIgnoreCase))
                        {
                            if (!this.IsDisposed && this.IsHandleCreated)
                            {
                                this.BeginInvoke((Action)(() => { this.Close(); }));
                            }
                            break;
                        }
                        if (cmd.StartsWith("NAV:", StringComparison.OrdinalIgnoreCase))
                        {
                            string nextUrl = cmd.Substring(4).Trim();
                            if (!string.IsNullOrEmpty(nextUrl) && !this.IsDisposed && this.IsHandleCreated)
                            {
                                this.BeginInvoke((Action)(() => NavigateTo(nextUrl)));
                            }
                        }
                    }
                }
                catch { }
            });
            t.IsBackground = true;
            t.Start();
        }

        private void NavigateTo(string nextUrl)
        {
            _pendingUrl = nextUrl;
            if (_coreReady && _webView.CoreWebView2 != null)
            {
                try { _webView.CoreWebView2.Navigate(nextUrl); } catch { }
            }
        }

        private void ViewerForm_FormClosing(object sender, FormClosingEventArgs e)
        {
            try { _syncTimer.Stop(); } catch { }
            try { _webView.Dispose(); } catch { }
        }

        private static bool IsPureAsciiSafe(string path)
        {
            if (string.IsNullOrEmpty(path) || path.IndexOf('\'') >= 0) return false;
            foreach (char c in path)
            {
                if (c > 127) return false;
            }
            return true;
        }

        private static string ResolveSafeUserDataFolder()
        {
            string[] candidates = new[]
            {
                Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "LazerTaret", "WV2Cache"),
                @"C:\Users\Public\LazerTaret_WV2",
                @"C:\ProgramData\LazerTaret_WV2"
            };
            foreach (string dir in candidates)
            {
                if (!IsPureAsciiSafe(dir)) continue;
                try
                {
                    Directory.CreateDirectory(dir);
                    return dir;
                }
                catch { }
            }
            return Path.Combine(Path.GetTempPath(), "LazerTaret_WV2");
        }

        private static string BuildWaitingHtml()
        {
            return "<!DOCTYPE html><html><head><meta charset='utf-8'></head>"
                 + "<body style='margin:0;background:#0f172a;color:#e2e8f0;font-family:Segoe UI,sans-serif;"
                 + "display:flex;align-items:center;justify-content:center;height:100vh;'>"
                 + "<div style='text-align:center'>"
                 + "<div style='font-size:18px;font-weight:700;color:#38bdf8;margin-bottom:8px'>3D Dijital \u0130kiz Bekleniyor</div>"
                 + "<div style='font-size:13px;color:#94a3b8'>3D sim\u00fclasyon motoru ba\u011flant\u0131s\u0131 haz\u0131rlan\u0131yor...</div>"
                 + "</div></body></html>";
        }
    }

    internal static class Program
    {
        [STAThread]
        private static int Main(string[] args)
        {
            try
            {
                Native.SetProcessDpiAwareness(2);
            }
            catch
            {
                try { Native.SetProcessDPIAware(); } catch { }
            }

            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);

            string url = "about:blank";
            string title = "Pan-Tilt Lazer Taret \u2014 3D Dijital \u0130kiz";
            IntPtr parentHwnd = IntPtr.Zero;
            int parentPid = 0;
            string iconPath = Path.Combine(
                AppDomain.CurrentDomain.BaseDirectory,
                "..", "assets", "taret_app.ico"
            );

            for (int i = 0; i < args.Length; i++)
            {
                string a = args[i];
                if ((a == "--url" || a == "-u") && i + 1 < args.Length)
                {
                    url = args[++i];
                }
                else if ((a == "--title" || a == "-t") && i + 1 < args.Length)
                {
                    title = args[++i];
                }
                else if ((a == "--icon" || a == "-i") && i + 1 < args.Length)
                {
                    iconPath = args[++i];
                }
                else if (a == "--parent" && i + 1 < args.Length)
                {
                    string raw = args[++i].Trim();
                    long val;
                    if (raw.StartsWith("0x", StringComparison.OrdinalIgnoreCase))
                    {
                        if (long.TryParse(raw.Substring(2), System.Globalization.NumberStyles.HexNumber, null, out val))
                            parentHwnd = new IntPtr(val);
                    }
                    else if (long.TryParse(raw, out val))
                    {
                        parentHwnd = new IntPtr(val);
                    }
                }
                else if (a == "--parent-pid" && i + 1 < args.Length)
                {
                    int.TryParse(args[++i], out parentPid);
                }
            }

            using (ViewerForm form = new ViewerForm(url, title, parentHwnd, parentPid, iconPath))
            {
                Application.Run(form);
            }
            return 0;
        }
    }
}
