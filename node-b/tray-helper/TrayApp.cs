// Shared tray helper for Collector A/B (WinForms winexe, no console)
// Build: build-tray.bat
//
// Usage:
//   collector-tray.exe <baseDir> [title] [quitName] [statusName] [logName] [showName] [startName] [stopName]
//
// Defaults (B):
//   title=SMT PnP Collector B
//   quit=.collector-b-quit
//   status=.collector-b-tray-status.txt
//   log=collector-b.log
//   show/start/stop empty
using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Windows.Forms;

internal static class Program
{
    [STAThread]
    private static void Main(string[] args)
    {
        string baseDir = args.Length > 0 ? args[0] : AppDomain.CurrentDomain.BaseDirectory;
        try { baseDir = Path.GetFullPath(baseDir); } catch { /* keep */ }

        string title = Arg(args, 1, "SMT PnP Collector B");
        string quitName = Arg(args, 2, ".collector-b-quit");
        string statusName = Arg(args, 3, ".collector-b-tray-status.txt");
        string logName = Arg(args, 4, "collector-b.log");
        string showName = Arg(args, 5, "");
        string startName = Arg(args, 6, "");
        string stopName = Arg(args, 7, "");

        string quitFlag = Path.Combine(baseDir, quitName);
        string statusFile = Path.Combine(baseDir, statusName);
        string logPath = Path.Combine(baseDir, logName);
        string showFlag = string.IsNullOrEmpty(showName) ? null : Path.Combine(baseDir, showName);
        string startFlag = string.IsNullOrEmpty(startName) ? null : Path.Combine(baseDir, startName);
        string stopFlag = string.IsNullOrEmpty(stopName) ? null : Path.Combine(baseDir, stopName);

        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);

        NotifyIcon icon = new NotifyIcon();
        icon.Icon = SystemIcons.Information;
        icon.Text = Trunc(title, 63);
        icon.Visible = true;

        ContextMenu menu = new ContextMenu();
        if (showFlag != null)
        {
            menu.MenuItems.Add("Open", delegate { Touch(showFlag); });
        }
        menu.MenuItems.Add("Open Log", delegate { OpenLog(logPath); });
        if (startFlag != null)
        {
            menu.MenuItems.Add("Start", delegate { Touch(startFlag); });
        }
        if (stopFlag != null)
        {
            menu.MenuItems.Add("Stop", delegate { Touch(stopFlag); });
        }
        menu.MenuItems.Add("Exit", delegate
        {
            Touch(quitFlag);
            icon.Visible = false;
            Application.Exit();
        });
        icon.ContextMenu = menu;

        icon.DoubleClick += delegate
        {
            if (showFlag != null) Touch(showFlag);
            else OpenLog(logPath);
        };

        Timer timer = new Timer();
        timer.Interval = 1000;
        timer.Tick += delegate
        {
            try
            {
                if (File.Exists(quitFlag))
                {
                    icon.Visible = false;
                    Application.Exit();
                    return;
                }
                if (File.Exists(statusFile))
                {
                    string t = File.ReadAllText(statusFile).Trim();
                    if (t.Length > 0) icon.Text = Trunc(t, 63);
                }
            }
            catch { /* ignore */ }
        };
        timer.Start();

        Application.ApplicationExit += delegate
        {
            try { icon.Visible = false; icon.Dispose(); } catch { /* ignore */ }
        };

        Application.Run();
    }

    private static string Arg(string[] args, int i, string fallback)
    {
        if (args.Length > i && !string.IsNullOrEmpty(args[i])) return args[i];
        return fallback;
    }

    private static string Trunc(string s, int max)
    {
        if (string.IsNullOrEmpty(s)) return s;
        return s.Length <= max ? s : s.Substring(0, max);
    }

    private static void Touch(string path)
    {
        try { File.WriteAllText(path, "1"); } catch { /* ignore */ }
    }

    private static void OpenLog(string logPath)
    {
        try
        {
            if (File.Exists(logPath))
                Process.Start("notepad.exe", "\"" + logPath + "\"");
        }
        catch { /* ignore */ }
    }
}
