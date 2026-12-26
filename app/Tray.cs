// The icon beside the clock, and the menus of the program.
using System;
using System.Collections.Generic;
using System.Drawing.Drawing2D;
using System.Drawing.Text;
using System.Linq;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;
using System.Windows.Media;
using Forms = System.Windows.Forms;
using Gdi = System.Drawing;

namespace ThisIsWarm
{
    static class Menus
    {
        static MenuItem Item(string text, Action act, bool isChecked = false)
        {
            var item = new MenuItem { Header = text, IsChecked = isChecked };
            item.Click += (s, e) => act();
            return item;
        }

        static MenuItem Submenu(string text, IEnumerable<MenuItem> items)
        {
            var menu = new MenuItem { Header = text };
            foreach (MenuItem item in items)
                menu.Items.Add(item);
            return menu;
        }

        static IEnumerable<MenuItem> Sizes()
        {
            return Panel.Sizes.Select(size => Item(Panel.SizeName(size.Key),
                () => Desk.Resize(size.Value), Panel.IsSize(size.Value)));
        }

        /// <summary>Every file in lang\ is a language.</summary>
        public static IEnumerable<MenuItem> Languages()
        {
            yield return Item(L.T("As in Windows"), () => Program.Choose("auto", null),
                Wear.Language == "auto");
            foreach (Wear.Entry language in Wear.Languages())
            {
                string id = language.Id;
                yield return Item(
                    language.Name, () => Program.Choose(id, null), Wear.Language == id);
            }
        }

        static MenuItem OnTop()
        {
            return Item(L.T("Always above other windows"), () =>
            {
                Settings.OnTop = !Settings.OnTop;
                Desk.ApplySettings();
                Panel.Sync();
            }, Settings.OnTop);
        }

        static MenuItem Lock()
        {
            return Item(L.T("Lock the places"), () =>
            {
                Settings.Locked = !Settings.Locked;
                Desk.ApplySettings();
                Panel.Sync();
            }, Settings.Locked);
        }

        /// <summary>The menu of one widget.</summary>
        public static ContextMenu For(WidgetWindow widget)
        {
            var menu = new ContextMenu();
            menu.Items.Add(
                Item(L.T("Open the full board"), () => Feed.OpenBoard(widget.Face.Part)));
            menu.Items.Add(Item(L.T("Control centre"), Panel.Open));
            menu.Items.Add(new Separator());
            menu.Items.Add(Submenu(L.T("Size"), Sizes()));
            menu.Items.Add(OnTop());
            menu.Items.Add(Lock());
            menu.Items.Add(new Separator());
            menu.Items.Add(Item(L.T("Hide this widget"), () => Desk.Set(widget.Face.Id, false)));
            return menu;
        }

        /// <summary>The menu of the icon beside the clock.</summary>
        public static ContextMenu ForTray()
        {
            var menu = new ContextMenu();
            menu.Items.Add(Item(L.T("Control centre"), Panel.Open));
            menu.Items.Add(Item(L.T("Open the full board"), () => Feed.OpenBoard(null)));
            if (Pc.Has("measure"))
            {
                MenuItem measure = Item(
                    Feed.Running != null ? L.T("Stop the measurement") : L.T("Start a measurement"),
                    Feed.Measure);
                measure.IsEnabled = Feed.Online && Feed.JobsKnown;
                menu.Items.Add(measure);
            }
            menu.Items.Add(new Separator());
            menu.Items.Add(Item(L.T("Show all the widgets"), () =>
            {
                Desk.ShowAll(true);
                Desk.Raise();
            }));
            menu.Items.Add(Item(L.T("Hide all the widgets"), () => Desk.ShowAll(false)));
            menu.Items.Add(OnTop());
            menu.Items.Add(new Separator());
            if (Wear.Languages().Count > 1)
            {
                menu.Items.Add(Submenu(L.T("Language"), Languages()));
                menu.Items.Add(new Separator());
            }
            menu.Items.Add(Item(
                L.T("Close, and the monitor keeps recording"), () => Program.Leave(false)));
            menu.Items.Add(Item(L.T("Close and stop the monitor"), () => Program.Leave(true)));
            return menu;
        }
    }

    /// <summary>The icon beside the clock is a thermometer by itself: the temperature of the CPU,
    /// on its colour.</summary>
    class Tray : IDisposable
    {
        const int LongestText = 63; // Windows takes no more

        readonly Forms.NotifyIcon icon = new Forms.NotifyIcon();
        readonly Window host;

        /// <summary>What the picture was drawn from, so that it is drawn only when it
        /// changes.</summary>
        string drawn;
        IntPtr handle;

        public Tray(Window host)
        {
            this.host = host;
            Refresh();
            icon.Visible = true;
            icon.MouseClick += (s, e) =>
            {
                if (e.Button != Forms.MouseButtons.Left)
                    OpenMenu();
                else if (Desk.Open.Any())
                    Desk.Raise();
                else
                    Panel.Open();
            };
            icon.MouseDoubleClick += (s, e) =>
            {
                if (e.Button == Forms.MouseButtons.Left)
                    Panel.Open();
            };
        }

        void OpenMenu()
        {
            ContextMenu menu = Menus.ForTray();
            menu.Placement = PlacementMode.Mouse;
            // so that a click elsewhere closes the menu
            Native.SetForegroundWindow(Native.Handle(host));
            menu.IsOpen = true;
        }

        public void Refresh()
        {
            string text = Text();
            if (text.Length > LongestText)
                text = text.Substring(0, LongestText);
            if (icon.Text != text)
                icon.Text = text;

            double? cpu = J.Num(Feed.Now, "cpu", "temp_max", "value");
            Color back = cpu == null ? Ink.Tube : Ink.Heat(cpu.Value);
            string look = Ink.Digits(cpu) + back;
            if (look == drawn)
                return;
            drawn = look;
            Draw(Ink.Digits(cpu), back);
        }

        static string Text()
        {
            if (!Feed.Online)
                return L.T("ThisIsWarm: off");
            double? cpu = J.Num(Feed.Now, "cpu", "temp_max", "value");
            double? load = J.Num(Feed.Now, "cpu", "load_total", "value");
            double? gpu = J.Num(Feed.Now, "gpu", "temp", "value");
            string text = cpu == null && load != null
                ? L.T("CPU load") + " " + Ink.Digits(load) + "%"
                : L.T("CPU") + " " + Ink.Deg(cpu);
            if (gpu != null)
                text += "\n" + L.T("Graphics card") + " " + Ink.Deg(gpu);
            return text;
        }

        void Draw(string number, Color back)
        {
            int size = Forms.SystemInformation.SmallIconSize.Width;
            float letters = size * (number.Length > 2 ? .58f : .78f);
            using (var bitmap = new Gdi.Bitmap(size, size))
            {
                using (Gdi.Graphics graphics = Gdi.Graphics.FromImage(bitmap))
                using (GraphicsPath shape = RoundedSquare(size - .5f, size * .28f))
                using (var fill = new Gdi.SolidBrush(ToGdi(back)))
                using (var ink = new Gdi.SolidBrush(ToGdi(Ink.Over(back))))
                using (var font = new Gdi.Font("Bahnschrift SemiBold Condensed", letters,
                    Gdi.FontStyle.Regular, Gdi.GraphicsUnit.Pixel))
                using (var middle = new Gdi.StringFormat(Gdi.StringFormat.GenericTypographic))
                {
                    middle.Alignment = Gdi.StringAlignment.Center;
                    middle.LineAlignment = Gdi.StringAlignment.Center;
                    graphics.SmoothingMode = SmoothingMode.AntiAlias;
                    graphics.TextRenderingHint = TextRenderingHint.AntiAliasGridFit;
                    graphics.FillPath(fill, shape);
                    graphics.DrawString(number, font, ink,
                        new Gdi.RectangleF(0, size * .05f, size, size), middle);
                }
                IntPtr before = handle;
                handle = bitmap.GetHicon();
                icon.Icon = Gdi.Icon.FromHandle(handle);
                Release(before);
            }
        }

        static Gdi.Color ToGdi(Color color)
        {
            return Gdi.Color.FromArgb(color.R, color.G, color.B);
        }

        static GraphicsPath RoundedSquare(float side, float radius)
        {
            float corner = radius * 2;
            var path = new GraphicsPath();
            path.AddArc(0, 0, corner, corner, 180, 90);
            path.AddArc(side - corner, 0, corner, corner, 270, 90);
            path.AddArc(side - corner, side - corner, corner, corner, 0, 90);
            path.AddArc(0, side - corner, corner, corner, 90, 90);
            path.CloseFigure();
            return path;
        }

        /// <summary>.NET does not do this for an icon that was made from a handle.</summary>
        static void Release(IntPtr icon)
        {
            if (icon != IntPtr.Zero)
                Native.DestroyIcon(icon);
        }

        public void Dispose()
        {
            icon.Visible = false;
            icon.Dispose();
            Release(handle);
            handle = IntPtr.Zero;
        }
    }
}
