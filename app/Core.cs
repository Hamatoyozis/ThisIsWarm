// The live readings: asks the monitor on 127.0.0.1 once a second, and starts the monitor when it
// is off.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.IO.MemoryMappedFiles;
using System.Linq;
using System.Net;
using System.Security.AccessControl;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows.Threading;

namespace ThisIsWarm
{
    /// <summary>Walks through parsed JSON; a missing part is null and never an error.</summary>
    static class J
    {
        static JavaScriptSerializer Maker()
        {
            return new JavaScriptSerializer { MaxJsonLength = int.MaxValue, RecursionLimit = 100 };
        }

        public static object Parse(string text) { return Maker().DeserializeObject(text); }
        public static string Write(object value) { return Maker().Serialize(value); }

        public static object Get(object from, params string[] path)
        {
            foreach (string key in path)
            {
                var level = from as Dictionary<string, object>;
                if (level == null || !level.TryGetValue(key, out from))
                    return null;
            }
            return from;
        }

        public static double? Num(object value)
        {
            if (value is int || value is long || value is decimal || value is double)
                return Convert.ToDouble(value, CultureInfo.InvariantCulture);
            return null;
        }

        public static double? Num(object from, params string[] path)
        {
            return Num(Get(from, path));
        }

        public static string Text(object from, params string[] path)
        {
            return Get(from, path) as string;
        }

        public static bool Yes(object from, params string[] path)
        {
            object value = Get(from, path);
            return value is bool && (bool)value;
        }

        public static object[] List(object from, params string[] path)
        {
            return Get(from, path) as object[] ?? new object[0];
        }
    }

    /// <summary>One point of the chart.</summary>
    struct Moment
    {
        /// <summary>Unix time in milliseconds, on the clock of the monitor.</summary>
        public double Ms;
        public double? Cpu, Gpu;
    }

    static class Feed
    {
        public static int Port = 48640;

        /// <summary>The folder of the program.</summary>
        public static string Root;

        /// <summary>The reading of this second, or null when there is none.</summary>
        public static object Now;

        /// <summary>The last reading that there was. It tells what this PC has, not how it is
        /// now.</summary>
        public static object Known;

        /// <summary>What only some widgets need; null before the first answer.</summary>
        public static object Programs, Volumes, Findings;

        public static bool Online;

        /// <summary>A press of a button is still being carried out, and what came of the last one
        /// when it did not work.</summary>
        public static bool Busy;
        public static string Problem;

        /// <summary>The last ten minutes, the oldest first.</summary>
        public static readonly List<Moment> Trail = new List<Moment>();
        const double TrailMs = 605000;

        /// <summary>The widgets that are on the screen. Lock it: two threads use it.</summary>
        public static readonly HashSet<string> Wanted = new HashSet<string>();

        /// <summary>Something here is new. It is raised on the thread of the windows, and every
        /// field above but Wanted changes only there.</summary>
        public static event Action Changed;

        /// <summary>One failure alone, such as an answer that took too long, changes nothing on the
        /// screen. The second one in a row does.</summary>
        const int Tries = 2;

        static Dispatcher ui;
        static readonly AutoResetEvent wake = new AutoResetEvent(false);

        /// <summary>Seconds since the program began. The time of the day may jump in both
        /// directions, and this does not.</summary>
        static double Clock { get { return clock.Elapsed.TotalSeconds; } }
        static readonly Stopwatch clock = Stopwatch.StartNew();

        /// <summary>A request that is less frequent, and that only one widget needs.</summary>
        class Side
        {
            public string Widget, Path;
            public double Every; // seconds

            /// <summary>Gets null after the request failed twice.</summary>
            public Action<object> Take;
            public double Due;
            public int Failures;
        }

        const double RetrySide = 3; // seconds

        static readonly Side[] sides =
        {
            new Side
            {
                Widget = "measure",
                Path = "api/jobs?limit=5",
                Every = 3,
                Take = answer =>
                {
                    Jobs = J.List(answer, "jobs");
                    JobsKnown = answer != null;
                }
            },
            new Side
            {
                Widget = "who",
                Path = "api/programs?limit=1",
                Every = 10,
                Take = answer => Programs = answer
            },
            new Side
            {
                Widget = "drives",
                Path = "api/system?days=1",
                Every = 30,
                Take = answer => Volumes = answer
            },
            new Side
            {
                Widget = "findings",
                Path = "api/findings?severity=warning&open_only=true&limit=20",
                Every = 30,
                Take = answer => Findings = answer
            }
        };

        // -- the readings

        public static string Url { get { return "http://127.0.0.1:" + Port + "/"; } }

        public static void Start(Dispatcher dispatcher)
        {
            ui = dispatcher;
            new Thread(Loop) { IsBackground = true, Name = "feed" }.Start();
        }

        /// <summary>Everything is asked again now, and not when its time comes.</summary>
        public static void Soon()
        {
            lock (sides)
                foreach (Side side in sides)
                    side.Due = 0;
            wake.Set();
        }

        static void Loop()
        {
            const double Pause = 1, LeastPause = .12; // seconds
            int failures = 0;
            bool hasHistory = false;
            while (true)
            {
                double start = Clock;
                if (Log.Try("api/current", AskCurrent))
                {
                    failures = 0;
                    if (!hasHistory)
                        Log.Try("api/history", AskHistory);
                    hasHistory = true;
                    foreach (Side side in sides)
                        AskSide(side);
                }
                else if (++failures >= Tries)
                {
                    hasHistory = false; // the line of the chart has a hole from here on
                    OnScreen(GoOffline);
                }
                wake.WaitOne(
                    TimeSpan.FromSeconds(Math.Max(LeastPause, start + Pause - Clock)));
            }
        }

        /// <summary>Runs this on the thread of the windows, and tells them that something is
        /// new.</summary>
        static void OnScreen(Action act)
        {
            ui.BeginInvoke(new Action(() =>
            {
                act();
                if (Changed != null)
                    Changed();
            }));
        }

        static void GoOffline()
        {
            Online = false;
            Now = null;
            JobsKnown = false;
        }

        static void AskCurrent()
        {
            object answer = Ask("GET", "api/current", null, 5000);
            object now = J.Yes(answer, "fresh") ? answer : null;
            OnScreen(() =>
            {
                Online = true;
                Now = now;
                if (now == null)
                    return;
                Known = now;
                double? time = J.Num(now, "ts");
                if (time == null)
                    return;
                Remember(new Moment
                {
                    Ms = time.Value,
                    Cpu = J.Num(now, "cpu", "temp_max", "value"),
                    Gpu = J.Num(now, "gpu", "temp", "value")
                });
            });
        }

        static void AskSide(Side side)
        {
            lock (Wanted)
                if (!Wanted.Contains(side.Widget))
                    return;
            lock (sides)
            {
                if (Clock < side.Due)
                    return;
                side.Due = Clock + side.Every;
            }
            object answer = null;
            if (Log.Try(side.Path, () => answer = Ask("GET", side.Path, null, 8000)))
                side.Failures = 0;
            else
            {
                side.Failures++;
                lock (sides)
                    side.Due = Clock + RetrySide;
                if (side.Failures < Tries)
                    return;
            }
            OnScreen(() => side.Take(answer));
        }

        /// <summary>A point that is not newer than the last one is either the same reading again,
        /// or the clock of the PC was set back: the points after it belong to a time that comes
        /// once more.</summary>
        static void Remember(Moment now)
        {
            Trail.RemoveAll(m => m.Ms >= now.Ms || m.Ms <= now.Ms - TrailMs);
            Trail.Add(now);
        }

        /// <summary>The ten minutes before the program was opened.</summary>
        static void AskHistory()
        {
            object answer = Ask("GET",
                "api/history?metrics=cpu_temp_max,gpu_temp&minutes=10&points=300", null, 8000);
            object[] columns = J.List(answer, "series", "columns");
            int cpu = Array.IndexOf(columns, "cpu_temp_max.avg");
            int gpu = Array.IndexOf(columns, "gpu_temp.avg");
            var before = new List<Moment>();
            foreach (object[] row in J.List(answer, "series", "rows").OfType<object[]>())
                before.Add(new Moment
                {
                    Ms = J.Num(row[0]) ?? 0,
                    Cpu = cpu < 0 ? null : J.Num(row[cpu]),
                    Gpu = gpu < 0 ? null : J.Num(row[gpu])
                });
            if (before.Count == 0)
                return;
            OnScreen(() =>
            {
                Trail.RemoveAll(m => m.Ms <= before.Last().Ms);
                Trail.InsertRange(0, before);
            });
        }

        /// <summary>One request to the monitor, and its answer as parsed JSON.</summary>
        public static object Ask(string method, string path, object body, int timeoutMs)
        {
            var request = (HttpWebRequest)WebRequest.Create(Url + path);
            request.Proxy = null;
            request.Method = method;
            request.Timeout = timeoutMs;
            request.ReadWriteTimeout = timeoutMs;
            if (method == "POST")
            {
                byte[] raw = Encoding.UTF8.GetBytes(
                    J.Write(body ?? new Dictionary<string, object>()));
                request.ContentType = "application/json";
                request.Headers["X-ThisIsWarm"] = "1";
                request.ContentLength = raw.Length;
                using (Stream stream = request.GetRequestStream())
                    stream.Write(raw, 0, raw.Length);
            }
            using (var response = (HttpWebResponse)request.GetResponse())
            {
                if (response.Headers["X-ThisIsWarm"] != "1")
                    throw new InvalidOperationException(
                        "another program is using the monitor's port");
                using (var text = new StreamReader(response.GetResponseStream(), Encoding.UTF8))
                    return J.Parse(text.ReadToEnd());
            }
        }

        // -- one measurement, shared with the page

        /// <summary>The note of a measurement that this program started: the same as in the page,
        /// so that both control one measurement.</summary>
        const string Mine = "page";

        static object[] Jobs = new object[0];

        /// <summary>Did the monitor tell which measurements there are?</summary>
        public static bool JobsKnown;

        public static object Running
        {
            get
            {
                return Jobs.FirstOrDefault(
                    job => J.Yes(job, "running") && J.Text(job, "note") == Mine);
            }
        }

        public static object Last
        {
            get { return Jobs.FirstOrDefault(job => !J.Yes(job, "running")); }
        }

        /// <summary>Stops the measurement, or starts one when there is none.</summary>
        public static void Measure()
        {
            if (Busy || !Online || !JobsKnown)
                return;
            object job = Running;
            var body = new Dictionary<string, object>();
            if (job != null)
                body["job"] = Convert.ToString(J.Get(job, "id"), CultureInfo.InvariantCulture);
            else
            {
                body["name"] = NewName();
                body["note"] = Mine;
            }
            string tool = job != null ? "stop_job" : "start_job";
            Work("the measurement", () => Ask("POST", "api/tool/" + tool, body, 20000),
                L.T("The measurement did not change. You can try again."));
        }

        /// <summary>With the seconds when there is one of the same minute already.</summary>
        static string NewName()
        {
            DateTime now = DateTime.Now;
            Func<string, string> name = format =>
                L.T("Measurement {0}{1}", "", now.ToString(format, CultureInfo.InvariantCulture));
            string brief = name("HH:mm");
            return Jobs.Any(job => J.Text(job, "name") == brief) ? name("HH:mm:ss") : brief;
        }

        /// <summary>Something that takes a while and that a person asked for: one at a time, and
        /// never on the thread of the windows.</summary>
        static void Work(string part, Action act, string sorry)
        {
            Busy = true;
            Problem = null;
            if (Changed != null)
                Changed();
            ThreadPool.QueueUserWorkItem(_ =>
            {
                bool good = Log.Try(part, act);
                OnScreen(() =>
                {
                    Busy = false;
                    Problem = good ? null : sorry;
                    Soon();
                });
            });
        }

        // -- the monitor itself

        const string MonitorName = @"Local\ThisIsWarm-running";
        const string ReaderMemory = @"Local\ThisIsWarm-sensors";
        const string ReaderLeave = @"Local\ThisIsWarm-sensors-leave";

        /// <summary>Did the installer put this copy in Program Files? Then the data is kept in
        /// %LOCALAPPDATA%\ThisIsWarm: the same rule as in config.py.</summary>
        public static bool Installed
        {
            get { return File.Exists(Path.Combine(Root, "installed")); }
        }

        public static bool HasReader
        {
            get
            {
                return File.Exists(Path.Combine(Root, "sensors", "bin", "ThisIsWarm-sensors.exe"));
            }
        }

        /// <summary>The reader of the CPU and board sensors runs as administrator and shares this
        /// piece of memory.</summary>
        public static bool ReaderRuns()
        {
            try
            {
                MemoryMappedFile.OpenExisting(ReaderMemory, MemoryMappedFileRights.Read).Dispose();
                return true;
            }
            catch (UnauthorizedAccessException)
            {
                return true;
            }
            catch (IOException) // it is not there, or the name is of something else
            {
                return false;
            }
        }

        public static bool MonitorRuns()
        {
            try
            {
                return J.Yes(Ask("GET", "api/ping", null, 1500), "ok");
            }
            catch (Exception) // most often there is just nobody at this port
            {
                return false;
            }
        }

        /// <summary>Starts what is missing. Windows asks for an administrator's approval for the
        /// sensor reader.</summary>
        public static void StartMonitor()
        {
            if (Busy)
                return;
            Work("starting the monitor",
                () =>
                {
                    if (!MonitorRuns() || HasReader && !ReaderRuns())
                        RunPython(HasReader ? "start --admin" : "start");
                },
                L.T("The monitor did not start. The details are in the file {0}.",
                    Path.Combine(Wear.Data, "thisiswarm.log")));
        }

        public static void StopMonitor()
        {
            Log.Try("api/shutdown", () => Ask("POST", "api/shutdown", null, 4000));
        }

        /// <summary>A copy that was not built from the source brings its own Python
        /// along.</summary>
        static void RunPython(string args)
        {
            string own = Path.Combine(Root, "python", "python.exe");
            bool hasOwn = File.Exists(own);
            var start = new ProcessStartInfo(hasOwn ? own : "py.exe",
                (hasOwn ? "" : "-3 ") + "-m thisiswarm " + args)
            {
                WorkingDirectory = Root,
                UseShellExecute = false,
                CreateNoWindow = true,
                RedirectStandardOutput = true,
                StandardOutputEncoding = Encoding.UTF8
            };
            using (Process python = Process.Start(start))
            {
                string said = python.StandardOutput.ReadToEnd();
                python.WaitForExit();
                if (python.ExitCode != 0)
                    throw new InvalidOperationException(said);
            }
        }

        /// <summary>For the installer: the widgets, the monitor and the sensor reader stop, and the
        /// answer comes when they are gone. 0: they are.</summary>
        public static int StopAll()
        {
            // longer than all the parts of the monitor may take: Monitor.stop() in monitor.py
            const int Patience = 350, PauseMs = 100;
            Log.ToFile = false;
            Set(Program.QuitName);
            Set(ReaderLeave);
            if (IsThere(MonitorName))
                StopMonitor();
            for (int i = 0; i < Patience; i++)
            {
                if (!IsThere(Program.Name) && !IsThere(MonitorName) && !ReaderRuns())
                {
                    Thread.Sleep(5 * PauseMs); // until Windows has let go of their files
                    return 0;
                }
                Thread.Sleep(PauseMs);
            }
            return 1;
        }

        static void Set(string name)
        {
            EventWaitHandle signal;
            try
            {
                if (EventWaitHandle.TryOpenExisting(name, EventWaitHandleRights.Modify, out signal))
                    using (signal)
                        signal.Set();
            }
            catch (UnauthorizedAccessException)
            {
            }
        }

        static bool IsThere(string mutex)
        {
            Mutex found;
            try
            {
                if (!Mutex.TryOpenExisting(mutex, MutexRights.Synchronize, out found))
                    return false;
                found.Dispose();
                return true;
            }
            catch (UnauthorizedAccessException)
            {
                return true;
            }
        }

        // -- the page

        static readonly string[] browsers =
        {
            @"%ProgramFiles%\Google\Chrome\Application\chrome.exe",
            @"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe",
            @"%LocalAppData%\Google\Chrome\Application\chrome.exe",
            @"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe",
            @"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"
        };

        /// <summary>Opens the page at one of its parts, in a window of its own when there is a
        /// browser that can do that.</summary>
        public static void OpenBoard(string part)
        {
            string url = Url + (part == null ? "" : "#" + part);
            string browser = browsers.Select(Environment.ExpandEnvironmentVariables)
                .FirstOrDefault(File.Exists);
            if (browser == null)
                Process.Start(url);
            else
                Process.Start(
                    new ProcessStartInfo(browser, "--app=" + url + " --window-size=1440,980")
                    {
                        UseShellExecute = false
                    });
        }
    }
}
