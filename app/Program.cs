// Starts the program: one copy at a time, the monitor behind it, the widgets and the icon beside
// the clock.
//
//   ThisIsWarm.exe                 opens the widgets, or shows the ones that are open
//   ThisIsWarm.exe --quit          closes the widgets; the monitor goes on
//   ThisIsWarm.exe --stop-all      closes everything, and ends when it is closed: for the installer
//   ThisIsWarm.exe --ask           one question about closing a program: for the monitor
//   ThisIsWarm.exe --pictures X    draws every widget into the folder X, and shows nothing
//
// For the tests, together with any of them: --data FOLDER and --port NUMBER.
using System;
using System.IO;
using System.Reflection;
using System.Runtime.Versioning;
using System.Security.AccessControl;
using System.Security.Principal;
using System.Threading;
using System.Windows;
using System.Windows.Interop;
using System.Windows.Markup;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Threading;
using Microsoft.Win32;

[assembly: AssemblyTitle("ThisIsWarm")]
[assembly: AssemblyProduct("ThisIsWarm")]
[assembly: AssemblyDescription("Desktop widgets for heat, load, memory, fans and drives")]
[assembly: AssemblyVersion("0.1.1.0")]
[assembly: TargetFramework(".NETFramework,Version=v4.8")]

namespace ThisIsWarm
{
    static class Program
    {
        /// <summary>The mutex of the copy that runs, and the two events that it listens
        /// to.</summary>
        public const string Name = @"Local\ThisIsWarm-widgets";
        public const string QuitName = Name + "-quit";
        const string ShowName = Name + "-show";

        /// <summary>The program is closing, so a widget that closes is not a widget that the person
        /// hides.</summary>
        public static bool Leaving;

        static Tray tray;

        [STAThread]
        static int Main(string[] args)
        {
            Func<string, bool> has = name => Array.IndexOf(args, name) >= 0;
            Func<string, string> after = name =>
            {
                int i = Array.IndexOf(args, name);
                return i >= 0 && i + 1 < args.Length ? args[i + 1] : null;
            };
            string data = after("--data"), port = after("--port"), pictures = after("--pictures");
            Feed.Root = AppDomain.CurrentDomain.BaseDirectory;
            Wear.Places(data == null ? null : Path.GetFullPath(data));
            if (port != null)
                Feed.Port = int.Parse(port);

            if (has("--stop-all"))
                return Feed.StopAll();
            if (has("--ask"))
            {
                NewApplication();
                return Question.Run();
            }
            if (pictures != null)
                return Pictures.Run(NewApplication(), pictures);
            return OneAtATime(has("--quit"));
        }

        static int OneAtATime(bool quit)
        {
            bool first;
            Mutex mutex;
            try
            {
                mutex = new Mutex(true, Name, out first);
            }
            catch (UnauthorizedAccessException e)
            {
                // A copy runs as administrator, and Windows lets nobody else tell it anything.
                Log.Write("a second copy", e);
                return 0;
            }
            using (mutex)
            using (EventWaitHandle show = Signal(ShowName), end = Signal(QuitName))
            {
                if (!first)
                    (quit ? end : show).Set();
                if (!first || quit)
                    return 0;
                return Run(show, end);
            }
        }

        /// <summary>An event for other copies of this program. The installer may set it too, and it
        /// can run as an administrator of another account.</summary>
        static EventWaitHandle Signal(string name)
        {
            var security = new EventWaitHandleSecurity();
            security.AddAccessRule(new EventWaitHandleAccessRule(
                WindowsIdentity.GetCurrent().User, EventWaitHandleRights.FullControl,
                AccessControlType.Allow));
            security.AddAccessRule(new EventWaitHandleAccessRule(
                new SecurityIdentifier(WellKnownSidType.BuiltinAdministratorsSid, null),
                EventWaitHandleRights.FullControl, AccessControlType.Allow));
            EventWaitHandle signal = null;
            Log.Try("the signal " + name, () =>
            {
                bool isNew;
                signal = new EventWaitHandle(
                    false, EventResetMode.AutoReset, name, out isNew, security);
            });
            // when the name is taken, only this one does not work: other copies are not heard
            return signal ?? new EventWaitHandle(false, EventResetMode.AutoReset);
        }

        static Stream Resource(string name)
        {
            return Assembly.GetExecutingAssembly().GetManifestResourceStream(name);
        }

        public static BitmapFrame Icon { get { return BitmapFrame.Create(Resource("icon.ico")); } }

        internal static Application NewApplication()
        {
            // The graphics card is left alone, and small windows need less memory this way.
            RenderOptions.ProcessRenderMode = RenderMode.SoftwareOnly;
            var app = new Application { ShutdownMode = ShutdownMode.OnExplicitShutdown };
            app.Resources = (ResourceDictionary)XamlReader.Load(Resource("theme.xaml"));
            Wear.Read();
            return app;
        }

        static int Run(EventWaitHandle show, EventWaitHandle end)
        {
            Settings.FilePath = Path.Combine(Wear.Data, "widgets.json");
            Application app = NewApplication();
            app.DispatcherUnhandledException += (s, e) =>
            {
                Log.Write("a window", e.Exception);
                e.Handled = true;
            };
            app.SessionEnding += (s, e) => Leave(false);
            app.Startup += (s, e) =>
            {
                try
                {
                    Begin();
                    Listen(show, Panel.Open);
                    Listen(end, () => Leave(false));
                }
                catch (Exception problem)
                {
                    GiveUp(problem);
                }
            };
            return app.Run();
        }

        static void Begin()
        {
            Dispatcher ui = Application.Current.Dispatcher;
            Window host = NewHost();
            Ink.Dpi = PresentationSource.FromVisual(host).CompositionTarget.TransformToDevice.M11;
            tray = new Tray(host); // first, so that there is always a way to close the program
            Settings.Load();
            Feed.Changed += Refresh;
            Desk.Begin();
            Feed.Start(ui);
            if (Feed.HasReader && !Feed.ReaderRuns() || !Feed.MonitorRuns())
                Feed.StartMonitor();
            if (Settings.Fresh)
                Panel.Open();
            Settings.Save();
            SystemEvents.DisplaySettingsChanged += (s, e) =>
                ui.BeginInvoke(new Action(Desk.Settle), DispatcherPriority.Background);
            var turn = new DispatcherTimer(DispatcherPriority.Background)
            {
                Interval = TimeSpan.FromMilliseconds(90)
            };
            turn.Tick += (s, e) => TurnTheFans();
            turn.Start();
        }

        /// <summary>A window that nobody sees: the menu of the icon needs one, and it tells the
        /// scale of the screen.</summary>
        static Window NewHost()
        {
            var host = new Window
            {
                Width = 1,
                Height = 1,
                Left = -9999,
                Top = -9999,
                WindowStyle = WindowStyle.None,
                ShowInTaskbar = false,
                ShowActivated = false,
                AllowsTransparency = true,
                Background = Brushes.Transparent
            };
            host.Show();
            return host;
        }

        /// <summary>A program with no window and no icon would run on without anybody
        /// knowing.</summary>
        static void GiveUp(Exception problem)
        {
            Log.Write("opening the program", problem);
            Leaving = true;
            Feed.Changed -= Refresh;
            if (tray != null)
                tray.Dispose();
            MessageBox.Show(
                L.T("ThisIsWarm did not open: {0}", problem.Message) + "\n\n"
                    + L.T("The details are in the file {0}.", Log.FilePath),
                "ThisIsWarm", MessageBoxButton.OK, MessageBoxImage.Error);
            Application.Current.Shutdown(1);
        }

        /// <summary>Does this on the thread of the windows whenever another copy asks for
        /// it.</summary>
        static void Listen(EventWaitHandle signal, Action act)
        {
            Dispatcher ui = Application.Current.Dispatcher;
            new Thread(() =>
            {
                while (signal.WaitOne())
                    ui.BeginInvoke(act);
            }) { IsBackground = true }.Start();
        }

        /// <summary>New readings came in, or another theme.</summary>
        static void Refresh()
        {
            bool newLook = Wear.Read();
            bool newParts = Pc.Look(Feed.Now);
            if (newLook || newParts)
                MakeAgain();
            Desk.Refresh();
            if (Panel.Current != null)
                Panel.Current.Refresh();
            tray.Refresh();
            if (!Settings.Told && J.Text(Feed.Now, "pc", "missing") == "no_driver")
            {
                Settings.Told = true;
                Settings.Save();
                Driver.Open();
            }
        }

        static void MakeAgain()
        {
            Desk.Again();
            Panel.Again();
        }

        static void TurnTheFans()
        {
            if (!SystemParameters.ClientAreaAnimation)
                return; // the person asked Windows for less movement
            Desk.Turn();
            if (Panel.Current != null)
                Panel.Current.Turn();
        }

        /// <summary>Another language or theme. The menu or the button that asked for it is closed
        /// first.</summary>
        public static void Choose(string language, string theme)
        {
            Wear.Choose(language, theme);
            Action act = () =>
            {
                if (!Wear.Read())
                    return;
                MakeAgain();
                tray.Refresh();
            };
            Application.Current.Dispatcher.BeginInvoke(act, DispatcherPriority.Background);
        }

        public static void Leave(bool andStopTheMonitor)
        {
            Leaving = true;
            Settings.Write();
            tray.Dispose();
            if (andStopTheMonitor)
                Feed.StopMonitor();
            Application.Current.Shutdown();
        }
    }
}
