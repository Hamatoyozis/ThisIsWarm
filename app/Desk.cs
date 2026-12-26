// The widgets on the desktop: one window for each, and where they stand.
using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Linq;
using System.Runtime.InteropServices;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;
using System.Windows.Input;
using System.Windows.Interop;
using System.Windows.Media;
using Forms = System.Windows.Forms;
using Gdi = System.Drawing;

namespace ThisIsWarm
{
    /// <summary>What WPF has no way to ask of Windows.</summary>
    static class Native
    {
        const int ExtendedStyle = -20, ToolWindow = 0x80; // GWL_EXSTYLE, WS_EX_TOOLWINDOW
        const int DarkMode = 20; // DWMWA_USE_IMMERSIVE_DARK_MODE
        const uint NoSizeNoMoveNoActivate = 0x13; // SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE
        static readonly IntPtr topmost = new IntPtr(-1), notTopmost = new IntPtr(-2);

        [DllImport("user32.dll")]
        static extern int GetWindowLong(IntPtr window, int index);

        [DllImport("user32.dll")]
        static extern int SetWindowLong(IntPtr window, int index, int value);

        [DllImport("user32.dll")]
        static extern bool SetWindowPos(IntPtr window, IntPtr after, int x, int y, int width,
            int height, uint flags);

        [DllImport("user32.dll")]
        public static extern bool SetForegroundWindow(IntPtr window);

        [DllImport("user32.dll")]
        public static extern bool DestroyIcon(IntPtr icon);

        [DllImport("dwmapi.dll")]
        static extern int DwmSetWindowAttribute(
            IntPtr window, int attribute, ref int value, int size);

        public static IntPtr Handle(Window window)
        {
            return new WindowInteropHelper(window).Handle;
        }

        public static void HideFromAltTab(Window window)
        {
            IntPtr handle = Handle(window);
            SetWindowLong(
                handle, ExtendedStyle, GetWindowLong(handle, ExtendedStyle) | ToolWindow);
        }

        /// <summary>Above the other windows, without keeping it there.</summary>
        public static void Raise(Window window)
        {
            IntPtr handle = Handle(window);
            SetWindowPos(handle, topmost, 0, 0, 0, 0, NoSizeNoMoveNoActivate);
            if (!window.Topmost)
                SetWindowPos(handle, notTopmost, 0, 0, 0, 0, NoSizeNoMoveNoActivate);
        }

        /// <summary>The bar with the title is dark or light, as the theme is.</summary>
        public static void ColorTitleBar(Window window)
        {
            IntPtr handle = Handle(window);
            int dark = Ink.Dark ? 1 : 0;
            if (handle != IntPtr.Zero)
                DwmSetWindowAttribute(handle, DarkMode, ref dark, sizeof(int));
        }
    }

    class WidgetWindow : Window
    {
        const double SnapsWithin = 9, DragStartsAfter = 5; // in units of WPF
        const double Step = 12, FineStep = 1;

        public readonly Face Face;
        readonly ToolTip tip = new ToolTip { Placement = PlacementMode.Mouse };

        /// <summary>Where the mouse and the window were when the button went down.</summary>
        Point grab, from;
        bool held, moved;
        bool closesForGood;

        public WidgetWindow(Face face)
        {
            Face = face;
            Title = face.Title;
            Content = face;
            WindowStyle = WindowStyle.None;
            AllowsTransparency = true;
            Background = Brushes.Transparent;
            ResizeMode = ResizeMode.NoResize;
            ShowInTaskbar = false;
            ShowActivated = false;
            SizeToContent = SizeToContent.WidthAndHeight;
            Focusable = true;
            FocusVisualStyle = null;
            ContextMenu = new ContextMenu(); // without one it does not open; filled when it does
            AutomationProperties.SetName(this, face.Title);
            face.ToolTip = tip;
            face.Cursor = Cursors.Hand;
            ToolTipService.SetInitialShowDelay(face, 450);
            ToolTipService.SetShowDuration(face, 30000);
            ApplySettings();
        }

        public void ApplySettings()
        {
            Face.Zoom = Settings.Size;
            Face.InvalidateMeasure();
            Face.InvalidateVisual();
            Opacity = Settings.Opacity;
            Topmost = Settings.OnTop;
        }

        public void Refresh()
        {
            Face.Refresh();
            if (IsMouseOver)
                RefreshTip();
        }

        void RefreshTip()
        {
            string text = Face.Say(Face.Pointer);
            if (!Equals(tip.Content, text))
                tip.Content = text;
        }

        public void MoveTo(Point place)
        {
            Left = place.X;
            Top = place.Y;
        }

        /// <summary>This is its place from now on, also the next time.</summary>
        public void Remember()
        {
            Settings.Spot spot = Settings.Of(Face.Id);
            spot.X = Left;
            spot.Y = Top;
            Settings.Save();
        }

        public void CloseForGood()
        {
            closesForGood = true;
            Close();
        }

        protected override void OnSourceInitialized(EventArgs e)
        {
            base.OnSourceInitialized(e);
            Native.HideFromAltTab(this);
        }

        /// <summary>Alt+F4 hides one widget, as its menu does. Windows is still closing it here and
        /// lets nobody close it once more, so that comes a moment later.</summary>
        protected override void OnClosing(CancelEventArgs e)
        {
            base.OnClosing(e);
            if (Program.Leaving || closesForGood)
                return;
            e.Cancel = true;
            Dispatcher.BeginInvoke(new Action(() => Desk.Set(Face.Id, false)));
        }

        protected override void OnContextMenuOpening(ContextMenuEventArgs e)
        {
            ContextMenu = Menus.For(this);
            base.OnContextMenuOpening(e);
        }

        // -- the mouse

        protected override void OnMouseLeftButtonDown(MouseButtonEventArgs e)
        {
            base.OnMouseLeftButtonDown(e);
            if (e.ClickCount == 2 && !Face.Presses)
            {
                LetGo();
                Feed.OpenBoard(Face.Part);
                return;
            }
            grab = OnScreen(e);
            from = new Point(Left, Top);
            held = true;
            moved = false;
            CaptureMouse();
        }

        protected override void OnMouseMove(MouseEventArgs e)
        {
            base.OnMouseMove(e);
            if (held && e.LeftButton != MouseButtonState.Pressed)
                LetGo(); // it was released where this window did not see it
            if (held)
            {
                Drag(OnScreen(e));
                return;
            }
            Point at = e.GetPosition(Face);
            Face.Pointer = new Point(at.X / Face.Zoom, at.Y / Face.Zoom);
            RefreshTip();
            Face.InvalidateVisual();
        }

        protected override void OnMouseLeftButtonUp(MouseButtonEventArgs e)
        {
            base.OnMouseLeftButtonUp(e);
            bool clicked = held && !moved;
            LetGo();
            if (clicked && Face.Presses)
                Face.Press();
        }

        protected override void OnLostMouseCapture(MouseEventArgs e)
        {
            base.OnLostMouseCapture(e);
            LetGo();
        }

        protected override void OnMouseLeave(MouseEventArgs e)
        {
            base.OnMouseLeave(e);
            Face.Pointer = null;
            Face.InvalidateVisual();
        }

        void LetGo()
        {
            if (!held)
                return;
            held = false;
            ReleaseMouseCapture();
            if (!moved)
                return;
            Desk.Touch();
            Remember();
        }

        Point OnScreen(MouseEventArgs e)
        {
            Point pixels = PointToScreen(e.GetPosition(this));
            return PresentationSource.FromVisual(this)
                .CompositionTarget.TransformFromDevice.Transform(pixels);
        }

        void Drag(Point now)
        {
            Vector way = now - grab;
            if (Settings.Locked || !moved && way.Length < DragStartsAfter)
                return;
            moved = true;
            tip.IsOpen = false;
            MoveTo(Beside(from + way, Desk.Area(now)));
        }

        /// <summary>The nearest place that lines up with the edges of the screen or of another
        /// widget; the same place when none is near, or with Alt.</summary>
        internal Point Beside(Point to, Rect area)
        {
            var xs = new List<double>
            {
                area.Left + Desk.Edge,
                area.Right - Desk.Edge - ActualWidth
            };
            var ys = new List<double>
            {
                area.Top + Desk.Edge,
                area.Bottom - Desk.Edge - ActualHeight
            };
            foreach (WidgetWindow other in Desk.Open.Where(w => w != this))
            {
                double right = other.Left + other.ActualWidth;
                double bottom = other.Top + other.ActualHeight;
                xs.Add(other.Left);
                xs.Add(right - ActualWidth);
                xs.Add(right + Desk.Gap);
                xs.Add(other.Left - Desk.Gap - ActualWidth);
                ys.Add(other.Top);
                ys.Add(bottom - ActualHeight);
                ys.Add(bottom + Desk.Gap);
                ys.Add(other.Top - Desk.Gap - ActualHeight);
            }
            return new Point(Snap(to.X, xs), Snap(to.Y, ys));
        }

        static double Snap(double to, List<double> lines)
        {
            if ((Keyboard.Modifiers & ModifierKeys.Alt) != 0)
                return to;
            double nearest = lines.OrderBy(line => Math.Abs(line - to)).First();
            return Math.Abs(nearest - to) <= SnapsWithin ? nearest : to;
        }

        // -- the keyboard

        protected override void OnKeyDown(KeyEventArgs e)
        {
            base.OnKeyDown(e);
            if (e.Key == Key.Enter || e.Key == Key.Space)
            {
                e.Handled = true;
                if (Face.Presses)
                    Face.Press();
                else
                    Feed.OpenBoard(Face.Part);
                return;
            }
            Vector way = WayOf(e.Key);
            if (way.Length == 0 || Settings.Locked)
                return;
            e.Handled = true;
            bool fine = (Keyboard.Modifiers & ModifierKeys.Shift) != 0;
            MoveTo(new Point(Left, Top) + way * (fine ? FineStep : Step));
            Desk.Touch();
            Remember();
        }

        static Vector WayOf(Key key)
        {
            switch (key)
            {
                case Key.Left:
                    return new Vector(-1, 0);
                case Key.Right:
                    return new Vector(1, 0);
                case Key.Up:
                    return new Vector(0, -1);
                case Key.Down:
                    return new Vector(0, 1);
                default:
                    return new Vector();
            }
        }
    }

    /// <summary>All the widgets that are on the screen.</summary>
    static class Desk
    {
        /// <summary>Between a widget and the edge of the screen, and between two widgets.</summary>
        public const double Edge = 16, Gap = 12;

        const double Column = 360;

        /// <summary>Two widgets that are narrower than this share one line.</summary>
        const double Half = 180;

        static readonly Dictionary<string, WidgetWindow> windows =
            new Dictionary<string, WidgetWindow>();

        public static IEnumerable<WidgetWindow> Open { get { return windows.Values; } }

        /// <summary>The person showed, hid or resized something here.</summary>
        public static event Action Altered;

        /// <summary>The first time, until somebody chooses something: the size and the places
        /// follow what this PC turns out to have.</summary>
        static bool untouched;

        public static void Touch()
        {
            untouched = false;
        }

        // -- which of them are shown

        public static void Begin()
        {
            untouched = Settings.Fresh;
            ShowWanted();
        }

        static void ShowWanted()
        {
            if (untouched)
            {
                Settings.Size = SizeFor(Face.All(), MainArea);
                foreach (string id in Pc.Order)
                    Settings.Of(id).X = Settings.Of(id).Y = null;
            }
            foreach (string id in Pc.Order.Where(Pc.Has))
                if (Settings.Of(id).On)
                    Show(id);
            UpdateWanted();
        }

        public static void Set(string id, bool on)
        {
            Set(new[] { id }, on);
        }

        public static void ShowAll(bool on)
        {
            Set(Pc.Order.Where(Pc.Has), on);
        }

        static void Set(IEnumerable<string> ids, bool on)
        {
            Touch();
            foreach (string id in ids)
            {
                Settings.Of(id).On = on;
                if (on)
                    Show(id);
                else
                    Drop(id);
            }
            Settings.Save();
            UpdateWanted();
            Feed.Soon();
            if (Altered != null)
                Altered();
        }

        /// <summary>After another language, another theme, or another list of parts: every widget
        /// is made again, in its place.</summary>
        public static void Again()
        {
            foreach (string id in windows.Keys.ToList())
                Drop(id);
            ShowWanted();
            Feed.Soon();
        }

        static void Show(string id)
        {
            if (windows.ContainsKey(id) || !Pc.Has(id))
                return;
            Face face = Face.TryMake(id);
            if (face == null)
                return;
            Log.Try("the widget " + id, () =>
            {
                var window = new WidgetWindow(face);
                face.Refresh();
                face.Measure(new Size(5000, 5000));
                Place(window);
                windows[id] = window;
                window.Show();
            });
        }

        static void Drop(string id)
        {
            WidgetWindow window;
            if (!windows.TryGetValue(id, out window))
                return;
            windows.Remove(id);
            window.CloseForGood();
        }

        /// <summary>Tells the feed which readings somebody looks at.</summary>
        public static void UpdateWanted()
        {
            lock (Feed.Wanted)
            {
                Feed.Wanted.Clear();
                Feed.Wanted.UnionWith(windows.Keys);
                if (Panel.Current != null)
                    Feed.Wanted.UnionWith(Pc.Order.Where(Pc.Has));
            }
        }

        // -- all of them together

        public static void Refresh()
        {
            foreach (WidgetWindow window in windows.Values)
                Log.Try("the widget " + window.Face.Id, window.Refresh);
        }

        public static void Turn()
        {
            foreach (Fans fans in windows.Values.Select(w => w.Face).OfType<Fans>())
                if (fans.Moves)
                    fans.Turn();
        }

        public static void ApplySettings()
        {
            foreach (WidgetWindow window in windows.Values)
                window.ApplySettings();
            Settings.Save();
        }

        public static void Resize(double size)
        {
            Touch();
            Settings.Size = size;
            ApplySettings();
            foreach (WidgetWindow window in windows.Values)
                window.UpdateLayout();
            Arrange();
            if (Altered != null)
                Altered();
        }

        /// <summary>Above the other windows, without keeping them there.</summary>
        public static void Raise()
        {
            foreach (WidgetWindow window in windows.Values)
                Native.Raise(window);
        }

        // -- where they stand

        /// <summary>The part of a screen that no taskbar covers, in units of WPF.</summary>
        static Rect AreaOf(Forms.Screen screen)
        {
            Gdi.Rectangle area = screen.WorkingArea;
            return new Rect(area.X / Ink.Dpi, area.Y / Ink.Dpi, area.Width / Ink.Dpi,
                area.Height / Ink.Dpi);
        }

        public static Rect Area(Point at)
        {
            return AreaOf(Forms.Screen.FromPoint(
                new Gdi.Point((int)(at.X * Ink.Dpi), (int)(at.Y * Ink.Dpi))));
        }

        static Rect MainArea { get { return AreaOf(Forms.Screen.PrimaryScreen); } }

        /// <summary>In its saved place. When that is on a screen that is not connected now, the
        /// widget waits in a free place, and the saved one stays saved until the screen is
        /// back.</summary>
        static void Place(WidgetWindow window)
        {
            Settings.Spot spot = Settings.Of(window.Face.Id);
            bool hasPlace = spot.X != null && spot.Y != null;
            if (hasPlace && IsOnAScreen(window.Face))
            {
                window.MoveTo(new Point(spot.X.Value, spot.Y.Value));
                return;
            }
            window.MoveTo(FreePlace(window.Face));
            if (!hasPlace)
                window.Remember();
        }

        /// <summary>A screen was connected or taken away. First the widgets that can be in their
        /// own places, and then the others, in what is left free.</summary>
        public static void Settle()
        {
            foreach (WidgetWindow window in
                windows.Values.OrderByDescending(w => IsOnAScreen(w.Face)).ToList())
                Place(window);
        }

        /// <summary>Is enough of the saved place on one of the screens, so that the mouse can catch
        /// the widget?</summary>
        static bool IsOnAScreen(Face face)
        {
            const double LeastWidth = 60, LeastHeight = 40;
            Settings.Spot spot = Settings.Of(face.Id);
            if (spot.X == null || spot.Y == null)
                return false;
            var place = new Rect(
                spot.X.Value, spot.Y.Value, face.W * Settings.Size, face.H * Settings.Size);
            return Forms.Screen.AllScreens.Any(screen =>
            {
                Rect seen = Rect.Intersect(AreaOf(screen), place);
                return !seen.IsEmpty && seen.Width > LeastWidth && seen.Height > LeastHeight;
            });
        }

        /// <summary>For the first time: the normal size, or the small one on a screen that has no
        /// room for all of them in the normal one.</summary>
        internal static double SizeFor(IEnumerable<Face> faces, Rect area)
        {
            double normal = Panel.Sizes["normal"];
            // the same screen, without an end to the left
            var endless = new Rect(area.Right - 1e6, area.Top, 1e6, area.Height);
            bool fits = Plan(faces, endless, normal).Values.All(at => at.X >= area.Left);
            return fits ? normal : Panel.Sizes["small"];
        }

        /// <summary>Columns from the right edge of the screen, from top to bottom; two dials share
        /// one line. When the screen is full, the last columns stand on each other at its left
        /// edge: there the mouse can catch them.</summary>
        internal static Dictionary<string, Point> Plan(
            IEnumerable<Face> faces, Rect area, double scale)
        {
            double column = Column * scale;
            double right = area.Right - Edge, y = area.Top + Edge;
            var places = new Dictionary<string, Point>();
            bool halfIsFree = false;
            foreach (Face face in faces)
            {
                double width = face.W * scale, height = face.H * scale;
                bool isHalf = face.W < Half;
                double atLeft = right - column, atRight = right - width;
                if (halfIsFree && isHalf)
                {
                    places[face.Id] = new Point(atRight, y - height - Gap);
                    halfIsFree = false;
                    continue;
                }
                bool columnIsEmpty = y <= area.Top + Edge;
                if (y + height > area.Bottom - Edge && !columnIsEmpty)
                {
                    right = Math.Max(right - column - Edge, area.Left + Edge + column);
                    y = area.Top + Edge;
                    atLeft = right - column;
                    atRight = right - width;
                }
                halfIsFree = isHalf;
                places[face.Id] = new Point(isHalf ? atLeft : atRight, y);
                y += height + Gap;
            }
            return places;
        }

        /// <summary>Its place in the plan of all the widgets, or else the first one from the right
        /// that covers no other widget.</summary>
        static Point FreePlace(Face face)
        {
            const double StepX = 24, StepY = 12;
            Rect area = MainArea;
            double width = face.W * Settings.Size, height = face.H * Settings.Size;
            List<Rect> taken = windows.Values.Where(w => w.Face.Id != face.Id)
                .Select(w => new Rect(
                    w.Left, w.Top, w.Face.W * w.Face.Zoom, w.Face.H * w.Face.Zoom))
                .ToList();
            Func<Point, bool> isFree = at =>
            {
                var place = new Rect(at.X + 2, at.Y + 2, width - 4, height - 4);
                return !taken.Any(place.IntersectsWith);
            };
            Point planned = Plan(Face.All(), area, Settings.Size)[face.Id];
            if (isFree(planned))
                return planned;
            for (double x = area.Right - Edge - width; x >= area.Left; x -= StepX)
                for (double y = area.Top + Edge; y + height <= area.Bottom - Edge; y += StepY)
                    if (isFree(new Point(x, y)))
                        return new Point(x, y);
            return planned;
        }

        /// <summary>All of them at the side of the main screen, as the first time.</summary>
        public static void Arrange()
        {
            IEnumerable<Face> shown =
                Pc.Order.Where(windows.ContainsKey).Select(id => windows[id].Face);
            Dictionary<string, Point> places = Plan(shown, MainArea, Settings.Size);
            foreach (WidgetWindow window in windows.Values)
            {
                window.MoveTo(places[window.Face.Id]);
                window.Remember();
            }
        }
    }
}
