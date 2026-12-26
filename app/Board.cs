// The thermal camera: the 3D model of this PC as a picture, put together from the parts that this
// PC has, and the heat of each sensor in its place.
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text;
using System.Windows;
using System.Windows.Media;
using System.Windows.Media.Imaging;

namespace ThisIsWarm
{
    /// <summary>Heat is drawn only around the sensors, and nothing is invented between
    /// them.</summary>
    class BoardFace : Face
    {
        /// <summary>A sensor in its place on the picture.</summary>
        class Pin
        {
            public string Id, Name;
            public double? Temp;
            public Point At;

            /// <summary>How far its heat is drawn.</summary>
            public double Reach;

            /// <summary>The plate with the number.</summary>
            public Size Plate;
            public bool IsBig;
        }

        /// <summary>Which places get a number, the important ones first. One that would cover
        /// another is only in the tooltip.</summary>
        static readonly string[] order =
        {
            "cpu", "gpu", "m2", "sata", "m2b", "vrm", "pch", "pcie", "sys1", "sys2", "igpu",
            "gpu_mem"
        };

        /// <summary>How far the heat of a part is drawn, in pixels of the picture.</summary>
        static readonly Dictionary<string, double> reach = new Dictionary<string, double>
        {
            { "cpu", 138 },
            { "gpu", 276 },
            { "sata", 180 },
            { "m2", 138 },
            { "m2b", 138 },
            { "vrm", 132 }
        };
        const double OtherReach = 102;

        const double Tallest = 300, PictureTop = 8;

        /// <summary>The current picture, for every widget and for the control centre.</summary>
        static BoardPicture made;

        List<Pin> pins = new List<Pin>();

        /// <summary>From the picture to the widget.</summary>
        double scale = 1, left;

        public BoardFace() : base("board", L.T("Thermal camera"),
            L.T("A 3D model of the PC, with the heat of every part in its place"), "map")
        {
            H = 240;
            if (IsGeneral)
                About = L.T(
                    "A general picture of such a PC, with the heat of every part in its place");
            Refresh();
        }

        /// <summary>A picture of such a PC, and not of this board or a person's own
        /// model.</summary>
        static bool IsGeneral
        {
            get
            {
                return Feed.Known != null
                    && !J.Yes(Feed.Known, "pc", "picture_is_this_board")
                    && !J.Yes(Feed.Known, "pc", "picture_is_own");
            }
        }

        /// <summary>The picture and its parts, such as desktop|base,gpu,m2. It is kept, so that the
        /// picture is there also before the first reading.</summary>
        static string Wanted()
        {
            object now = Feed.Known;
            string model = J.Text(now, "pc", "picture");
            if (model == null)
                return Settings.Picture;
            var parts = new List<string> { "base" };
            var places = J.Get(now, "pc", "parts") as Dictionary<string, object>;
            if (places != null)
                parts.AddRange(new[] { "m2", "m2b", "sata" }.Where(places.ContainsValue));
            if (J.List(now, "gpus").Any(gpu => !J.Yes(gpu, "integrated")))
                parts.Add("gpu");
            return model + "|" + string.Join(",", parts);
        }

        public override void Refresh()
        {
            string wanted = Wanted();
            if (wanted != null)
                Get(wanted);
            if (made != null)
            {
                Rect crop = made.Crop;
                scale = Math.Min(W / crop.Width, Tallest / crop.Height);
                left = (W - crop.Width * scale) / 2;
                SetHeight(Math.Ceiling(PictureTop + crop.Height * scale) + 2);
                pins = FindPins();
            }
            base.Refresh();
        }

        /// <summary>Puts the picture together when it is not the one that is there.</summary>
        static void Get(string wanted)
        {
            if (wanted != Settings.Picture)
            {
                Settings.Picture = wanted;
                Settings.Save();
            }
            string[] names = wanted.Split('|');
            string folder = Wear.ModelFolder(names[0]);
            if (folder == null)
                return;
            string source = string.Join("|", wanted, folder, Ink.Bg, Ink.Axis, Ink.White,
                File.GetLastWriteTimeUtc(Path.Combine(folder, "widget.json")).Ticks);
            if (made == null || made.Source != source)
                made = BoardPicture.Make(folder, names[1].Split(','), source);
        }

        protected override string Look()
        {
            string numbers = string.Join("|", pins.Select(pin => pin.Id + Ink.Digits(pin.Temp)));
            return (made == null ? "" : made.Source) + numbers;
        }

        // -- where the sensors are

        /// <summary>From a point of the picture to one of the widget, and never so near the edge
        /// that the number would be cut.</summary>
        Point OnWidget(Point at)
        {
            double x = left + (at.X - made.Crop.X) * scale;
            double y = PictureTop + (at.Y - made.Crop.Y) * scale;
            return new Point(Math.Max(26, Math.Min(W - 26, x)),
                Math.Max(PictureTop + 14, Math.Min(H - 16, y)));
        }

        Pin NewPin(string part, string id, string name, double? temp, Point at)
        {
            double far;
            if (!reach.TryGetValue(part, out far))
                far = OtherReach;
            bool isBig = part == "cpu" || part == "gpu";
            return new Pin
            {
                Id = id,
                Name = name,
                Temp = Feed.Now == null ? null : temp,
                Reach = far * scale,
                IsBig = isBig,
                Plate = isBig ? new Size(48, 28) : new Size(38, 23),
                At = OnWidget(at)
            };
        }

        /// <summary>The sensor of every part, and of them those that have room for a
        /// number.</summary>
        List<Pin> FindPins()
        {
            Dictionary<string, Pin> found = FindParts(Feed.Now ?? Feed.Known);
            var shown = new List<Pin>();
            foreach (string part in order.Where(found.ContainsKey))
            {
                Pin pin = found[part];
                bool hasNumber = pin.Temp != null || pin.Id == "cpu" || Feed.Now == null;
                if (hasNumber && !shown.Any(other => Cover(other, pin)))
                    shown.Add(pin);
            }
            return shown;
        }

        static bool Cover(Pin a, Pin b)
        {
            const double Between = 3;
            return Math.Abs(a.At.X - b.At.X) <= (a.Plate.Width + b.Plate.Width) / 2 + Between
                && Math.Abs(a.At.Y - b.At.Y) <= (a.Plate.Height + b.Plate.Height) / 2 + Between;
        }

        /// <summary>One sensor for every part, by the name of the part.</summary>
        Dictionary<string, Pin> FindParts(object now)
        {
            var found = new Dictionary<string, Pin>();
            double? cpu = J.Num(now, "cpu", "temp_max", "value");
            Point? package = made.Place("pkg") ?? made.Place("cpu_board");
            if (package != null)
                found["cpu"] = NewPin("cpu", "cpu", L.T("CPU"), cpu, package.Value);
            bool isOwn = J.Yes(now, "pc", "picture_is_own");
            foreach (object sensor in J.List(now, "heat"))
            {
                string id = J.Text(sensor, "id");
                string part = J.Text(now, "pc", "parts", id) ?? id;
                bool isTheCpu = id == "pkg" || id == "cpu_board" && cpu != null;
                if (isTheCpu || !order.Contains(part) || found.ContainsKey(part))
                    continue;
                // a person's own model knows its places better than the file of the board does
                Point? at = isOwn ? made.Place(part) : null;
                at = at ?? made.OnBoard(J.List(now, "pc", "at", id)) ?? made.Place(part);
                if (at != null)
                    found[part] = NewPin(
                        part, id, J.Text(sensor, "name"), J.Num(sensor, "temp"), at.Value);
            }
            return found;
        }

        // -- drawing

        protected override void Draw(DrawingContext dc)
        {
            if (made == null)
            {
                Ink.Slab(dc, 0, 0, W, H, 22, Ink.Card);
                string why = Feed.Online
                    ? L.T("Waiting for the first reading…")
                    : L.T("The monitor is off");
                Ink.Text(dc, why, W / 2, H / 2 + 5, 14, Ink.Soft, 0);
                return;
            }
            var box = new Rect(
                left, PictureTop, made.Crop.Width * scale, made.Crop.Height * scale);
            RenderOptions.SetBitmapScalingMode(this, BitmapScalingMode.HighQuality);
            dc.DrawImage(made.Image, box);
            DrawHeat(dc, box);
            Pin pointed = Pointer == null ? null : Near(Pointer.Value);
            foreach (Pin pin in pins)
                DrawNumber(dc, pin, pin == pointed);
        }

        /// <summary>Only on the picture itself, and not on the desktop around it.</summary>
        void DrawHeat(DrawingContext dc, Rect box)
        {
            var mask = new ImageBrush(made.Image)
            {
                ViewportUnits = BrushMappingMode.Absolute,
                Viewport = box,
                Stretch = Stretch.Fill
            };
            mask.Freeze();
            dc.PushOpacityMask(mask);
            foreach (Pin pin in pins.Where(pin => pin.Temp != null))
                dc.DrawEllipse(Glow(pin.Temp.Value), null, pin.At, pin.Reach, pin.Reach * .86);
            dc.Pop();
        }

        /// <summary>The warmer, the stronger.</summary>
        static Brush Glow(double temp)
        {
            const double Coldest = 20, Hottest = 70, Weakest = .35;
            Color color = Ink.Heat(temp + 6);
            double strength = Math.Max(
                Weakest, Math.Min(1, (temp - Coldest) / (Hottest - Coldest)));
            var glow = new RadialGradientBrush();
            Action<double, double> stop = (at, opacity) => glow.GradientStops.Add(new GradientStop(
                Color.FromArgb((byte)(255 * opacity * strength), color.R, color.G, color.B), at));
            stop(0, .92);
            stop(.35, .72);
            stop(.7, .28);
            stop(1, 0);
            glow.Freeze();
            return glow;
        }

        static void DrawNumber(DrawingContext dc, Pin pin, bool isPointed)
        {
            Color back = pin.Temp == null ? Ink.Tube : Ink.Heat(pin.Temp.Value);
            Color text = pin.Temp == null ? Ink.Soft : Ink.Over(back);
            Pen edge = isPointed ? Ink.Stroke(Ink.Ice, 2.5) : Ink.Stroke(Ink.Bg, 1.5);
            double radius = pin.Plate.Height / 2;
            dc.DrawRoundedRectangle(Ink.Fill(back), edge,
                new Rect(pin.At - new Vector(pin.Plate.Width / 2, radius), pin.Plate), radius,
                radius);
            Ink.Text(dc, Ink.Deg(pin.Temp), pin.At.X + 1, pin.At.Y + (pin.IsBig ? 7 : 5.5),
                pin.IsBig ? 20 : 15.5, text, 0, true, true, true);
        }

        /// <summary>The sensor that the mouse is on, or null.</summary>
        Pin Near(Point mouse)
        {
            const double Within = 34;
            return pins.Where(pin => (pin.At - mouse).Length < Within)
                .OrderBy(pin => (pin.At - mouse).Length)
                .FirstOrDefault();
        }

        public override string Say(Point? at)
        {
            Pin pointed = at == null ? null : Near(at.Value);
            if (pointed != null)
                return pointed.Name + ": " + Ink.Deg(pointed.Temp);
            var lines = new List<string>
            {
                L.T("CPU") + ": " + Ink.Deg(N("cpu", "temp_max", "value"))
            };
            foreach (object sensor in J.List(V("heat")))
                if (J.Text(sensor, "id") != "pkg")
                    lines.Add(J.Text(sensor, "name") + ": " + Ink.Deg(J.Num(sensor, "temp")));
            if (IsGeneral)
                lines.Add(L.T("The picture is of such a PC in general, not of this board."));
            return string.Join("\n", lines);
        }
    }

    /// <summary>The 3D model, drawn from its layers in the colours of the theme.</summary>
    class BoardPicture
    {
        const int BytesPerPixel = 4; // blue, green, red, opacity

        /// <summary>What it was made of, so that it is made again only when that changes.</summary>
        public string Source;
        public BitmapSource Image;

        /// <summary>The part of the whole model that the image shows, in its pixels.</summary>
        public Rect Crop;

        /// <summary>widget.json of the model.</summary>
        object info;

        /// <summary>One part of the PC, and where it is on the model.</summary>
        class Layer
        {
            public int X, Y, Width, Height;
            public byte[] Pixels;
        }

        /// <summary>Null when the files of the model cannot be read.</summary>
        public static BoardPicture Make(string folder, string[] parts, string source)
        {
            BoardPicture picture = null;
            Log.Try("the picture of the PC", () => picture = Compose(folder, parts, source));
            return picture;
        }

        static BoardPicture Compose(string folder, string[] parts, string source)
        {
            object info = J.Parse(
                File.ReadAllText(Path.Combine(folder, "widget.json"), Encoding.UTF8));
            var layers = new List<Layer>();
            foreach (string part in parts)
            {
                double[] place = Numbers(J.List(info, "layers", part));
                if (place.Length == 4) // or else the model has no such part
                    layers.Add(ReadLayer(Path.Combine(folder, "widget-" + part + ".png"), place));
            }
            if (layers.Count == 0)
                return null;
            Rect crop = Rect.Empty;
            foreach (Layer layer in layers)
                crop.Union(new Rect(layer.X, layer.Y, layer.Width, layer.Height));
            int width = (int)crop.Width, height = (int)crop.Height;
            var pixels = new byte[width * height * BytesPerPixel];
            byte[] tint = Tint();
            foreach (Layer layer in layers)
                Paint(layer, tint, pixels, width, layer.X - (int)crop.X, layer.Y - (int)crop.Y);
            BitmapSource image = BitmapSource.Create(width, height, 96, 96, PixelFormats.Pbgra32,
                null, pixels, width * BytesPerPixel);
            image.Freeze();
            return new BoardPicture { Source = source, Image = image, Crop = crop, info = info };
        }

        static double[] Numbers(object[] list)
        {
            return Array.ConvertAll(list, item => J.Num(item) ?? 0);
        }

        static Layer ReadLayer(string path, double[] place)
        {
            using (FileStream file = File.OpenRead(path))
            {
                var decoder = new PngBitmapDecoder(
                    file, BitmapCreateOptions.None, BitmapCacheOption.OnLoad);
                var image = new FormatConvertedBitmap(
                    decoder.Frames[0], PixelFormats.Bgra32, null, 0);
                int stride = image.PixelWidth * BytesPerPixel;
                var pixels = new byte[stride * image.PixelHeight];
                image.CopyPixels(pixels, stride, 0);
                return new Layer
                {
                    X = (int)Math.Round(place[0]),
                    Y = (int)Math.Round(place[1]),
                    Width = image.PixelWidth,
                    Height = image.PixelHeight,
                    Pixels = pixels
                };
            }
        }

        /// <summary>Puts a layer over what is there already, its left upper corner at x0, y0. The
        /// colour of a pixel is mostly that of the theme for how light it is, and a part of it is
        /// its own.</summary>
        static void Paint(Layer layer, byte[] tint, byte[] onto, int width, int x0, int y0)
        {
            const int OfTheme = 68, OfItself = 32; // in percent
            for (int y = 0; y < layer.Height; y++)
            {
                int from = y * layer.Width * BytesPerPixel;
                int to = ((y + y0) * width + x0) * BytesPerPixel;
                int end = from + layer.Width * BytesPerPixel;
                for (; from < end; from += BytesPerPixel, to += BytesPerPixel)
                {
                    int opacity = layer.Pixels[from + 3];
                    if (opacity == 0)
                        continue;
                    byte blue = layer.Pixels[from];
                    byte green = layer.Pixels[from + 1];
                    byte red = layer.Pixels[from + 2];
                    int light = (blue * 29 + green * 150 + red * 77) >> 8;
                    for (int i = 0; i < 3; i++)
                    {
                        int color = (tint[light * 3 + i] * OfTheme
                            + layer.Pixels[from + i] * OfItself) / 100;
                        onto[to + i] = (byte)(
                            (color * opacity + onto[to + i] * (255 - opacity)) / 255);
                    }
                    onto[to + 3] = (byte)(opacity + onto[to + 3] * (255 - opacity) / 255);
                }
            }
        }

        /// <summary>A colour for every lightness from 0 to 255, each as blue, green, red. They go
        /// from dark to light in the colours of the theme, so that only a temperature is
        /// warm.</summary>
        static byte[] Tint()
        {
            Color dark = Ink.Dark ? Ink.Mix(Ink.Bg, Colors.Black, .12) : Ink.Deep;
            Color light = Ink.Dark
                ? Ink.Mix(Ink.White, Ink.Axis, .12)
                : Ink.Mix(Ink.Pale, Colors.White, .4);
            Color middle = Ink.Mix(Ink.Axis, light, Ink.Dark ? .08 : .3);
            int[] at = { 0, 60, 130, 255 };
            Color[] colors = { dark, Ink.Mix(dark, middle, .42), middle, light };
            var tint = new byte[256 * 3];
            int next = 1;
            for (int i = 0; i < 256; i++)
            {
                if (i >= at[next] && next < at.Length - 1)
                    next++;
                Color color = Ink.Mix(colors[next - 1], colors[next],
                    (i - at[next - 1]) / (double)(at[next] - at[next - 1]));
                tint[i * 3] = color.B;
                tint[i * 3 + 1] = color.G;
                tint[i * 3 + 2] = color.R;
            }
            return tint;
        }

        // -- places on it

        /// <summary>Where the model itself has this part, in pixels, or null.</summary>
        public Point? Place(string part)
        {
            double[] at = Numbers(J.List(info, "at", part));
            if (at.Length != 2)
                return null;
            return new Point(at[0], at[1]);
        }

        /// <summary>A place on the board as two shares of its width and height, as in a board file,
        /// to a point of the picture: "board" is the matrix of that view.</summary>
        public Point? OnBoard(object[] shares)
        {
            double[] m = Numbers(J.List(info, "board"));
            double[] at = Numbers(shares);
            if (at.Length != 2 || m.Length != 9)
                return null;
            double depth = m[6] * at[0] + m[7] * at[1] + 1;
            return new Point((m[0] * at[0] + m[1] * at[1] + m[2]) / depth,
                (m[3] * at[0] + m[4] * at[1] + m[5]) / depth);
        }
    }
}
