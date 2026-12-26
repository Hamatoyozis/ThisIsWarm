// The control centre: every widget as it looks now, with a switch, and how they behave on the
// desktop.
using System;
using System.Collections.Generic;
using System.Linq;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;
using System.Windows.Media;

namespace ThisIsWarm
{
    /// <summary>Columns of one width; the next widget goes to the shortest one, so that no holes
    /// are left.</summary>
    class Columns : System.Windows.Controls.Panel
    {
        const double ColumnWidth = 360, Between = 26, Below = 30;

        protected override Size MeasureOverride(Size room)
        {
            foreach (UIElement child in InternalChildren)
                child.Measure(new Size(ColumnWidth, double.PositiveInfinity));
            return Lay(room.Width, (child, place) => { });
        }

        protected override Size ArrangeOverride(Size room)
        {
            Lay(room.Width, (child, place) => child.Arrange(place));
            return room;
        }

        /// <summary>Finds a place for every child, and answers how much room all of them
        /// take.</summary>
        Size Lay(double room, Action<UIElement, Rect> put)
        {
            int count = 2;
            if (!double.IsInfinity(room))
                count = Math.Max(1, (int)((room + Between) / (ColumnWidth + Between)));
            var bottoms = new double[count];
            foreach (UIElement child in InternalChildren)
            {
                int column = Array.IndexOf(bottoms, bottoms.Min());
                double height = child.DesiredSize.Height;
                put(child, new Rect(
                    column * (ColumnWidth + Between), bottoms[column], ColumnWidth, height));
                bottoms[column] += height + Below;
            }
            return new Size(count * (ColumnWidth + Between) - Between, bottoms.Max());
        }
    }

    class Panel : Window
    {
        /// <summary>The one that is open, or null.</summary>
        public static Panel Current;

        public static readonly Dictionary<string, double> Sizes =
            new Dictionary<string, double> { { "small", .85 }, { "normal", 1 }, { "large", 1.3 } };

        List<Face> faces;
        readonly Dictionary<string, ToggleButton> switches =
            new Dictionary<string, ToggleButton>();
        readonly List<RadioButton> sizes = new List<RadioButton>();
        TextBlock state, mood;
        Button start;
        ToggleButton onTop, locked, withWindows;
        Slider opacity;

        /// <summary>The controls are getting their values from the settings, and not from a
        /// person.</summary>
        bool filling;

        public Panel()
        {
            Title = "ThisIsWarm";
            FontFamily = new FontFamily("Segoe UI");
            MinWidth = 720;
            MinHeight = 480;
            Rect screen = Desk.Area(new Point(0, 0));
            Width = Math.Min(1180, screen.Width - 40);
            Height = Math.Min(800, screen.Height - 40);
            WindowStartupLocation = WindowStartupLocation.CenterScreen;
            Icon = Program.Icon;
            SourceInitialized += (s, e) => Native.ColorTitleBar(this);
            Build();
            Desk.Altered += Fill;
            Closed += (s, e) =>
            {
                Current = null;
                Desk.Altered -= Fill;
                Desk.UpdateWanted();
            };
        }

        public static void Open()
        {
            if (Current == null)
            {
                Current = new Panel();
                Desk.UpdateWanted();
                Feed.Soon();
                Current.Show();
            }
            if (Current.WindowState == WindowState.Minimized)
                Current.WindowState = WindowState.Normal;
            Desk.Raise();
            Current.Activate();
        }

        /// <summary>A menu changed one of the settings.</summary>
        public static void Sync()
        {
            if (Current != null)
                Current.Fill();
        }

        /// <summary>After another language, another theme, or another list of parts.</summary>
        public static void Again()
        {
            if (Current == null)
                return;
            Current.Build();
            Desk.UpdateWanted();
            if (Current.IsActive) // the widgets were made again too, and stand above it
                Native.Raise(Current);
        }

        public static string SizeName(string id)
        {
            switch (id)
            {
                case "small":
                    return L.T("Small");
                case "large":
                    return L.T("Large");
                default:
                    return L.T("Normal");
            }
        }

        public static bool IsSize(double size) { return Math.Abs(Settings.Size - size) < .01; }

        // -- what it is made of

        static TextBlock Words(string text, double size, bool soft = false, bool bold = false)
        {
            return new TextBlock
            {
                Text = text,
                FontSize = size,
                FontWeight = bold ? FontWeights.Bold : FontWeights.Normal,
                Foreground = Ink.Fill(soft ? Ink.Soft : Ink.White),
                TextWrapping = TextWrapping.Wrap
            };
        }

        /// <summary>The name of a part, a little below the part before it.</summary>
        static TextBlock Heading(string text)
        {
            TextBlock heading = Words(text, 14, true);
            heading.Margin = new Thickness(0, 14, 0, 0);
            return heading;
        }

        static TextBlock Hint(string text, double above)
        {
            TextBlock hint = Words(text, 13.5, true);
            hint.LineHeight = 20;
            hint.Margin = new Thickness(0, above, 0, 0);
            return hint;
        }

        Button NewButton(string text, Action act, bool main = false)
        {
            var button = new Button
            {
                Content = text,
                HorizontalAlignment = HorizontalAlignment.Stretch,
                Margin = new Thickness(0, 0, 0, 10)
            };
            if (main)
                button.Style = (Style)FindResource("Main");
            button.Click += (s, e) => act();
            return button;
        }

        ToggleButton NewSwitch(object content, Action<bool> act)
        {
            var toggle = new ToggleButton
            {
                Style = (Style)FindResource("Switch"),
                Content = content,
                HorizontalContentAlignment = HorizontalAlignment.Left,
                Margin = new Thickness(0, 6, 0, 0)
            };
            RoutedEventHandler changed = (s, e) =>
            {
                if (!filling)
                    act(toggle.IsChecked == true);
            };
            toggle.Checked += changed;
            toggle.Unchecked += changed;
            return toggle;
        }

        void Build()
        {
            Background = Ink.Fill(Ink.Bg);
            Foreground = Ink.Fill(Ink.White);
            Native.ColorTitleBar(this);

            var side = new StackPanel { Margin = new Thickness(26, 22, 26, 22) };
            BuildState(side);
            BuildBehaviour(side);
            BuildLook(side);
            side.Children.Add(Hint(L.T("Dragging moves a widget, a double click opens the board, "
                + "and a right click opens a menu. Closing this window does not close the widgets, "
                + "and the icon beside the clock brings it back."), 22));
            var bar = new Border
            {
                Width = 312,
                Background = Ink.Fill(Ink.Card),
                Child = new ScrollViewer
                {
                    VerticalScrollBarVisibility = ScrollBarVisibility.Auto,
                    Content = side,
                    Focusable = false
                }
            };
            var all = new DockPanel { LastChildFill = true };
            DockPanel.SetDock(bar, Dock.Left);
            all.Children.Add(bar);
            all.Children.Add(new ScrollViewer
            {
                VerticalScrollBarVisibility = ScrollBarVisibility.Auto,
                Content = NewGallery(),
                Focusable = false
            });
            Content = all;
            Fill();
            Refresh();
        }

        /// <summary>Is the monitor on, and what can be done when it is not.</summary>
        void BuildState(StackPanel side)
        {
            side.Children.Add(Words("ThisIsWarm", 27, false, true));
            mood = Words("", 16);
            mood.Foreground = Ink.Fill(Ink.Ice);
            mood.Margin = new Thickness(0, 4, 0, 4);
            side.Children.Add(mood);
            state = Words("", 14.5);
            state.Margin = new Thickness(0, 6, 0, 0);
            side.Children.Add(state);
            start = NewButton("", () =>
            {
                if (Feed.Online && J.Text(Feed.Now, "pc", "missing") == "no_driver")
                    Driver.Open();
                else
                    Feed.StartMonitor();
            }, true);
            start.Margin = new Thickness(0, 12, 0, 0);
            side.Children.Add(start);
            Button board = NewButton(L.T("Open the full board"), () => Feed.OpenBoard(null), true);
            board.Margin = new Thickness(0, 20, 0, 26);
            side.Children.Add(board);
        }

        /// <summary>How the widgets behave on the desktop.</summary>
        void BuildBehaviour(StackPanel side)
        {
            side.Children.Add(Words(L.T("Widgets on the desktop"), 17, false, true));
            onTop = NewSwitch(L.T("Always above other windows"), on =>
            {
                Settings.OnTop = on;
                Desk.ApplySettings();
            });
            side.Children.Add(onTop);
            locked = NewSwitch(L.T("Lock the places"), on =>
            {
                Settings.Locked = on;
                Desk.ApplySettings();
            });
            side.Children.Add(locked);
            withWindows = NewSwitch(L.T("Start together with Windows"), on =>
            {
                if (!Log.Try("starting together with Windows", () => Startup.On = on))
                    Fill(); // the switch shows what is true
            });
            withWindows.ToolTip = L.T("Off until you turn it on. Windows then asks about the "
                + "sensor reader after every start.");
            side.Children.Add(withWindows);

            side.Children.Add(Heading(L.T("Size")));
            side.Children.Add(NewSizes());
            side.Children.Add(Heading(L.T("Opacity")));
            opacity = new Slider
            {
                Minimum = .4,
                Maximum = 1,
                LargeChange = .1,
                SmallChange = .05
            };
            AutomationProperties.SetName(opacity, L.T("Opacity of the widgets"));
            opacity.ValueChanged += (s, e) =>
            {
                if (filling)
                    return;
                Settings.Opacity = opacity.Value;
                Desk.ApplySettings();
            };
            side.Children.Add(opacity);

            Button tidy = NewButton(L.T("Arrange at the side of the screen"), () =>
            {
                Desk.Arrange();
                Desk.Raise();
            });
            tidy.Margin = new Thickness(0, 16, 0, 10);
            side.Children.Add(tidy);
            side.Children.Add(NewButton(L.T("Show all"), () =>
            {
                Desk.ShowAll(true);
                Desk.Raise();
            }));
            side.Children.Add(NewButton(L.T("Hide all"), () => Desk.ShowAll(false)));
        }

        UIElement NewSizes()
        {
            sizes.Clear();
            var row = new UniformGrid { Rows = 1, Margin = new Thickness(0, 6, 0, 0) };
            foreach (KeyValuePair<string, double> size in Sizes)
            {
                double value = size.Value;
                var choice = new RadioButton
                {
                    Content = SizeName(size.Key),
                    Style = (Style)FindResource("Part"),
                    Tag = value,
                    GroupName = "size"
                };
                choice.Checked += (s, e) =>
                {
                    if (!filling)
                        Desk.Resize(value);
                };
                sizes.Add(choice);
                row.Children.Add(choice);
            }
            return new Border
            {
                Background = Ink.Fill(Ink.Tube),
                CornerRadius = new CornerRadius(12),
                Padding = new Thickness(3),
                Margin = new Thickness(0, 6, 0, 0),
                Child = row
            };
        }

        /// <summary>The colours, and the language when there is a choice. The page has the same
        /// ones.</summary>
        void BuildLook(StackPanel side)
        {
            TextBlock title = Words(L.T("How it looks"), 17, false, true);
            title.Margin = new Thickness(0, 18, 0, 0);
            side.Children.Add(title);

            List<Wear.Entry> themes = Wear.Themes();
            var samples = new WrapPanel { Margin = new Thickness(-3, 8, 0, 0) };
            foreach (Wear.Entry theme in themes)
                samples.Children.Add(NewSample(theme));
            side.Children.Add(samples);
            Wear.Entry worn = themes.FirstOrDefault(theme => theme.Id == Wear.Theme);
            side.Children.Add(Words(worn == null ? "" : worn.Name, 13.5, true));

            if (Wear.Languages().Count > 1)
                side.Children.Add(LanguageButton());
            side.Children.Add(Hint(L.T("Your own colours are made on the full board, under "
                + "How it looks. The board and the widgets change together."), 10));
        }

        Button LanguageButton()
        {
            Button language = null;
            language = NewButton(L.T("Language: {0}", LanguageName()), () =>
            {
                var menu = new ContextMenu
                {
                    PlacementTarget = language,
                    Placement = PlacementMode.Bottom
                };
                foreach (MenuItem item in Menus.Languages())
                    menu.Items.Add(item);
                menu.IsOpen = true;
            });
            language.Margin = new Thickness(0, 12, 0, 0);
            return language;
        }

        static string LanguageName()
        {
            if (Wear.Language == "auto")
                return L.T("As in Windows");
            Wear.Entry chosen = Wear.Languages().FirstOrDefault(entry => entry.Id == L.Code);
            return chosen == null ? L.Code : chosen.Name;
        }

        /// <summary>A colour theme as a round sample of its heat scale.</summary>
        static RadioButton NewSample(Wear.Entry theme)
        {
            var scale = new LinearGradientBrush
            {
                StartPoint = new Point(.15, 1),
                EndPoint = new Point(.85, 0)
            };
            scale.GradientStops.Add(
                new GradientStop(Ink.Parse(J.Text(theme.File, "colors", "bg")), 0));
            object[] heat = J.List(theme.File, "heat");
            for (int i = 0; i < heat.Length; i++)
            {
                var step = (object[])heat[i];
                scale.GradientStops.Add(new GradientStop(
                    Ink.Parse((string)step[1]), .3 + .7 * i / (heat.Length - 1)));
            }
            scale.Freeze();
            var sample = new RadioButton
            {
                Style = (Style)Application.Current.FindResource("Sample"),
                Background = scale,
                GroupName = "theme",
                IsChecked = theme.Id == Wear.Theme,
                ToolTip = theme.Name
            };
            AutomationProperties.SetName(sample, theme.Name);
            sample.Checked += (s, e) => Program.Choose(null, theme.Id);
            return sample;
        }

        /// <summary>Every widget as it looks now, each with its switch.</summary>
        UIElement NewGallery()
        {
            faces = Face.All();
            switches.Clear();
            var gallery = new Columns { Margin = new Thickness(26, 24, 20, 0) };
            foreach (Face face in faces)
            {
                string id = face.Id;
                var words = new StackPanel();
                words.Children.Add(Words(face.Title, 15.5, false, true));
                words.Children.Add(Words(face.About, 13.5, true));
                ToggleButton toggle = NewSwitch(words, on =>
                {
                    Desk.Set(id, on);
                    if (on)
                        Desk.Raise();
                });
                toggle.Margin = new Thickness(0, 10, 0, 0);
                AutomationProperties.SetName(toggle, face.Title + ", " + face.About);
                switches[id] = toggle;

                face.HorizontalAlignment = HorizontalAlignment.Center;
                var cell = new StackPanel();
                cell.Children.Add(new Border { MinHeight = 60, Child = face });
                cell.Children.Add(toggle);
                gallery.Children.Add(cell);
            }
            return gallery;
        }

        // -- what it shows

        /// <summary>Puts every switch where the settings are.</summary>
        void Fill()
        {
            filling = true;
            foreach (KeyValuePair<string, ToggleButton> toggle in switches)
                toggle.Value.IsChecked = Settings.Of(toggle.Key).On;
            onTop.IsChecked = Settings.OnTop;
            locked.IsChecked = Settings.Locked;
            withWindows.IsChecked = Settings.FilePath != null && Startup.On;
            opacity.Value = Settings.Opacity;
            foreach (RadioButton size in sizes)
                size.IsChecked = IsSize((double)size.Tag);
            filling = false;
        }

        /// <summary>New readings came in.</summary>
        public void Refresh()
        {
            foreach (Face face in faces)
                Log.Try("the widget " + face.Id, face.Refresh);
            string missing = J.Text(Feed.Now, "pc", "missing");
            bool good = Feed.Online && missing == null && Feed.Problem == null;
            state.Text = StateText();
            state.Foreground = Ink.Fill(good ? Ink.Ice : Ink.Warn);
            string says = J.Text(Feed.Now, "mood", "says");
            mood.Text = says ?? "";
            mood.Visibility = says == null ? Visibility.Collapsed : Visibility.Visible;

            // what is missing in a virtual machine does not come back by starting the reader again
            bool canHelp = !Feed.Online || missing == "reader_off" || missing == "no_driver";
            start.Visibility = canHelp ? Visibility.Visible : Visibility.Collapsed;
            start.IsEnabled = !Feed.Busy;
            if (!Feed.Online)
                start.Content = L.T("Start the monitor");
            else if (missing == "no_driver")
                start.Content = L.T("About the missing driver");
            else
                start.Content = L.T("Start the sensor reader");
        }

        static string StateText()
        {
            if (Feed.Busy)
                return L.T("One moment, starting…");
            if (Feed.Problem != null)
                return Feed.Problem;
            if (!Feed.Online)
                return L.T("The monitor is off, so there are no readings.");
            string recording = J.Text(Feed.Now, "pc", "recording");
            if (recording != null)
                return L.T("This is a demonstration with the readings of another PC: {0}",
                    recording);
            return Pc.Message ?? L.T("Live reading, every second.");
        }

        /// <summary>One step of the fans that turn.</summary>
        public void Turn()
        {
            foreach (Fans fans in faces.OfType<Fans>())
                if (fans.Moves)
                    fans.Turn();
        }
    }
}
