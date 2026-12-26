// Compiled together with app\*.cs by test_widgets.py, which runs it on a desktop of its own, so
// that nothing is seen on the screen. Every line that it writes is one check.
//
//   check.exe PORT FOLDER ROOT    the stand-in for the monitor, a folder for the data, the program
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Text;
using System.Windows;
using System.Windows.Automation.Peers;
using System.Windows.Automation.Provider;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Threading;

namespace ThisIsWarm
{
    static class Check
    {
        /// <summary>What went wrong in a window and was not one of the checks.</summary>
        static Exception unexpected;

        [STAThread]
        static void Main(string[] args)
        {
            Console.OutputEncoding = Encoding.UTF8;
            Feed.Port = int.Parse(args[0]);
            Feed.Root = args[2];
            Wear.Data = Path.Combine(args[1], "data");
            Settings.FilePath = Path.Combine(Wear.Data, "widgets.json");
            Wear.Choose("en", "thermal");
            Application app = Program.NewApplication();
            app.DispatcherUnhandledException += (s, e) =>
            {
                unexpected = e.Exception;
                e.Handled = true;
            };
            Ink.Dpi = System.Drawing.Graphics.FromHwnd(IntPtr.Zero).DpiX / 96;
            Feed.Start(app.Dispatcher);

            Readings();
            FirstReading();
            FirstTime();
            Screens();
            Places();
            Choices();
            MissingScreen();
            Look();
            VirtualMachine();
            Closing();
            Dragging();
            BrokenWidget();
            SettingsFiles();
            Requests();
            Clock();
            ClosingQuestion();
            Measurement();
            Is(unexpected == null, "nothing else went wrong " + unexpected);
            Environment.Exit(0);
        }

        // -- helpers

        static void Is(bool ok, string what)
        {
            Console.WriteLine((ok ? "ok   " : "FAIL ") + what);
        }

        /// <summary>Lets the windows live for a while.</summary>
        static void Pump(double seconds)
        {
            var frame = new DispatcherFrame();
            var timer = new DispatcherTimer { Interval = TimeSpan.FromSeconds(seconds) };
            timer.Tick += (s, e) =>
            {
                timer.Stop();
                frame.Continue = false;
            };
            timer.Start();
            Dispatcher.PushFrame(frame);
        }

        static WidgetWindow Widget(string id)
        {
            return Desk.Open.FirstOrDefault(window => window.Face.Id == id);
        }

        static Rect Box(WidgetWindow window)
        {
            Face face = window.Face;
            return new Rect(window.Left + 1, window.Top + 1, face.W * face.Zoom - 2,
                face.H * face.Zoom - 2);
        }

        static bool Apart(IEnumerable<Rect> boxes)
        {
            List<Rect> all = boxes.ToList();
            return !all.Where((box, i) => all.Skip(i + 1).Any(box.IntersectsWith)).Any();
        }

        static bool IsAt(WidgetWindow window, double x, double y)
        {
            return Math.Abs(window.Left - x) < 1 && Math.Abs(window.Top - y) < 1;
        }

        static Rect Screen { get { return Desk.Area(new Point(10, 10)); } }

        /// <summary>From now on the stand-in refuses these requests so many times, and always with
        /// -1. The time of its reading moves by this.</summary>
        static void Prepare(Dictionary<string, object> refused, double moveMs = 0)
        {
            var body = new Dictionary<string, object>
            {
                { "refused", refused },
                { "move_ms", moveMs }
            };
            Feed.Ask("POST", "api/tool/prepare", body, 5000);
        }

        // -- the checks

        static void Readings()
        {
            Pump(2.5);
            Is(Feed.Online && Feed.Now != null, "reads the monitor");
            Is(Feed.Trail.Count > 250, "has the ten minutes before it was opened");
            Is(!Pc.Has("gpu2"), "a second card is not offered before it was seen");
            Is(Pc.Look(Feed.Now) && Pc.Has("gpu2") && Pc.Has("board"),
                "the first reading tells what this PC has");
        }

        static readonly object NowhereATemperature = J.Parse(
            "{\"pc\":{\"missing\":\"virtual\"},\"gpus\":[],"
            + "\"cpu\":{\"load_total\":{\"value\":5},\"cores\":{\"temperatures\":false,"
            + "\"rows\":[{\"core\":0,\"load\":5}]}}}");

        /// <summary>The widgets open before the program knows what this PC has.</summary>
        static void FirstReading()
        {
            string[] here = Settings.Here;
            Settings.Opacity = 0;
            Desk.Begin();
            Func<bool> isAsPlanned = () =>
            {
                Dictionary<string, Point> plan = Desk.Plan(Face.All(), Screen, Settings.Size);
                return Desk.Open.Count() == plan.Count
                    && plan.All(place => IsAt(Widget(place.Key), place.Value.X, place.Value.Y));
            };
            Is(isAsPlanned(), "opens in the places of the plan");
            Pc.Look(NowhereATemperature);
            Desk.Again();
            Is(isAsPlanned() && Settings.Size == Desk.SizeFor(Face.All(), Screen),
                "until somebody chooses, the places follow what this PC has");
            Desk.Resize(1.3);
            Desk.Again();
            Is(Settings.Size == 1.3, "and after that the choice stays");
            Settings.Here = here;
            Desk.Begin(); // as if nobody had chosen anything
            Desk.Again();
        }

        static void FirstTime()
        {
            Pump(.6);
            Is(Desk.Open.Count() == Face.All().Count && Face.All().Count == 12,
                "opens every widget the first time");
            Is(Apart(Desk.Open.Select(Box)), "no widget covers another");
            Is(Desk.Open.All(window => Screen.Contains(Box(window))),
                "all of them are inside the screen");
            foreach (double size in new[] { .85, 1.3 })
            {
                Desk.Resize(size);
                Pump(.2);
                Is(Desk.Open.All(window => Screen.Contains(Box(window))),
                    "all of them are inside the screen at size " + size);
                Is(Apart(Planned(new Rect(0, 0, 1920, 1040), size)),
                    "no widget covers another at size " + size);
            }
            Desk.Resize(1);
        }

        /// <summary>Screens without the taskbar, in units of WPF: a wide one at 175% is only 1097
        /// wide.</summary>
        static void Screens()
        {
            foreach (Rect screen in new[]
            {
                new Rect(0, 0, 1024, 728), new Rect(0, 0, 1280, 680), new Rect(0, 0, 1366, 728),
                new Rect(0, 0, 1920, 1040), new Rect(-1920, 200, 1920, 1040)
            })
            {
                double size = Desk.SizeFor(Face.All(), screen);
                List<Rect> boxes = Planned(screen, size);
                Is(boxes.All(screen.Contains) && Apart(boxes),
                    "everything fits a screen of " + screen.Width + " at size " + size);
            }
            var tiny = new Rect(0, 0, 640, 440);
            Is(Planned(tiny, Desk.SizeFor(Face.All(), tiny)).All(tiny.Contains),
                "on a tiny screen no widget is out of reach");
            Is(Desk.SizeFor(Face.All(), new Rect(0, 0, 1366, 728)) == 1,
                "the normal size is kept where it fits");
        }

        static List<Rect> Planned(Rect screen, double size)
        {
            List<Face> faces = Face.All();
            Dictionary<string, Point> plan = Desk.Plan(faces, screen, size);
            return faces.Select(face => new Rect(plan[face.Id].X + 1, plan[face.Id].Y + 1,
                face.W * size - 2, face.H * size - 2)).ToList();
        }

        static void Places()
        {
            WidgetWindow cpu = Widget("cpu"), ram = Widget("ram");
            Rect screen = Screen;
            var nearTheEdge = new Point(screen.Left + 22, screen.Top + 300);
            Is(ram.Beside(nearTheEdge, screen).X == screen.Left + 16,
                "a widget near the edge lines up with it");
            double beside = cpu.Left - ram.ActualWidth - 12;
            Is(ram.Beside(new Point(beside + 5, 900), screen).X == beside,
                "a widget lines up beside another");
            var open = new Point(screen.Left + 500, screen.Top + 255);
            Is(ram.Beside(open, screen) == open, "a widget in the open stays where it was put");
        }

        static void Choices()
        {
            Desk.Set("ram", false);
            Is(Widget("ram") == null, "a switch hides a widget");
            Settings.Of("fans").X = -9000;
            Settings.Of("cpu").X = 40;
            Settings.Of("cpu").Y = 50;
            Settings.OnTop = true;
            Settings.Write();
            Settings.Spots.Clear();
            Settings.OnTop = false;
            Settings.Load();
            Is(!Settings.Of("ram").On && Settings.Of("cpu").X == 40 && Settings.OnTop
                && Settings.Opacity == .4, "the choices are kept");
            Desk.ShowAll(false);
            Is(!Desk.Open.Any(), "hides all of them");
            Settings.Opacity = 0;
            Desk.Set("cpu", true);
            Is(IsAt(Widget("cpu"), 40, 50), "a widget comes back to its place");
        }

        static void MissingScreen()
        {
            Desk.Set("fans", true);
            Pump(.2);
            Is(Screen.Contains(Box(Widget("fans"))),
                "a widget whose screen is missing is shown on another one");
            Is(Settings.Of("fans").X == -9000, "and its own place is kept");
            Settings.Of("fans").X = 60;
            Settings.Of("fans").Y = 320;
            Desk.Settle();
            Is(IsAt(Widget("fans"), 60, 320), "it goes back there when the screen does");
            Is(IsAt(Widget("cpu"), 40, 50), "and the others stay");
        }

        static void Look()
        {
            string title = Widget("cpu").Face.Title;
            Color back = Ink.Bg;
            Wear.Choose("xx", "daylight");
            Is(Wear.Read(), "a new choice is seen");
            Desk.Again();
            Pump(.3);
            Is(Widget("cpu").Face.Title != title && Ink.Bg != back && !Ink.Dark,
                "the language and the colours change while the widgets are open");
            Is(Desk.Open.Count() == 2 && IsAt(Widget("cpu"), 40, 50),
                "every widget stays in its place");
            Is(!Wear.Read(), "nothing is read again without a change");
            Is(Wear.Themes().Count >= 5 && Wear.Languages().Count >= 2,
                "lists the themes and the languages");
            Wear.Choose("en", "no-such-theme");
            Wear.Read();
            Is(Ink.Bg == back && L.Code == "en", "a theme that is not there: the first one");
        }

        static void VirtualMachine()
        {
            object readerOff = J.Parse("{\"pc\":{\"missing\":\"reader_off\"},\"gpus\":[]}");
            string[] here = Settings.Here;
            Is(Pc.Look(NowhereATemperature) && !Pc.Has("board") && !Pc.Has("gpu")
                && !Pc.Has("chart") && !Pc.Has("fans") && Pc.Has("cpu") && Pc.Has("cores"),
                "a PC without sensors is not offered empty gauges");
            Pc.Look(readerOff);
            Is(Pc.Has("cores"), "when the sensor reader stops for a while, nothing goes away");
            Settings.Here = here;
        }

        [DllImport("user32.dll")]
        static extern IntPtr SendMessage(IntPtr window, int message, IntPtr a, IntPtr b);

        /// <summary>What Alt+F4 sends.</summary>
        static void Closing()
        {
            const int SysCommand = 0x112, Close = 0xF060;
            Desk.Set("cores", true);
            Pump(.2);
            SendMessage(Native.Handle(Widget("cores")), SysCommand, new IntPtr(Close), IntPtr.Zero);
            Pump(.3);
            Is(Widget("cores") == null && !Settings.Of("cores").On && unexpected == null,
                "Alt+F4 hides one widget " + unexpected);
            Desk.Set("cores", true);
            Pump(.2);
            Is(Widget("cores") != null, "and it can be shown again");
            Desk.Set("cores", false);
        }

        /// <summary>The button of the real mouse is up all the time, as when it was released where
        /// the widget did not see it.</summary>
        static void Dragging()
        {
            FieldInfo held = typeof(WidgetWindow).GetField(
                "held", BindingFlags.Instance | BindingFlags.NonPublic);
            WidgetWindow window = Widget("cpu");
            Action press = () => window.RaiseEvent(
                new MouseButtonEventArgs(Mouse.PrimaryDevice, 0, MouseButton.Left)
                {
                    RoutedEvent = UIElement.MouseLeftButtonDownEvent
                });
            press();
            bool wasHeld = (bool)held.GetValue(window);
            window.RaiseEvent(new MouseEventArgs(Mouse.PrimaryDevice, 0)
            {
                RoutedEvent = UIElement.MouseMoveEvent
            });
            Is(wasHeld && !(bool)held.GetValue(window), "a widget does not stick to the mouse");
            press();
            window.RaiseEvent(new MouseEventArgs(Mouse.PrimaryDevice, 0)
            {
                RoutedEvent = UIElement.LostMouseCaptureEvent
            });
            Is(!(bool)held.GetValue(window), "and lets go when another window takes the mouse");
        }

        class Broken : Face
        {
            public int Drawn;

            public Broken() : base("broken", "Broken", "", "all") { }

            protected override void Draw(DrawingContext dc)
            {
                Drawn++;
                dc.PushOpacity(.5);
                throw new InvalidOperationException("it cannot be drawn");
            }

            public override string Say(Point? at) { return ""; }
        }

        static void BrokenWidget()
        {
            var face = new Broken();
            var window = new WidgetWindow(face);
            window.Show();
            Pump(.5);
            Is(face.Drawn > 0 && face.Drawn < 5 && unexpected == null,
                "a widget that cannot be drawn does not stop the others " + unexpected);
            Is(File.ReadAllText(Log.FilePath).Contains("it cannot be drawn"), "the log says why");
            window.CloseForGood();
        }

        static void SettingsFiles()
        {
            Settings.Write();
            string good = File.ReadAllText(Settings.FilePath);
            Action<string> load = text =>
            {
                File.WriteAllText(Settings.FilePath, text);
                Settings.Fresh = true;
                Settings.Load();
            };
            load("{\"picture\":\"nonsense\"}");
            Is(Settings.Picture == null, "a picture that cannot be one is not taken");
            load("{\"picture\":\"desktop|base,gpu\"}");
            Is(Settings.Picture == "desktop|base,gpu", "a good one is");

            load("{\"size\":1.3,");
            Is(!Settings.Fresh && File.ReadAllText(Settings.FilePath + ".damaged").Contains("1.3"),
                "a damaged file is kept, and is not the first time");
            Settings.Write();
            Is(File.ReadAllText(Settings.FilePath).Contains("widgets"), "and a new one is written");

            File.WriteAllText(Settings.FilePath, good);
            Settings.Fresh = true;
            using (File.Open(Settings.FilePath, FileMode.Open, FileAccess.Read, FileShare.None))
                Settings.Load();
            Settings.Size = 2;
            Settings.Write();
            Is(!Settings.Fresh && File.ReadAllText(Settings.FilePath) == good,
                "a file that cannot be read is not written over");
            Settings.Load();
            Is(Settings.Size == 1, "and is read the next time");
            Settings.Opacity = 0;
        }

        static void Requests()
        {
            bool wentOff = false;
            Action look = () => wentOff |= !Feed.Online;
            Desk.Set("who", true);
            Desk.Set("drives", true);
            Pump(1.5);
            Is(Feed.Programs != null && Feed.Volumes != null, "asks what these widgets need");
            Feed.Changed += look;
            Prepare(new Dictionary<string, object> { { "programs", -1 } });
            Feed.Soon();
            Pump(1.5);
            Is(!wentOff && Feed.Now != null, "one request that fails does not hide the readings");
            Pump(3.5);
            Is(!wentOff && Feed.Programs == null && Feed.Volumes != null,
                "what is still missing the second time is shown as missing");
            Prepare(new Dictionary<string, object> { { "current", 1 } });
            Pump(2.5);
            Is(!wentOff, "one missed reading is not a monitor that is off");
            Prepare(new Dictionary<string, object> { { "current", 2 } });
            Pump(2.5);
            Is(wentOff, "two in a row are");
            Pump(1.5);
            Is(Feed.Online && Feed.Now != null && Feed.Trail.Count > 250, "and it comes back");
            Feed.Changed -= look;
        }

        /// <summary>The clock of the PC is set back by five minutes.</summary>
        static void Clock()
        {
            double before = Feed.Trail.Last().Ms;
            Prepare(new Dictionary<string, object>(), -300000);
            Pump(1.5);
            List<double> times = Feed.Trail.Select(moment => moment.Ms).ToList();
            Is(times.Last() == before - 300000 && times.SequenceEqual(times.OrderBy(ms => ms)),
                "the chart goes on when the clock was set back");
        }

        static Button Find(DependencyObject inside, string text)
        {
            foreach (DependencyObject part in LogicalTreeHelper.GetChildren(inside)
                .OfType<DependencyObject>())
            {
                var button = part as Button;
                if (button != null && Equals(button.Content, text))
                    return button;
                button = Find(part, text);
                if (button != null)
                    return button;
            }
            return null;
        }

        static void ClosingQuestion()
        {
            var question = new Question(J.Parse("{\"name\":\"X\",\"path\":\"C:\\\\x.exe\"}"));
            question.Show();
            Button close = Find(question, L.T("Close the program"));
            Is(!close.IsEnabled, "a click that was on its way does not count");
            Pump(1.2);
            var automation = (IInvokeProvider)new ButtonAutomationPeer(close);
            automation.Invoke();
            Pump(.2);
            Is(close.IsEnabled && question.IsVisible && question.Answer == Question.No,
                "the Windows automation interface does not say yes");
            close.RaiseEvent(new MouseButtonEventArgs(Mouse.PrimaryDevice, 0, MouseButton.Left)
            {
                RoutedEvent = UIElement.PreviewMouseLeftButtonDownEvent
            });
            automation.Invoke();
            Pump(.2);
            Is(!question.IsVisible && question.Answer == Question.Yes, "the mouse does");
        }

        static void Measurement()
        {
            Desk.Set("measure", true);
            Pump(1.6);
            Feed.Measure();
            Feed.Measure();
            Pump(1.6);
            Is(Feed.Running != null, "a press starts a measurement, and two quick ones are one");
            Feed.Measure();
            Pump(1.6);
            Is(Feed.Running == null && Feed.Problem == null, "the next press ends it");
        }
    }
}
