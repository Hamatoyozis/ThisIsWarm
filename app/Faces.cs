// The widgets. Each has the shape of the thing it shows: dials, test tubes, a board, rotors, a
// memory stick, disk capsules, a big button.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.Linq;
using System.Windows;
using System.Windows.Automation.Peers;
using System.Windows.Media;

namespace ThisIsWarm
{
    /// <summary>What this PC has. A widget with nothing to show here is not offered at
    /// all.</summary>
    static class Pc
    {
        public static readonly string[] Order =
        {
            "measure", "cpu", "gpu", "gpu2", "gpu3", "gpu4", "cores", "chart", "who", "board",
            "fans", "ram", "drives", "findings"
        };

        /// <summary>The columns of a row in sensors.rows of the monitor.</summary>
        public const int RowId = 0, RowName = 1, RowKind = 2, RowValue = 4, RowUnit = 5,
            RowHighest = 8;

        const int MostCards = 4;

        /// <summary>A socket with no fan never turned. The fan of a graphics card may stand still,
        /// and is there all the same.</summary>
        public static List<object[]> FanRows(object now)
        {
            return J.List(now, "sensors", "rows").OfType<object[]>()
                .Where(row => row.Length > RowHighest && row[RowKind] as string == "Fan")
                .Where(row => J.Num(row[RowValue]) > 0 || J.Num(row[RowHighest]) > 0
                    || IsOfCard(row))
                .ToList();
        }

        /// <summary>Is this a sensor of a graphics card?</summary>
        public static bool IsOfCard(object[] row)
        {
            return Convert.ToString(row[RowId]).StartsWith("/gpu", StringComparison.Ordinal);
        }

        public static bool Has(string id)
        {
            if (Settings.Here != null)
                return Settings.Here.Contains(id);
            return id != "gpu2" && id != "gpu3" && id != "gpu4";
        }

        /// <summary>Looks again after a new reading. The answer is true when a widget came or
        /// went.</summary>
        public static bool Look(object now)
        {
            if (now == null)
                return false;
            var here = new HashSet<string> { "cpu", "ram" };
            int cards = Math.Min(MostCards, J.List(now, "gpus").Length);
            for (int i = 0; i < cards; i++)
                here.Add(Dial.IdOf(i));
            if (J.List(now, "cpu", "cores", "rows").Length > 0)
                here.Add("cores");
            if (J.Num(now, "cpu", "temp_max", "value") != null
                || J.Num(now, "gpu", "temp", "value") != null)
            {
                here.Add("chart");
                here.Add("measure");
                if (Wear.ModelFolder(J.Text(now, "pc", "picture")) != null)
                    here.Add("board");
            }
            if (FanRows(now).Count > 0)
                here.Add("fans");
            bool isRecording = J.Get(now, "pc", "recording") != null;
            if (!isRecording) // one of another PC has none of these
                here.UnionWith(new[] { "who", "drives", "findings" });
            // while the sensor reader is off, nothing has left this PC. In a copy without a reader
            // the monitor says "no_reader"
            if (J.Text(now, "pc", "missing") == "reader_off")
                here.UnionWith(Order.Where(Has));

            string[] list = Order.Where(here.Contains).ToArray();
            if (Settings.Here != null && list.SequenceEqual(Settings.Here))
                return false;
            Settings.Here = list;
            Settings.Save();
            return true;
        }

        /// <summary>Why the temperature of the CPU is missing, in the words of the
        /// monitor.</summary>
        public static string Message { get { return J.Text(Feed.Now, "pc", "message"); } }
    }

    abstract class Face : FrameworkElement
    {
        /// <summary>The times of the monitor are counted from here.</summary>
        protected static readonly DateTime Epoch =
            new DateTime(1970, 1, 1, 0, 0, 0, DateTimeKind.Utc);

        public double W = 360, H = 100, Zoom = 1;
        public string Id, Title, About;

        /// <summary>The part of the page that shows more about it.</summary>
        public string Part;

        /// <summary>Where the mouse is on the widget, or null.</summary>
        public Point? Pointer;

        /// <summary>What Look said when it was drawn the last time.</summary>
        string drawn;

        protected Face(string id, string title, string about, string part)
        {
            Id = id;
            Title = title;
            About = about;
            Part = part;
            UseLayoutRounding = false;
        }

        public static Face Make(string id)
        {
            switch (id)
            {
                case "measure":
                    return new Measure();
                case "cpu":
                    return new Dial(Dial.Cpu);
                case "gpu":
                    return new Dial(0);
                case "gpu2":
                    return new Dial(1);
                case "gpu3":
                    return new Dial(2);
                case "gpu4":
                    return new Dial(3);
                case "cores":
                    return new Cores();
                case "chart":
                    return new Chart();
                case "who":
                    return new Who();
                case "board":
                    return new BoardFace();
                case "fans":
                    return new Fans();
                case "ram":
                    return new Memory();
                case "drives":
                    return new Drives();
                default:
                    return new Findings();
            }
        }

        /// <summary>Null when it cannot be made: the others are there all the same.</summary>
        public static Face TryMake(string id)
        {
            Face face = null;
            Log.Try("making the widget " + id, () => face = Make(id));
            return face;
        }

        /// <summary>Every widget that this PC has something to show in.</summary>
        public static List<Face> All()
        {
            return Pc.Order.Where(Pc.Has).Select(TryMake).Where(face => face != null).ToList();
        }

        // -- what every widget says about itself

        /// <summary>It moves also between two readings.</summary>
        public virtual bool Moves { get { return false; } }

        /// <summary>It is a button.</summary>
        public virtual bool Presses { get { return false; } }

        public virtual void Press() { Feed.OpenBoard(Part); }

        protected abstract void Draw(DrawingContext dc);

        /// <summary>What the widget says now, in words: the tooltip and the text for a screen
        /// reader.</summary>
        public abstract string Say(Point? at);

        /// <summary>Everything the picture depends on, rounded as it is shown. The same text again
        /// means that nothing has to be drawn. Null: it is always drawn.</summary>
        protected virtual string Look() { return null; }

        /// <summary>New readings came in.</summary>
        public virtual void Refresh()
        {
            string now = Look();
            if (now != null && now == drawn)
                return;
            drawn = now;
            InvalidateVisual();
        }

        // -- the readings

        protected static object V(params string[] path) { return J.Get(Feed.Now, path); }
        protected static double? N(params string[] path) { return J.Num(V(path)); }

        /// <summary>Megabytes as gigabytes.</summary>
        protected static string Gb(double megabytes) { return L.Num(megabytes / 1024, "0.0"); }

        protected static double Share(double value) { return Math.Max(0, Math.Min(1, value)); }

        // -- what WPF asks

        protected void SetHeight(double height)
        {
            if (Math.Abs(height - H) <= .5)
                return;
            H = height;
            InvalidateMeasure();
        }

        protected override Size MeasureOverride(Size room)
        {
            return new Size(W * Zoom, H * Zoom);
        }

        protected override Size ArrangeOverride(Size room)
        {
            return new Size(W * Zoom, H * Zoom);
        }

        /// <summary>WPF asks again and again for a widget that could not be drawn, and nothing else
        /// would get its turn. So a problem ends here.</summary>
        protected override void OnRender(DrawingContext dc)
        {
            dc.PushTransform(new ScaleTransform(Zoom, Zoom));
            Log.Try("drawing the widget " + Id, () => Draw(dc));
            dc.Pop();
        }

        protected override AutomationPeer OnCreateAutomationPeer() { return new Peer(this); }

        /// <summary>For a screen reader.</summary>
        class Peer : FrameworkElementAutomationPeer
        {
            readonly Face face;

            public Peer(Face face) : base(face)
            {
                this.face = face;
            }

            protected override AutomationControlType GetAutomationControlTypeCore()
            {
                return face.Presses ? AutomationControlType.Button : AutomationControlType.Image;
            }

            protected override string GetNameCore() { return face.Title + ". " + face.Say(null); }
            protected override bool IsControlElementCore() { return true; }
            protected override bool IsContentElementCore() { return true; }
        }
    }

    /// <summary>A round dial: the arc is the temperature, the thin ring inside it is the load.
    /// Without a temperature the arc is the load, in another colour.</summary>
    class Dial : Face
    {
        /// <summary>The number of the CPU; the graphics cards are 0, 1, 2 and 3.</summary>
        public const int Cpu = -1;

        const double Low = 25; // the temperature at the start of the arc
        const double From = 138, Sweep = 264; // the arc, in degrees of a circle
        const double Middle = 87, Radius = 71, RingRadius = 58.5, Thick = 13, Thin = 3;

        readonly int card;
        readonly double high;

        public Dial(int card) : base(IdOf(card), NameOf(card), AboutOf(card), PartOf(card))
        {
            this.card = card;
            high = card == Cpu ? 100 : 90;
            W = H = 174;
            Rename();
        }

        public static string IdOf(int card)
        {
            if (card == Cpu)
                return "cpu";
            return card == 0 ? "gpu" : "gpu" + (card + 1);
        }

        static string NameOf(int card)
        {
            if (card == Cpu)
                return L.T("CPU");
            return card == 0 ? L.T("Graphics card") : L.T("Graphics card {0}", card + 1);
        }

        static string AboutOf(int card)
        {
            return card == Cpu
                ? L.T("Heat, load and power of the CPU")
                : L.T("Heat, load and power of the graphics card");
        }

        static string PartOf(int card) { return card == Cpu ? "cores" : "all"; }

        // -- its readings

        object CardIn(object now) { return J.List(now, "gpus").ElementAtOrDefault(card); }

        double? Reading(string ofCpu, string ofCard)
        {
            return card == Cpu ? N("cpu", ofCpu, "value") : J.Num(CardIn(Feed.Now), ofCard);
        }

        double? Temp { get { return Reading("temp_max", "temp"); } }
        double? Load { get { return Reading("load_total", "load"); } }
        double? Watt { get { return Reading("package_power", "power"); } }

        /// <summary>The monitor keeps the highest only of the CPU and of the first card.</summary>
        double? Highest
        {
            get
            {
                if (card == Cpu)
                    return N("cpu", "temp_max", "since_start", "max");
                return card == 0 ? N("gpu", "temp", "since_start", "max") : null;
            }
        }

        /// <summary>The graphics inside the CPU is not called a card.</summary>
        void Rename()
        {
            if (card != Cpu && J.Yes(CardIn(Feed.Known), "integrated"))
                Title = L.T("Built-in graphics");
        }

        public override void Refresh()
        {
            Rename();
            base.Refresh();
        }

        protected override string Look()
        {
            return string.Join("|", Title, Ink.Digits(Temp), Ink.Digits(Highest), Ink.Digits(Load),
                Ink.Digits(Watt));
        }

        // -- drawing

        double Angle(double temp) { return From + Sweep * Share((temp - Low) / (high - Low)); }

        static Geometry Arc(double radius, double to)
        {
            return Ink.Arc(Middle, Middle, radius, From, to);
        }

        static Point On(double radius, double angle)
        {
            return Ink.On(Middle, Middle, radius, angle);
        }

        protected override void Draw(DrawingContext dc)
        {
            double? temp = Temp, load = Load, watt = Watt;
            var back = new RadialGradientBrush(Ink.Lift, Ink.Bg)
            {
                GradientOrigin = new Point(.5, .3),
                Center = new Point(.5, .42),
                RadiusX = .62,
                RadiusY = .62
            };
            back.Freeze();
            dc.DrawEllipse(back, Ink.Stroke(Ink.Line, 1.2), new Point(Middle, Middle), 86, 86);
            dc.DrawGeometry(null, Ink.Stroke(Ink.Tube, Thick), Arc(Radius, From + Sweep));
            if (temp != null)
            {
                DrawHeat(dc, temp.Value);
                dc.DrawGeometry(null, Ink.Stroke(Ink.Tube, Thin), Arc(RingRadius, From + Sweep));
            }
            bool isLoadOnly = temp == null && load != null;
            if (load > 0)
            {
                double end = From + Sweep * Math.Max(.01, Share(load.Value / 100));
                dc.DrawGeometry(null, Ink.Stroke(Ink.Ice, isLoadOnly ? Thick : Thin),
                    Arc(isLoadOnly ? Radius : RingRadius, end));
            }

            const double Size = 13.5, LeastSize = 11;
            double fitting = Size * 96 / Ink.Width(Title, Size, true);
            Ink.Text(dc, Title, Middle, 58, Math.Max(LeastSize, Math.Min(Size, fitting)), Ink.Soft,
                0, true, false, false, 100);
            if (isLoadOnly)
                Ink.Text(dc, Ink.Digits(load) + "%", Middle, 105, 46, Ink.White, 0, true, true,
                    true);
            else
            {
                double width = Ink.Text(dc, Ink.Digits(temp), Middle, 105, 58, Ink.White, 0, true,
                    true, true);
                if (temp != null)
                    Ink.Text(dc, "°", Middle + width / 2 + 1, 92, 36, Ink.White, -1, true, true,
                        true);
            }
            if (load != null)
                Ink.Text(dc, isLoadOnly ? L.T("Load") : L.T("Load {0}%", Ink.Digits(load)), Middle,
                    126, 13.5, Ink.Ice, 0);
            if (watt != null)
                Ink.Text(dc, Ink.Digits(watt) + " W", Middle, 158, 15, Ink.White, 0, true, true);
        }

        /// <summary>The arc in the colours of the heat scale, and a line at the highest.</summary>
        void DrawHeat(DrawingContext dc, double temp)
        {
            const double Step = 4, Overlap = .6; // in degrees; without it thin lines would show
            double end = Angle(temp);
            dc.DrawEllipse(
                Ink.Fill(Ink.Heat(Low)), null, On(Radius, From), Thick / 2, Thick / 2);
            for (double from = From; from < end; from += Step)
            {
                double degrees = Low + (from + Step / 2 - From) / Sweep * (high - Low);
                var pen = new Pen(Ink.Fill(Ink.Heat(degrees)), Thick);
                pen.Freeze();
                dc.DrawGeometry(null, pen, Ink.Arc(Middle, Middle, Radius, from,
                    Math.Min(from + Step + Overlap, end)));
            }
            dc.DrawEllipse(Ink.Fill(Ink.Heat(temp)), null, On(Radius, end), Thick / 2, Thick / 2);
            if (Highest == null)
                return;
            double highest = Angle(Highest.Value);
            dc.DrawLine(Ink.Stroke(Ink.White, 2), On(66, highest), On(76, highest));
        }

        public override string Say(Point? at)
        {
            double? temp = Temp, load = Load;
            var lines = new List<string>();
            if (temp != null)
            {
                lines.Add(Highest == null
                    ? Ink.Deg(temp) + "."
                    : L.T("{0}. The bright line is the highest since the monitor started: {1}.",
                        Ink.Deg(temp), Ink.Deg(Highest)));
                if (load != null)
                    lines.Add(L.T("The thin ring is the load."));
                double? limit = N("cpu", "tj_max", "value");
                if (card == Cpu && limit != null)
                    lines.Add(L.T("The limit of this CPU is {0}.", Ink.Deg(limit)));
            }
            else
            {
                lines.Add(L.T("There is no temperature reading now."));
                if (load != null)
                    lines.Add(L.T("The number is the load, {0}%.", Ink.Digits(load)));
                if (card == Cpu && Pc.Message != null)
                    lines.Add(Pc.Message);
            }
            double? used = J.Num(CardIn(Feed.Now), "mem_used_mb");
            double? all = J.Num(CardIn(Feed.Now), "mem_total_mb");
            if (card != Cpu && used != null && all != null)
                lines.Add(
                    L.T("Memory of the card: {0} of {1} GB.", Gb(used.Value), Gb(all.Value)));
            return string.Join("\n", lines);
        }
    }

    /// <summary>A rack of test tubes, one for every core. A CPU that gives no temperature for a
    /// core has its load in the tube instead.</summary>
    class Cores : Face
    {
        const double Top = 30, Bottom = 177, Side = 14;
        const double Coldest = 25, Hottest = 100;
        const int TubesBeforeReading = 10;

        public Cores() : base("cores", L.T("Cores"),
            L.T("A thermometer for every core, with a mark at its highest"), "cores")
        {
            H = 178;
            if (Feed.Known != null && !HasHeat(Feed.Known))
                About = L.T("The load of every core");
        }

        /// <summary>Does this CPU give the temperature of every core?</summary>
        static bool HasHeat(object now)
        {
            object says = J.Get(now, "cpu", "cores", "temperatures");
            return says == null || says is bool && (bool)says;
        }

        static object[] Rows { get { return J.List(V("cpu", "cores", "rows")); } }

        static string Label(object row)
        {
            return J.Text(row, "label") ?? Ink.Digits(J.Num(row, "core"));
        }

        protected override string Look()
        {
            bool heat = HasHeat(Feed.Now);
            return heat + string.Join("|", Rows.Select(row =>
                Ink.Digits(J.Num(row, heat ? "temp" : "load")) + "/"
                    + Ink.Digits(J.Num(row, "max"))));
        }

        // -- drawing

        /// <summary>How high a tube is filled.</summary>
        static double Y(double share) { return Bottom - (Bottom - Top - 14) * Share(share); }

        static double ShareOf(double temp) { return (temp - Coldest) / (Hottest - Coldest); }

        static double GapOf(int tubes)
        {
            if (tubes > 40)
                return 1.6;
            return tubes > 12 ? 4 : 8;
        }

        static Geometry Tube(double x, double width)
        {
            double radius = Math.Min(width / 2, 13);
            var corner = new Size(radius, radius);
            var tube = new StreamGeometry();
            using (StreamGeometryContext path = tube.Open())
            {
                path.BeginFigure(new Point(x, Top - 12), true, true);
                path.LineTo(new Point(x + width, Top - 12), true, false);
                path.LineTo(new Point(x + width, Bottom - radius), true, false);
                path.ArcTo(new Point(x + width - radius, Bottom), corner, 0, false,
                    SweepDirection.Clockwise, true, false);
                path.LineTo(new Point(x + radius, Bottom), true, false);
                path.ArcTo(new Point(x, Bottom - radius), corner, 0, false,
                    SweepDirection.Clockwise, true, false);
            }
            tube.Freeze();
            return tube;
        }

        protected override void Draw(DrawingContext dc)
        {
            object[] rows = Rows;
            int count = rows.Length > 0 ? rows.Length : TubesBeforeReading;
            double gap = GapOf(count);
            double width = (W - 2 * Side - gap * (count - 1)) / count;
            Brush inside = HasHeat(Feed.Now) ? Ink.Iron(Bottom, Top + 14) : Ink.Fill(Ink.Cpu);
            for (int i = 0; i < count; i++)
                DrawTube(dc, Side + i * (width + gap), width, inside, rows.ElementAtOrDefault(i));
            DrawPlate(dc, rows);
        }

        static void DrawTube(
            DrawingContext dc, double x, double width, Brush inside, object row)
        {
            const double WidthOfNumber = 17, HeightOfNumber = 18;
            Geometry glass = Tube(x, width);
            dc.DrawGeometry(Ink.Fill(Ink.Bg), Ink.Stroke(Ink.Axis, width < 5 ? .8 : 1.2), glass);
            bool heat = HasHeat(Feed.Now);
            double? value = J.Num(row, heat ? "temp" : "load");
            if (value == null)
                return;
            double top = Y(heat ? ShareOf(value.Value) : value.Value / 100);
            dc.PushClip(glass);
            dc.DrawRectangle(inside, null, new Rect(x, top, width, Bottom - top));
            double? highest = heat ? J.Num(row, "max") : null;
            if (highest != null)
                dc.DrawRectangle(Ink.Fill(Ink.White), null,
                    new Rect(x, Y(ShareOf(highest.Value)) - 1, width, 2));
            dc.Pop();
            if (width <= WidthOfNumber)
                return;
            Color behind = heat ? Ink.Heat(30) : Ink.Cpu;
            Color ink = Bottom - top < HeightOfNumber ? Ink.White : Ink.Over(behind);
            Ink.Text(dc, Ink.Digits(value), x + width / 2, Bottom - 9, 15, ink, 0, true, true,
                true);
        }

        /// <summary>The plate that holds the tubes, with the name and the core that
        /// leads.</summary>
        void DrawPlate(DrawingContext dc, object[] rows)
        {
            bool heat = HasHeat(Feed.Now);
            string key = heat ? "temp" : "load";
            dc.DrawRoundedRectangle(Ink.Fill(Ink.Card), Ink.Stroke(Ink.Line, 1.2),
                new Rect(.6, .6, W - 1.2, 35), 17.5, 17.5);
            double used = Ink.Text(dc, heat ? Title : L.T("Load of the cores"), 18, 24, 15,
                Ink.White, -1, true);
            object first = rows.Where(row => J.Num(row, key) != null)
                .OrderByDescending(row => J.Num(row, key))
                .FirstOrDefault();
            double? most = J.Num(first, key);
            string says;
            if (first == null)
                says = L.T("no reading");
            else if (heat)
                says = L.T("hottest: core {0}, {1}", Label(first), Ink.Deg(most));
            else
                says = L.T("busiest: core {0}, {1}%", Label(first), Ink.Digits(most));
            Ink.Text(dc, says, W - 18, 23.5, 13.5, Ink.Soft, 1, false, false, false,
                W - used - 50);
        }

        // -- words

        /// <summary>The core whose tube is at this place, or null.</summary>
        object RowAt(Point at)
        {
            const double PlateBottom = 36;
            object[] rows = Rows;
            int i = (int)Math.Floor((at.X - Side) / ((W - 2 * Side) / rows.Length));
            return at.Y > PlateBottom ? rows.ElementAtOrDefault(i) : null;
        }

        static string SayCore(object row, bool heat)
        {
            string load = Ink.Digits(J.Num(row, "load"));
            if (!heat)
                return L.T("Core {0}: load {1}%.", Label(row), load);
            return L.T("Core {0}: {1}, load {2}%.\nSince the monitor started: average {3}, highest "
                + "{4}.", Label(row), Ink.Deg(J.Num(row, "temp")), load,
                Ink.Deg(J.Num(row, "avg")), Ink.Deg(J.Num(row, "max")));
        }

        public override string Say(Point? at)
        {
            object[] rows = Rows;
            if (rows.Length == 0)
                return L.T("There is no reading of the cores now.");
            bool heat = HasHeat(Feed.Now);
            object pointed = at == null ? null : RowAt(at.Value);
            if (pointed != null)
                return SayCore(pointed, heat);
            string about = heat
                ? L.T("The bright line in every core is its highest since the monitor started.")
                : Pc.Message ?? L.T("This CPU gives one temperature for the whole chip, so the "
                    + "tubes show the load of the cores.");
            Func<object, string> value = row => heat
                ? Ink.Deg(J.Num(row, "temp"))
                : Ink.Digits(J.Num(row, "load")) + "%";
            return about + "\n"
                + string.Join(", ", rows.Select(row => Label(row) + ": " + value(row)));
        }
    }

    /// <summary>The last ten minutes. Under the line of the CPU the colour is the temperature
    /// itself.</summary>
    class Chart : Face
    {
        const double Left = 42, Right = 344, Top = 50, Bottom = 146;
        const double Coldest = 20, Hottest = 100;
        const double SpanMs = 600000;

        /// <summary>After a pause that is longer than this, the line begins again.</summary>
        const double LongestPauseMs = 15000;
        static readonly int[] levels = { 40, 60, 80, 100 };

        public Chart() : base("chart", L.T("The last ten minutes"),
            L.T("A live chart of the heat of the CPU and of the graphics card"), "heat")
        {
            H = 176;
        }

        static double Y(double temp)
        {
            double share = (temp - Coldest) / (Hottest - Coldest);
            return Bottom - (Bottom - Top) * Math.Max(0, Math.Min(1.04, share));
        }

        /// <summary>The time at the right edge.</summary>
        static double End { get { return Feed.Trail[Feed.Trail.Count - 1].Ms; } }

        static double XOf(double ms) { return Right - (End - ms) / SpanMs * (Right - Left); }

        static double? CpuOf(Moment moment) { return moment.Cpu; }
        static double? GpuOf(Moment moment) { return moment.Gpu; }

        /// <summary>Only the lines that this PC can have.</summary>
        static bool HasCpu
        {
            get
            {
                return Feed.Known == null || J.Num(Feed.Known, "cpu", "temp_max", "value") != null
                    || Feed.Trail.Any(moment => moment.Cpu != null);
            }
        }

        static bool HasGpu
        {
            get
            {
                return Feed.Known == null || J.Num(Feed.Known, "gpu", "temp", "value") != null
                    || Feed.Trail.Any(moment => moment.Gpu != null);
            }
        }

        // -- drawing

        protected override void Draw(DrawingContext dc)
        {
            Ink.Slab(dc, 0, 0, W, H, 22, Ink.Card);
            double x = 18;
            if (HasCpu)
                x = DrawLegend(dc, x, L.T("CPU"), N("cpu", "temp_max", "value"), Ink.Cpu);
            if (HasGpu)
                DrawLegend(dc, x, L.T("Graphics card"), N("gpu", "temp", "value"), Ink.Gpu);
            foreach (int level in levels)
                dc.DrawLine(Ink.Stroke(Ink.Line, 1), new Point(Left, Y(level)),
                    new Point(Right, Y(level)));
            if (Feed.Trail.Count > 1)
            {
                DrawCurve(dc, CpuOf, Ink.Cpu, Ink.Iron(Y(25), Y(100)));
                DrawCurve(dc, GpuOf, Ink.Gpu, null);
            }
            else
                Ink.Text(dc, Feed.Online ? L.T("Collecting readings…") : L.T("The monitor is off"),
                    (Left + Right) / 2, 114, 14, Ink.Soft, 0);
            foreach (int level in levels)
                Ink.Text(dc, level.ToString(), Left - 7, Y(level) + 4, 12, Ink.Soft, 1, false,
                    true);
            Ink.Text(dc, L.T("Now"), Right, 165, 12.5, Ink.Soft, 1);
            Ink.Text(dc, L.T("{0} minutes ago", 10), 18, 165, 12.5, Ink.Soft, -1);
            Moment? pointed = Pointer == null ? null : MomentAt(Pointer.Value.X);
            if (pointed != null)
                DrawMoment(dc, pointed.Value);
        }

        /// <summary>The name of a line and its current value. It answers where the next one
        /// begins.</summary>
        double DrawLegend(DrawingContext dc, double x, string name, double? temp, Color color)
        {
            dc.DrawLine(
                Ink.Stroke(color, 4), new Point(x + 2, 22), new Point(x + 14, 22));
            x += 24;
            x += Ink.Text(dc, name, x, 27, 13.5, Ink.Soft, -1) + 6;
            x += Ink.Text(dc, Ink.Deg(temp), x, 28, 19, Ink.White, -1, true, true, true);
            return x + 22;
        }

        /// <summary>The points of one line, in runs without a pause.</summary>
        static List<List<Point>> Runs(Func<Moment, double?> pick)
        {
            var runs = new List<List<Point>>();
            double before = double.MinValue;
            foreach (Moment moment in Feed.Trail.Where(m => m.Ms >= End - SpanMs))
            {
                double? temp = pick(moment);
                if (temp == null)
                {
                    before = double.MinValue;
                    continue;
                }
                if (moment.Ms - before > LongestPauseMs)
                    runs.Add(new List<Point>());
                runs[runs.Count - 1].Add(new Point(XOf(moment.Ms), Y(temp.Value)));
                before = moment.Ms;
            }
            return runs;
        }

        static void DrawCurve(
            DrawingContext dc, Func<Moment, double?> pick, Color color, Brush under)
        {
            var line = new StreamGeometry();
            var area = new StreamGeometry();
            using (StreamGeometryContext linePath = line.Open())
            using (StreamGeometryContext areaPath = area.Open())
                foreach (List<Point> run in Runs(pick))
                {
                    linePath.BeginFigure(run[0], false, false);
                    linePath.PolyLineTo(run.Skip(1).ToList(), true, true);
                    areaPath.BeginFigure(new Point(run[0].X, Bottom), true, true);
                    areaPath.PolyLineTo(run, false, false);
                    areaPath.LineTo(new Point(run[run.Count - 1].X, Bottom), false, false);
                }
            line.Freeze();
            area.Freeze();
            if (under != null)
            {
                dc.PushOpacity(.62);
                dc.DrawGeometry(under, null, area);
                dc.Pop();
            }
            dc.DrawGeometry(null, Ink.Stroke(color, 2), line);
        }

        /// <summary>The moment that the mouse is on.</summary>
        static void DrawMoment(DrawingContext dc, Moment moment)
        {
            double x = XOf(moment.Ms);
            dc.DrawLine(
                Ink.Stroke(Ink.White, 1), new Point(x, Top - 4), new Point(x, Bottom));
            Action<double?, Color> dot = (temp, color) =>
            {
                if (temp != null)
                    dc.DrawEllipse(Ink.Fill(color), Ink.Stroke(Ink.White, 1.5),
                        new Point(x, Y(temp.Value)), 4, 4);
            };
            dot(moment.Cpu, Ink.Cpu);
            dot(moment.Gpu, Ink.Gpu);
        }

        // -- words

        static Moment? MomentAt(double x)
        {
            const double Beside = 4, NearMs = 10000;
            if (Feed.Trail.Count == 0 || x < Left - Beside || x > Right + Beside)
                return null;
            double ms = End - (Right - x) / (Right - Left) * SpanMs;
            Moment nearest = Feed.Trail.OrderBy(moment => Math.Abs(moment.Ms - ms)).First();
            return Math.Abs(nearest.Ms - ms) < NearMs ? (Moment?)nearest : null;
        }

        static string SayMoment(Moment moment)
        {
            DateTime time = Epoch.AddMilliseconds(moment.Ms).ToLocalTime();
            string says = time.ToString("HH:mm:ss", CultureInfo.InvariantCulture);
            if (HasCpu)
                says += "\n" + L.T("CPU") + ": " + Ink.Deg(moment.Cpu);
            if (HasGpu)
                says += "\n" + L.T("Graphics card") + ": " + Ink.Deg(moment.Gpu);
            return says;
        }

        public override string Say(Point? at)
        {
            Moment? pointed = at == null ? null : MomentAt(at.Value.X);
            if (pointed != null)
                return SayMoment(pointed.Value);
            List<double> cpu = Feed.Trail.Select(CpuOf).OfType<double>().ToList();
            List<double> gpu = Feed.Trail.Select(GpuOf).OfType<double>().ToList();
            var lines = new List<string>();
            if (cpu.Count > 0)
                lines.Add(L.T("The CPU in the last ten minutes: from {0} to {1}.",
                    Ink.Deg(cpu.Min()), Ink.Deg(cpu.Max())));
            if (gpu.Count > 0)
                lines.Add(L.T("The graphics card: from {0} to {1}.", Ink.Deg(gpu.Min()),
                    Ink.Deg(gpu.Max())));
            return lines.Count == 0 ? L.T("There are no readings yet.") : string.Join("\n", lines);
        }
    }

    /// <summary>The program that uses the most CPU, graphics card and memory, averaged over the
    /// last minute.</summary>
    class Who : Face
    {
        const double RowTop = 8, RowHeight = 53;

        static readonly string[] keys = { "cpu", "gpu", "ram" };
        readonly string[] names = { L.T("CPU"), L.T("Graphics card"), L.T("Memory") };

        public Who() : base("who", L.T("Who uses the most"),
            L.T("The program that uses the most CPU, graphics card and memory"), "who")
        {
            H = 174;
        }

        static object[] Most(string key) { return J.List(Feed.Programs, "most", key); }

        static string Value(string key, object program)
        {
            double? value = J.Num(program, "value");
            if (value == null)
                return "–";
            if (key == "ram")
                return Gb(value.Value) + " GB";
            return (value < 10 ? L.Num(value.Value, "0.#") : Ink.Digits(value)) + "%";
        }

        static string NameAndValue(string key, object program)
        {
            if (program == null)
                return L.T("hardly used");
            return J.Text(program, "name") + " " + Value(key, program);
        }

        protected override string Look()
        {
            return Feed.Online + "|" + (Feed.Programs != null) + "|"
                + string.Join("|", keys.Select(k => NameAndValue(k, Most(k).FirstOrDefault())));
        }

        protected override void Draw(DrawingContext dc)
        {
            Ink.Slab(dc, 0, 0, W, H, 22, Ink.Card);
            Color[] colors = { Ink.Cpu, Ink.Gpu, Ink.Ram };
            for (int i = 0; i < keys.Length; i++)
            {
                double y = RowTop + i * RowHeight;
                if (i > 0)
                    dc.DrawLine(Ink.Stroke(Ink.Line, 1), new Point(18, y), new Point(W - 18, y));
                dc.DrawRoundedRectangle(
                    Ink.Fill(colors[i]), null, new Rect(18, y + 11, 6, 32), 3, 3);
                Ink.Text(dc, names[i], 36, y + 21, 13, Ink.Soft, -1);
                object program = Feed.Online ? Most(keys[i]).FirstOrDefault() : null;
                if (program == null)
                {
                    bool known = Feed.Online && Feed.Programs != null;
                    Ink.Text(dc, known ? L.T("hardly used") : L.T("No data"), 36, y + 41, 16.5,
                        Ink.Soft, -1, false, false, false, 200);
                    continue;
                }
                Ink.Text(dc, J.Text(program, "name"), 36, y + 41, 16.5, Ink.White, -1, true, false,
                    false, 200);
                Ink.Text(dc, Value(keys[i], program), W - 18, y + 36, 25, Ink.White, 1, true, true,
                    true);
            }
        }

        public override string Say(Point? at)
        {
            const int Programs = 4;
            if (Feed.Programs == null)
                return L.T("There is no data yet.");
            if (at == null)
                return string.Join("\n", keys.Select((key, i) =>
                    names[i] + ": " + NameAndValue(key, Most(key).FirstOrDefault())));
            int row = (int)((at.Value.Y - RowTop) / RowHeight);
            row = Math.Max(0, Math.Min(keys.Length - 1, row));
            IEnumerable<string> lines = Most(keys[row]).DefaultIfEmpty(null).Take(Programs)
                .Select(program => NameAndValue(keys[row], program));
            return L.T("{0}, the average of the last minute:", names[row]) + "\n"
                + string.Join("\n", lines);
        }
    }

    /// <summary>One rotor for every fan that turns. The picture turns much slower than the fan, in
    /// the same ratio for all.</summary>
    class Fans : Face
    {
        class Fan
        {
            public string Id, Name;
            public double Rpm, Angle;
            public bool IsOfCard;
        }

        const int MostInLine = 4;
        const double Gap = 8, NameHeight = 22;

        readonly List<Fan> fans = new List<Fan>();
        readonly Stopwatch sinceTurn = Stopwatch.StartNew();
        static Geometry blades;

        public Fans() : base("fans", L.T("Fans"),
            L.T("A rotor for every fan, turning at its real pace"), "sensors")
        {
            H = 134;
            Refresh();
        }

        public override bool Moves { get { return fans.Any(fan => fan.Rpm > 0); } }

        public override void Refresh()
        {
            if (Feed.Now != null)
                Read();
            else
                foreach (Fan fan in fans)
                    fan.Rpm = 0;
            SetHeight(Lines * (Side + NameHeight) + (Lines - 1) * Gap);
            if (!Moves)
                base.Refresh(); // while they turn, every step draws the new numbers too
        }

        /// <summary>A fan that was here before keeps its angle.</summary>
        void Read()
        {
            var before = fans.ToDictionary(fan => fan.Id);
            var names = new Dictionary<string, int>();
            fans.Clear();
            foreach (object[] row in Pc.FanRows(Feed.Now))
            {
                string id = (string)row[Pc.RowId];
                if (fans.Any(other => other.Id == id))
                    continue;
                Fan fan;
                if (!before.TryGetValue(id, out fan))
                    fan = new Fan { Id = id, IsOfCard = Pc.IsOfCard(row) };
                string name = fan.IsOfCard ? L.T("Graphics card") : (string)row[Pc.RowName];
                int same; // two fans on one card, or two cards
                names.TryGetValue(name, out same);
                names[name] = same + 1;
                fan.Name = same == 0 ? name : name + " " + (same + 1);
                fan.Rpm = J.Num(row[Pc.RowValue]) ?? 0;
                fans.Add(fan);
            }
        }

        protected override string Look()
        {
            return string.Join("|", fans.Select(fan => fan.Name + fan.Rpm));
        }

        /// <summary>One step of the rotors.</summary>
        public void Turn()
        {
            const double Slower = 70, LongestStep = .3; // seconds
            double seconds = Math.Min(LongestStep, sinceTurn.Elapsed.TotalSeconds);
            sinceTurn.Restart();
            foreach (Fan fan in fans)
                fan.Angle = (fan.Angle + fan.Rpm / 60 * 360 * seconds / Slower) % 360;
            InvalidateVisual();
        }

        // -- drawing

        int Lines { get { return Math.Max(1, RoundUp(fans.Count, MostInLine)); } }
        int InLine { get { return Math.Max(1, RoundUp(fans.Count, Lines)); } }

        static int RoundUp(int count, int by) { return (count + by - 1) / by; }

        /// <summary>The width of one rotor.</summary>
        double Side
        {
            get
            {
                const int LeastPlaces = 3;
                int places = Math.Max(LeastPlaces, InLine);
                return Math.Min(112, (W - Gap * (places - 1)) / places);
            }
        }

        /// <summary>Nine blades, for a rotor with a radius of 1.</summary>
        static Geometry Blades()
        {
            if (blades != null)
                return blades;
            const int Count = 9;
            const double Inner = .36, Outer = .86;
            Func<double, double, Point> on = (radius, angle) => Ink.On(0, 0, radius, angle);
            var shape = new StreamGeometry { FillRule = FillRule.Nonzero };
            using (StreamGeometryContext path = shape.Open())
                for (int i = 0; i < Count; i++)
                {
                    double from = i * 360.0 / Count;
                    path.BeginFigure(on(Inner, from), true, true);
                    path.QuadraticBezierTo(on(.66, from + 2), on(Outer, from + 24), true, true);
                    path.ArcTo(on(Outer, from + 51), new Size(Outer, Outer), 0, false,
                        SweepDirection.Clockwise, true, true);
                    path.QuadraticBezierTo(on(.62, from + 32), on(Inner, from + 28), true, true);
                }
            shape.Freeze();
            return blades = shape;
        }

        protected override void Draw(DrawingContext dc)
        {
            if (fans.Count == 0)
            {
                Ink.Slab(dc, 0, 0, W, H, 22, Ink.Card);
                Ink.Text(dc, L.T("There is no reading of the fans"), W / 2, H / 2 + 5, 15,
                    Ink.Soft, 0);
                return;
            }
            double side = Side;
            for (int i = 0; i < fans.Count; i++)
            {
                int line = i / InLine, place = i % InLine;
                int count = Math.Min(InLine, fans.Count - line * InLine);
                // three and more go from edge to edge, and fewer stand in the middle
                bool isWide = count > 2;
                double gap = isWide ? (W - side * count) / (count - 1) : 24;
                double start = (W - side * count - gap * (count - 1)) / 2;
                double top = line * (side + NameHeight + Gap);
                double middle = start + place * (side + gap) + side / 2;
                DrawRotor(dc, fans[i], new Point(middle, top + side / 2), side / 2);

                bool isAtEdge = isWide && (place == 0 || place == count - 1);
                double beside = Math.Max(0, gap) / (isAtEdge ? 2 : 1);
                DrawName(dc, fans[i].Name, middle, top + side, side + beside - 19);
            }
        }

        static void DrawRotor(DrawingContext dc, Fan fan, Point center, double radius)
        {
            bool turns = fan.Rpm > 0;
            Color blade = Ink.Dark ? Ink.Mix(Ink.Axis, Ink.White, .28) : Ink.Axis;
            dc.DrawEllipse(Ink.Fill(Ink.Card), Ink.Stroke(Ink.Axis, 2), center, radius - 1.2,
                radius - 1.2);
            dc.PushTransform(new TranslateTransform(center.X, center.Y));
            dc.PushTransform(new RotateTransform(fan.Angle));
            dc.PushTransform(new ScaleTransform(radius, radius));
            dc.DrawGeometry(Ink.Fill(turns ? blade : Ink.Line), null, Blades());
            dc.Pop();
            dc.Pop();
            dc.Pop();
            dc.DrawEllipse(
                Ink.Fill(Ink.Bg), Ink.Stroke(Ink.Axis, 1.2), center, radius * .5, radius * .5);
            if (turns)
                Ink.Text(dc, Ink.Digits(fan.Rpm), center.X, center.Y + 6, 17, Ink.White, 0, true,
                    true, true);
            else
                Ink.Text(dc, L.T("still"), center.X, center.Y + 5, 13, Ink.White, 0, true, false,
                    true);
        }

        /// <summary>A long name gets smaller letters, and at the edge it moves inwards.</summary>
        void DrawName(DrawingContext dc, string name, double middle, double y, double room)
        {
            const double Size = 13, LeastSize = 11, Margins = 14;
            double size = Math.Max(
                LeastSize, Math.Min(Size, Size * room / Ink.Width(name, Size)));
            double width = Math.Min(room, Ink.Width(name, size)) + Margins;
            middle = Math.Max(width / 2 + .5, Math.Min(W - width / 2 - .5, middle));
            dc.DrawRoundedRectangle(Ink.Fill(Ink.Card), Ink.Stroke(Ink.Axis, 1),
                new Rect(middle - width / 2, y - 4, width, NameHeight), 11, 11);
            Ink.Text(dc, name, middle, y + 11.5, size, Ink.White, 0, false, false, false,
                width - 13);
        }

        public override string Say(Point? at)
        {
            if (fans.Count == 0)
                return L.T("There is no reading of the fans now.");
            List<string> lines = fans.Select(fan => fan.Name + ": "
                + (fan.Rpm > 0 ? L.T("{0} RPM", Ink.Digits(fan.Rpm)) : L.T("still"))).ToList();
            if (fans.Any(fan => fan.IsOfCard && fan.Rpm == 0))
                lines.Add(L.T(
                    "A graphics card stops its fan while it is cool, and that is fine."));
            return string.Join("\n", lines);
        }
    }

    /// <summary>A memory stick. The chips fill up as the memory does.</summary>
    class Memory : Face
    {
        const int Chips = 8;
        const double ChipWidth = 33, ChipGap = 6.4;

        /// <summary>The bottom edge of the stick, and the notch in it.</summary>
        const double Bottom = 96, NotchLeft = 198, NotchRight = 208, NotchTop = 88;

        public Memory() : base("ram", L.T("Memory"),
            L.T("How much memory is in use, on a memory stick"), "who")
        {
            H = 106;
        }

        static double? Used { get { return N("memory", "used", "value"); } }
        static double? Total { get { return N("memory", "total", "value"); } }

        protected override string Look()
        {
            const double Step = 103; // MB: a tenth of a GB, as the text shows it
            return Ink.Digits(Used / Step) + "|" + Ink.Digits(Total);
        }

        protected override void Draw(DrawingContext dc)
        {
            double? used = Used, total = Total;
            bool known = used != null && total != null;
            double share = known ? used.Value / total.Value : 0;
            DrawContacts(dc);
            dc.DrawGeometry(Ink.Fill(Ink.Card), Ink.Stroke(Ink.Axis, 1.2), Stick());
            double title = Ink.Text(dc, Title, 18, 27, 15, Ink.White, -1, true);
            string says = known
                ? L.T("{0} of {1} GB", Gb(used.Value), Gb(total.Value))
                : L.T("no reading");
            Ink.Text(dc, says, 32 + title, 27, 13.5, Ink.Soft, -1);
            Ink.Text(dc, known ? Ink.Digits(share * 100) + "%" : "–", W - 18, 30, 25, Ink.White, 1,
                true, true, true);
            for (int i = 0; i < Chips; i++)
                DrawChip(dc, 24 + i * (ChipWidth + ChipGap), Share(share * Chips - i));
        }

        void DrawContacts(DrawingContext dc)
        {
            Brush gold = Ink.Fill(Ink.Parse("#e2a63a")); // it is gold in every theme
            for (double x = 16; x < W - 18; x += 9.05)
                if (x < NotchLeft - 2 || x > NotchRight)
                    dc.DrawRectangle(gold, null, new Rect(x, 88, 6, 16));
        }

        /// <summary>Rounded at the top, with a round cut in both sides and a notch at the
        /// bottom.</summary>
        Geometry Stick()
        {
            const double Edge = .6, Corner = 10, CutTop = 44, CutBottom = 58;
            var round = new Size(Corner - Edge, Corner - Edge);
            var cut = new Size((CutBottom - CutTop) / 2, (CutBottom - CutTop) / 2);
            double right = W - Edge;
            var stick = new StreamGeometry();
            using (StreamGeometryContext path = stick.Open())
            {
                Action<double, double> line = (x, y) => path.LineTo(new Point(x, y), true, true);
                Action<double, double, Size, SweepDirection> arc = (x, y, size, way) =>
                    path.ArcTo(new Point(x, y), size, 0, false, way, true, true);
                path.BeginFigure(new Point(Corner, Edge), true, true);
                line(W - Corner, Edge);
                arc(right, Corner, round, SweepDirection.Clockwise);
                line(right, CutTop);
                arc(right, CutBottom, cut, SweepDirection.Counterclockwise);
                line(right, Bottom);
                line(NotchRight, Bottom);
                line(NotchRight, NotchTop);
                line(NotchLeft, NotchTop);
                line(NotchLeft, Bottom);
                line(Edge, Bottom);
                line(Edge, CutBottom);
                arc(Edge, CutTop, cut, SweepDirection.Counterclockwise);
                line(Edge, Corner);
                arc(Corner, Edge, round, SweepDirection.Clockwise);
            }
            stick.Freeze();
            return stick;
        }

        /// <summary>full: from 0 to 1.</summary>
        void DrawChip(DrawingContext dc, double x, double full)
        {
            const double Inside = ChipWidth - 6;
            dc.DrawRoundedRectangle(Ink.Fill(Ink.Bg), Ink.Stroke(Ink.Axis, 1),
                new Rect(x, 42, ChipWidth, 40), 3, 3);
            if (full > 0)
                dc.DrawRoundedRectangle(Ink.Fill(Ink.Ram), null,
                    new Rect(x + 3, 45, Inside * full, 34), 1.5, 1.5);
        }

        public override string Say(Point? at)
        {
            double? used = Used, total = Total;
            double? highest = N("memory", "used", "since_start", "max");
            if (used == null || total == null)
                return L.T("There is no reading of the memory now.");
            string says = L.T("{0}% is in use, {1} GB are free.", Ink.Digits(used / total * 100),
                Gb(total.Value - used.Value));
            if (highest != null)
                says += "\n" + L.T(
                    "The most since the monitor started: {0} GB.", Gb(highest.Value));
            return says;
        }
    }

    /// <summary>A capsule for every drive, filled as the drive is.</summary>
    class Drives : Face
    {
        const int MostRows = 8, RowsBeforeReading = 3;
        const double Row = 40, Gap = 8;

        /// <summary>In percent. With less than this, the drive has a warning sign.</summary>
        const double LittleFree = 10;

        public Drives() : base("drives", L.T("Space on the drives"),
            L.T("How much room is left on every drive"), "usage")
        {
            H = HeightOf(RowsBeforeReading);
        }

        static double HeightOf(int rows) { return rows * (Row + Gap) - Gap; }

        static object[] Rows { get { return J.List(Feed.Volumes, "volumes", "rows"); } }

        protected override string Look()
        {
            return string.Join("|", Rows.Select(drive => J.Text(drive, "drive")
                + Ink.Digits(J.Num(drive, "free_gb")) + "/"
                + Ink.Digits(J.Num(drive, "free_percent"))));
        }

        public override void Refresh()
        {
            if (Rows.Length > 0)
                SetHeight(HeightOf(Math.Min(MostRows, Rows.Length)));
            base.Refresh();
        }

        protected override void Draw(DrawingContext dc)
        {
            object[] rows = Rows;
            if (rows.Length == 0)
            {
                Ink.Slab(dc, 0, 0, W, H, 20, Ink.Card);
                Ink.Text(dc, L.T("There is no data on the drives yet"), W / 2, H / 2 + 5, 14,
                    Ink.Soft, 0);
                return;
            }
            for (int i = 0; i < Math.Min(MostRows, rows.Length); i++)
                DrawDrive(dc, rows[i], i * (Row + Gap));
        }

        void DrawDrive(DrawingContext dc, object drive, double y)
        {
            double free = J.Num(drive, "free_percent") ?? 0;
            bool isFull = free <= LittleFree;
            Color color = isFull
                ? Ink.Mix(Ink.Bg, Ink.Warn, Ink.Dark ? .42 : .3)
                : Ink.Mix(Ink.Tube, Ink.Axis, .4);
            var capsule = new RectangleGeometry(
                new Rect(.6, y + .6, W - 1.2, Row - 1.2), 19.4, 19.4);
            capsule.Freeze();
            dc.DrawGeometry(Ink.Fill(Ink.Bg), null, capsule);
            dc.PushClip(capsule);
            dc.DrawRectangle(
                Ink.Fill(color), null, new Rect(0, y, W * (1 - free / 100), Row));
            dc.Pop();
            dc.DrawGeometry(null, Ink.Stroke(Ink.Axis, 1.2), capsule);

            double x = 26;
            x += Ink.Text(dc, J.Text(drive, "drive"), 18, y + 27.5, 20, Ink.White, -1, true, true);
            if (isFull)
            {
                const double Sign = 17;
                Ink.Alarm(dc, x, y + 11, Sign, Ink.Warn, Ink.Over(Ink.Warn));
                x += Sign + 7;
            }
            string room = L.T("{0} free of {1} GB", Ink.Digits(J.Num(drive, "free_gb")),
                Ink.Digits(J.Num(drive, "total_gb")));
            Ink.Text(dc, room, x, y + 25.5, 14.5, Ink.White, -1);
            Ink.Text(dc, Ink.Digits(100 - free) + "%", W - 20, y + 26.5, 17, Ink.White, 1, true,
                true, true);
        }

        public override string Say(Point? at)
        {
            if (Rows.Length == 0)
                return L.T("There is no data yet.");
            return string.Join("\n", Rows.Select(drive =>
                L.T("{0} is {1}% full, {2} GB are free", J.Text(drive, "drive"),
                    Ink.Digits(100 - J.Num(drive, "free_percent")),
                    Ink.Digits(J.Num(drive, "free_gb")))));
        }
    }

    /// <summary>One press starts a measurement, the next one ends it. The page shows and controls
    /// the same measurement.</summary>
    class Measure : Face
    {
        /// <summary>In seconds. The trail of readings is no longer than that, so the highest of a
        /// longer measurement is not known here.</summary>
        const double TrailLength = 600;

        public Measure() : base("measure", L.T("Measuring"),
            L.T("A button that starts and stops a measurement of the heat"), "report")
        {
            H = 78;
        }

        public override bool Presses { get { return true; } }
        public override void Press() { Feed.Measure(); }

        /// <summary>While something is measured, the clock is new every second.</summary>
        protected override string Look()
        {
            return Feed.Running != null ? null : State() + Feed.Online + Feed.JobsKnown;
        }

        // -- words

        static string Length(double seconds)
        {
            if (seconds < 90)
                return L.T("{0} seconds", Math.Round(seconds));
            if (seconds < 90 * 60)
                return L.T("{0} minutes", Math.Round(seconds / 60));
            return L.T("{0} hours", L.Num(seconds / 3600, "0.#"));
        }

        /// <summary>How long it has been running, in seconds.</summary>
        static double Age(object job)
        {
            double started = (J.Num(job, "ts") ?? 0) / 1000;
            return (DateTime.UtcNow - Epoch).TotalSeconds - started;
        }

        /// <summary>The small line under the big one.</summary>
        static string State()
        {
            if (Feed.Problem != null)
                return Feed.Problem;
            if (Feed.Busy)
                return L.T("One moment…");
            if (!Feed.Online)
                return L.T("The monitor is off");
            if (Feed.Running != null)
                return SayRunning(Feed.Running);
            if (Feed.Last != null)
                return SayLast(Feed.Last);
            return L.T("One press starts, another one stops");
        }

        static string SayRunning(object job)
        {
            double started = J.Num(job, "ts") ?? 0;
            double? highest = Feed.Trail.Where(m => m.Ms >= started).Max(m => m.Cpu);
            if (highest == null)
                return L.T("Measuring…");
            if (Age(job) < TrailLength)
                return L.T("Highest of the CPU so far: {0}", Ink.Deg(highest));
            return L.T("The CPU now: {0}", Ink.Deg(N("cpu", "temp_max", "value")));
        }

        static string SayLast(object job)
        {
            double? highest = J.Num(job, "cpu_temp_max", "value");
            string length = Length(J.Num(job, "duration_seconds") ?? 0);
            if (highest == null)
                return L.T("The last one: {0}", length);
            return L.T("The last one: {0}, highest {1}", length, Ink.Deg(highest));
        }

        public override string Say(Point? at)
        {
            string more = Feed.Running != null
                ? L.T("A press stops it. The widget may be closed, and the measurement goes on.")
                : L.T("The whole result, with the change in every sensor, is on the full board.");
            return State() + "\n" + more;
        }

        // -- drawing

        protected override void Draw(DrawingContext dc)
        {
            object job = Feed.Running;
            bool works = Feed.Online && Feed.JobsKnown;
            Color back = Back(job != null, works);
            Color text = works ? Ink.Over(back) : Ink.Soft;
            dc.DrawRoundedRectangle(Ink.Fill(back), works ? null : Ink.Stroke(Ink.Axis, 1.2),
                new Rect(.6, .6, W - 1.2, H - 1.2), 39, 39);
            DrawSign(dc, job != null, works, back, text);
            Ink.Text(dc, job != null ? L.T("Stop measuring") : L.T("Start a measurement"), 76, 36,
                20, text, -1, true, false, false, job != null ? 200 : 266);
            Ink.Text(dc, State(), 76, 58, 13.5, text, -1, false, false, false,
                job != null ? 190 : 266);
            if (job != null)
                Ink.Text(dc, Ink.Span(Age(job)), W - 24, 49, 27, text, 1, true, true, true);
        }

        Color Back(bool isRunning, bool works)
        {
            if (isRunning)
                return Ink.Hot;
            if (!works)
                return Ink.Tube;
            return Pointer != null ? Ink.Mix(Ink.Ice, Ink.White, .45) : Ink.Ice;
        }

        /// <summary>The same as on every recorder: a dot starts, a square stops.</summary>
        void DrawSign(DrawingContext dc, bool isRunning, bool works, Color back, Color text)
        {
            const double LeastContrast = 1.9;
            if (isRunning)
            {
                dc.DrawRoundedRectangle(
                    Ink.Fill(text), null, new Rect(34, H / 2 - 12, 24, 24), 4, 4);
                return;
            }
            Color dot = Ink.Heat(62);
            if (!works)
                dot = Ink.Axis;
            else if (Ink.Contrast(dot, back) <= LeastContrast)
                dot = text;
            dc.DrawEllipse(Ink.Fill(dot), null, new Point(46, H / 2), 13, 13);
        }
    }

    /// <summary>The newest thing in the log that still waits for somebody.</summary>
    class Findings : Face
    {
        public Findings() : base("findings", L.T("What needs attention"),
            L.T("The open findings from the log"), "findings")
        {
            H = 86;
        }

        static object[] Open { get { return J.List(Feed.Findings, "findings"); } }

        static bool IsCritical(object finding)
        {
            return J.Text(finding, "severity") == "critical";
        }

        protected override string Look()
        {
            return (Feed.Findings != null)
                + string.Join("|", Open.Select(finding => J.Text(finding, "title")));
        }

        protected override void Draw(DrawingContext dc)
        {
            Ink.Slab(dc, 0, 0, W, H, 22, Ink.Card);
            object[] open = Open;
            if (Feed.Findings == null)
            {
                Ink.Text(dc, L.T("There is no data from the log yet"), 20, 49, 15, Ink.Soft, -1);
                return;
            }
            if (open.Length == 0)
            {
                Ink.Text(dc, "✓", 22, 54, 28, Ink.Ice, -1, true);
                Ink.Text(dc, L.T("No open findings"), 58, 49, 17, Ink.White, -1, true);
                return;
            }
            object first = open.FirstOrDefault(IsCritical) ?? open[0];
            Color color = IsCritical(first) ? Ink.Hot : Ink.Warn;
            Ink.Alarm(dc, 18, 25, 32, color, Ink.Over(color));
            string count = open.Length == 1
                ? L.T("One finding is waiting")
                : L.T("{0} findings are waiting", open.Length);
            Ink.Text(dc, count, 64, 27, 13, Ink.Soft, -1);
            Ink.Text(dc, J.Text(first, "title"), 64, 48, 15.5, Ink.White, -1, true, false, false,
                278, 2);
        }

        public override string Say(Point? at)
        {
            const int Most = 6;
            if (Feed.Findings == null)
                return L.T("There is no data yet.");
            if (Open.Length == 0)
                return L.T("The log is clean.");
            IEnumerable<string> titles =
                Open.Take(Most).Select(finding => J.Text(finding, "title"));
            return string.Join("\n", titles) + "\n" + L.T("A double click opens the log.");
        }
    }
}
