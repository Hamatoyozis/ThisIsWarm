// Colours, type and small drawing helpers. The colours come from the chosen theme (Wear.cs); only a
// temperature gets a colour of the heat scale.
using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Windows;
using System.Windows.Media;

namespace ThisIsWarm
{
    static class Ink
    {
        public static Color Bg, Card, Lift, Tube, Line, Axis, White, Soft, Ice, Cpu, Gpu, Ram, Hot,
            Warn;

        /// <summary>The heat scale: at steps[i] degrees the colour is iron[i].</summary>
        static double[] steps = { 25, 100 };
        static Color[] iron = { Colors.Gray, Colors.White };

        const int MostBrushes = 900; // the colours of heat are many, and not all of them come again
        static readonly Dictionary<Color, Brush> brushes = new Dictionary<Color, Brush>();

        static readonly FontFamily numbers = new FontFamily("Bahnschrift, Segoe UI");
        static readonly FontFamily words = new FontFamily("Segoe UI");

        /// <summary>Pixels of the screen for one unit of WPF.</summary>
        public static double Dpi = 1.25;

        /// <summary>Puts on a theme that Wear has checked.</summary>
        public static void Wear(object theme)
        {
            Func<string, Color> color = name => Parse(J.Text(theme, "colors", name));
            Bg = color("bg");
            Card = color("card");
            Lift = color("glow");
            Tube = color("tube");
            Line = color("line");
            Axis = color("axis");
            White = color("ink");
            Soft = color("soft");
            Ice = color("accent");
            Cpu = color("cpu");
            Gpu = color("gpu");
            Ram = color("ram");
            Hot = color("bad");
            Warn = color("warn");
            object[][] heat = J.List(theme, "heat").Cast<object[]>().ToArray();
            steps = Array.ConvertAll(heat, step => J.Num(step[0]).Value);
            iron = Array.ConvertAll(heat, step => Parse((string)step[1]));
        }

        // -- colours

        /// <summary>A colour from a theme, such as #e2a63a.</summary>
        public static Color Parse(string hex)
        {
            return (Color)ColorConverter.ConvertFromString(hex);
        }

        public static Color Mix(Color a, Color b, double share)
        {
            Func<byte, byte, byte> between = (from, to) => (byte)(from + (to - from) * share);
            return Color.FromRgb(between(a.R, b.R), between(a.G, b.G), between(a.B, b.B));
        }

        /// <summary>The colour of a temperature: the same scale as in the page.</summary>
        public static Color Heat(double degrees)
        {
            if (degrees <= steps[0])
                return iron[0];
            for (int i = 1; i < steps.Length; i++)
                if (degrees <= steps[i])
                    return Mix(iron[i - 1], iron[i],
                        (degrees - steps[i - 1]) / (steps[i] - steps[i - 1]));
            return iron[iron.Length - 1];
        }

        /// <summary>How light a colour looks, from 0 to 1: the relative luminance of
        /// WCAG.</summary>
        static double Light(Color color)
        {
            Func<byte, double> linear = part =>
            {
                double v = part / 255.0;
                return v <= .04045 ? v / 12.92 : Math.Pow((v + .055) / 1.055, 2.4);
            };
            return .2126 * linear(color.R) + .7152 * linear(color.G) + .0722 * linear(color.B);
        }

        /// <summary>From 1, the same colour, to 21, black on white.</summary>
        public static double Contrast(Color a, Color b)
        {
            double one = Light(a), other = Light(b);
            return (Math.Max(one, other) + .05) / (Math.Min(one, other) + .05);
        }

        public static bool Dark { get { return Light(Bg) < Light(White); } }

        /// <summary>The darkest colour of the theme: its background or its text.</summary>
        public static Color Deep { get { return Dark ? Bg : White; } }

        /// <summary>The lightest colour of the theme: its text or its background.</summary>
        public static Color Pale { get { return Dark ? White : Bg; } }

        /// <summary>The colour of a text on this colour.</summary>
        public static Color Over(Color color)
        {
            return Contrast(color, Deep) >= Contrast(color, Colors.White) ? Deep : Colors.White;
        }

        // -- brushes and pens

        public static Brush Fill(Color color)
        {
            Brush brush;
            if (brushes.TryGetValue(color, out brush))
                return brush;
            brush = new SolidColorBrush(color);
            brush.Freeze();
            if (brushes.Count > MostBrushes)
                brushes.Clear();
            brushes[color] = brush;
            return brush;
        }

        public static Pen Stroke(Color color, double width)
        {
            var pen = new Pen(Fill(color), width)
            {
                StartLineCap = PenLineCap.Round,
                EndLineCap = PenLineCap.Round,
                LineJoin = PenLineJoin.Round
            };
            pen.Freeze();
            return pen;
        }

        /// <summary>The whole scale as a gradient between two heights: cold (25°) at y0, hot (100°)
        /// at y1.</summary>
        public static Brush Iron(double y0, double y1)
        {
            const double Cold = 25, Hottest = 100;
            var scale = new LinearGradientBrush
            {
                MappingMode = BrushMappingMode.Absolute,
                StartPoint = new Point(0, y0),
                EndPoint = new Point(0, y1)
            };
            scale.GradientStops.Add(new GradientStop(Heat(Cold), 0));
            scale.GradientStops.Add(new GradientStop(Heat(Hottest), 1));
            for (int i = 0; i < steps.Length; i++)
                if (steps[i] > Cold && steps[i] < Hottest)
                    scale.GradientStops.Add(
                        new GradientStop(iron[i], (steps[i] - Cold) / (Hottest - Cold)));
            scale.Freeze();
            return scale;
        }

        // -- text

        static FormattedText Layout(
            string text, double size, Color color, bool digits, bool bold, bool narrow)
        {
            var face = new Typeface(digits ? numbers : words, FontStyles.Normal,
                bold ? FontWeights.SemiBold : FontWeights.Normal,
                digits && narrow ? FontStretches.Condensed : FontStretches.Normal);
            return new FormattedText(
                text, L.Culture, FlowDirection.LeftToRight, face, size, Fill(color), Dpi);
        }

        /// <summary>How wide one line of words is.</summary>
        public static double Width(string text, double size, bool bold = false)
        {
            return Layout(text, size, White, false, bold, false).Width;
        }

        /// <summary>Draws one line of text, and answers how wide it is. y is the baseline; side: 1
        /// = x is the right edge, 0 = the middle, -1 = the left edge. A text that is longer than
        /// room ends with three dots.</summary>
        public static double Text(DrawingContext dc, string text, double x, double y, double size,
            Color color, int side, bool bold = false, bool digits = false, bool narrow = false,
            double room = 0, int lines = 1)
        {
            if (string.IsNullOrEmpty(text))
                return 0;
            FormattedText layout = Layout(text, size, color, digits, bold, narrow);
            double width = layout.Width;
            if (room > 0)
            {
                layout.MaxTextWidth = room;
                layout.MaxLineCount = lines;
                layout.Trimming = TextTrimming.CharacterEllipsis;
                width = Math.Min(room, layout.Width);
            }
            double start = x - width * (1 + side) / 2;
            dc.DrawText(layout, new Point(start, y - layout.Baseline));
            return width;
        }

        /// <summary>A number as it is shown: rounded, and a dash when there is none.</summary>
        public static string Digits(double? value)
        {
            if (value == null)
                return "–";
            return Math.Round(value.Value).ToString("0", CultureInfo.InvariantCulture);
        }

        public static string Deg(double? value)
        {
            return value == null ? "–" : Digits(value) + "°";
        }

        /// <summary>A length of time, such as 04:31 or 1:04:31.</summary>
        public static string Span(double seconds)
        {
            TimeSpan time = TimeSpan.FromSeconds(Math.Max(0, seconds));
            if (time.TotalHours < 1)
                return time.ToString(@"mm\:ss");
            return (int)time.TotalHours + time.ToString(@"\:mm\:ss");
        }

        // -- shapes

        /// <summary>The point on a circle at this angle: 0 is on the right, 90 at the
        /// bottom.</summary>
        public static Point On(double cx, double cy, double radius, double degrees)
        {
            double angle = degrees * Math.PI / 180;
            return new Point(cx + radius * Math.Cos(angle), cy + radius * Math.Sin(angle));
        }

        public static Geometry Arc(double cx, double cy, double radius, double from, double to)
        {
            var arc = new StreamGeometry();
            using (StreamGeometryContext path = arc.Open())
            {
                path.BeginFigure(On(cx, cy, radius, from), false, false);
                path.ArcTo(On(cx, cy, radius, to), new Size(radius, radius), 0, to - from > 180,
                    SweepDirection.Clockwise, true, true);
            }
            arc.Freeze();
            return arc;
        }

        /// <summary>The rounded plate that most widgets are written on.</summary>
        public static void Slab(DrawingContext dc, double x, double y, double width, double height,
            double radius, Color fill)
        {
            dc.DrawRoundedRectangle(Fill(fill), Stroke(Line, 1.2),
                new Rect(x + .6, y + .6, width - 1.2, height - 1.2), radius, radius);
        }

        /// <summary>A sign that does not depend on colour: a triangle with a line and a
        /// dot.</summary>
        public static void Alarm(
            DrawingContext dc, double x, double y, double size, Color color, Color sign)
        {
            var triangle = new StreamGeometry();
            using (StreamGeometryContext path = triangle.Open())
            {
                path.BeginFigure(new Point(x + size / 2, y + size * .1), true, true);
                path.LineTo(new Point(x + size, y + size * .92), true, true);
                path.LineTo(new Point(x, y + size * .92), true, true);
            }
            triangle.Freeze();
            double middle = x + size / 2;
            dc.DrawGeometry(Fill(color), Stroke(color, size * .1), triangle);
            dc.DrawLine(Stroke(sign, size * .11), new Point(middle, y + size * .4),
                new Point(middle, y + size * .6));
            dc.DrawEllipse(
                Fill(sign), null, new Point(middle, y + size * .78), size * .065, size * .065);
        }
    }
}
