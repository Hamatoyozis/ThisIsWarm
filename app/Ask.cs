// The windows that ask a person something: may this program be closed, and what the driver is.
using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Text;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Threading;
using Microsoft.Win32;

namespace ThisIsWarm
{
    /// <summary>A small window in the colours and the language of the program: a title, a few
    /// lines, and buttons.</summary>
    class Asking : Window
    {
        protected readonly StackPanel Box =
            new StackPanel { Margin = new Thickness(30, 26, 30, 26), Width = 524 };
        protected readonly WrapPanel Buttons =
            new WrapPanel { Margin = new Thickness(0, 24, 0, 0) };

        protected Asking(string title)
        {
            Title = "ThisIsWarm";
            FontFamily = new FontFamily("Segoe UI");
            SizeToContent = SizeToContent.WidthAndHeight;
            ResizeMode = ResizeMode.NoResize;
            WindowStartupLocation = WindowStartupLocation.CenterScreen;
            Background = Ink.Fill(Ink.Card);
            Foreground = Ink.Fill(Ink.White);
            Content = Box;
            Icon = Program.Icon;
            SourceInitialized += (s, e) => Native.ColorTitleBar(this);
            AddLine(title, 23, false, 0).FontWeight = FontWeights.Bold;
        }

        protected TextBlock AddLine(
            string text, double size = 15.5, bool soft = false, double gap = 12)
        {
            var line = new TextBlock
            {
                Text = text,
                FontSize = size,
                TextWrapping = TextWrapping.Wrap,
                Foreground = Ink.Fill(soft ? Ink.Soft : Ink.White),
                Margin = new Thickness(0, gap, 0, 0)
            };
            if (size < 20)
                line.LineHeight = Math.Round(size * 1.5);
            Box.Children.Add(line);
            return line;
        }

        protected Button AddButton(string text, Action act, bool main = false)
        {
            var button = new Button { Content = text, Margin = new Thickness(0, 0, 12, 8) };
            if (main)
                button.Style = (Style)Application.Current.FindResource("Main");
            button.Click += (s, e) => act();
            Buttons.Children.Add(button);
            return button;
        }
    }

    /// <summary>
    /// Close this program? The monitor starts it as a process of its own (ThisIsWarm.exe --ask),
    /// and the answer is its exit code.
    ///
    /// Only the mouse can say yes. A new window sometimes gets the keyboard, and what a person was
    /// typing elsewhere must not approve anything; and neither a message to the window nor the
    /// Windows automation interface presses the button. A program that moves the mouse itself is
    /// not told apart from a person: tools for people who cannot hold a mouse work in that way, and
    /// so do the tools that control a PC from far away.
    /// </summary>
    class Question : Asking
    {
        public const int Yes = 10, No = 11, Late = 12;

        /// <summary>In milliseconds. A click that was already on its way when the window appeared
        /// does not count.</summary>
        const int Guard = 900;
        const int DefaultSeconds = 60;

        public int Answer = No;
        readonly Button close, keep;
        readonly TextBlock countdown;
        int seconds;
        bool mousePressed;

        public Question(object about) : base(L.T("Close {0}?", J.Text(about, "name") ?? ""))
        {
            AddLine(WhatHappens(J.Num(about, "windows") ?? 1));
            AddLine(J.Text(about, "path") ?? "", 13, true);

            Box.Children.Add(Buttons);
            keep = AddButton(L.T("Keep it open"), () => End(No), true);
            keep.IsDefault = true;
            keep.IsCancel = true;
            close = AddButton(L.T("Close the program"), () =>
            {
                if (mousePressed)
                    End(Yes);
            });
            close.IsEnabled = false;
            close.Focusable = false;
            close.PreviewMouseLeftButtonDown += (s, e) => mousePressed = true;

            countdown = AddLine("", 13, true, 8);
            seconds = (int)(J.Num(about, "seconds") ?? DefaultSeconds);
            Count();
            Topmost = true;
            Loaded += (s, e) => Begin();
        }

        static string WhatHappens(double windows)
        {
            string closing = windows <= 1
                ? L.T("Its window will close, as when its X is clicked.")
                : L.T("All {0} of its windows will close, as when the X of each is clicked.",
                    Ink.Digits(windows));
            return closing + " " + L.T("If something in it was not saved, most programs ask before "
                + "they close, but not all.");
        }

        void Begin()
        {
            keep.Focus();
            Activate();
            var guard = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(Guard) };
            guard.Tick += (s, e) =>
            {
                guard.Stop();
                close.IsEnabled = true;
            };
            guard.Start();
            var second = new DispatcherTimer { Interval = TimeSpan.FromSeconds(1) };
            second.Tick += (s, e) =>
            {
                seconds--;
                Count();
                if (seconds > 0)
                    return;
                second.Stop();
                End(Late);
            };
            second.Start();
        }

        void Count()
        {
            countdown.Text = L.T("Without an answer, this question goes away in {0} seconds "
                + "and the program stays open.", seconds);
        }

        void End(int answer)
        {
            Answer = answer;
            Close();
        }

        public static int Run()
        {
            const int Failed = 1;
            object about;
            using (var input =
                new StreamReader(Console.OpenStandardInput(), new UTF8Encoding(false)))
                about = J.Parse(input.ReadToEnd());
            if (string.IsNullOrEmpty(J.Text(about, "name")))
                return Failed;
            var question = new Question(about);
            question.ShowDialog();
            return question.Answer;
        }
    }

    /// <summary>What PawnIO is, before anything is installed. The person installs it, from its own
    /// source, and can refuse.</summary>
    class Driver : Asking
    {
        const string Site = "https://pawnio.eu/";
        static Driver current;

        public Driver() : base(L.T("One thing is missing: the PawnIO driver"))
        {
            bool winget = HasWinget();
            AddLine(L.T("Windows lets only a driver read the temperature of the CPU and the "
                + "sensors of the motherboard. PawnIO is a small signed driver with open source "
                + "code, and other monitoring programs use it too."));
            AddLine(L.T("ThisIsWarm did not bring it along and never installs it by itself. "
                + "Without it, the rest works: the graphics card, the disks, memory, programs and "
                + "the log."));
            AddLine(winget
                ? L.T("The button opens winget, the Windows package manager, in a window of its "
                    + "own. It downloads PawnIO from its own source, and Windows asks for an "
                    + "administrator's approval. The temperatures then appear here within a few "
                    + "seconds.")
                : L.T("Its own site has the installer. After it is installed, the temperatures "
                    + "appear here within a few seconds."));
            AddLine(L.T("To remove it later: Windows Settings, Apps, PawnIO."), 13.5, true);
            Box.Children.Add(Buttons);
            if (winget)
                AddButton(L.T("Install PawnIO"), Install, true);
            AddButton(L.T("Open the site of PawnIO"), () => Process.Start(Site), !winget);
            AddButton(L.T("Not now"), Close).IsCancel = true;
        }

        static bool HasWinget()
        {
            string local = Environment.GetFolderPath(
                Environment.SpecialFolder.LocalApplicationData);
            return File.Exists(Path.Combine(local, @"Microsoft\WindowsApps\winget.exe"));
        }

        /// <summary>In a window that the person sees and that stays open at the end, so that
        /// nothing is agreed to in their name.</summary>
        void Install()
        {
            string shell = Path.Combine(Environment.SystemDirectory, "cmd.exe");
            Process.Start(new ProcessStartInfo(shell,
                "/c winget install --id namazso.PawnIO --exact --source winget & pause")
            {
                UseShellExecute = true
            });
            Close();
        }

        public static void Open()
        {
            if (current == null)
            {
                current = new Driver();
                current.Closed += (s, e) => current = null;
                current.Show();
            }
            current.Activate();
        }
    }

    /// <summary>Starting together with Windows: off until the person turns it on, and written only
    /// for this user.</summary>
    static class Startup
    {
        const string Name = "ThisIsWarm";
        const string RunKey = @"Software\Microsoft\Windows\CurrentVersion\Run";
        const string ApprovedKey =
            @"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run";

        static string Command
        {
            get { return "\"" + Assembly.GetExecutingAssembly().Location + "\""; }
        }

        public static bool On
        {
            get
            {
                using (RegistryKey run = Registry.CurrentUser.OpenSubKey(RunKey))
                using (RegistryKey approved = Registry.CurrentUser.OpenSubKey(ApprovedKey))
                {
                    string command = run == null ? null : run.GetValue(Name) as string;
                    if (!string.Equals(command, Command, StringComparison.OrdinalIgnoreCase))
                        return false;
                    byte[] state = approved == null ? null : approved.GetValue(Name) as byte[];
                    // an odd number: turned off in the Task Manager
                    return state == null || state.Length == 0 || state[0] % 2 == 0;
                }
            }
            set
            {
                using (RegistryKey run = Registry.CurrentUser.CreateSubKey(RunKey))
                using (RegistryKey approved = Registry.CurrentUser.OpenSubKey(ApprovedKey, true))
                {
                    if (value)
                        run.SetValue(Name, Command);
                    else
                        run.DeleteValue(Name, false);
                    if (approved != null)
                        approved.DeleteValue(Name, false);
                }
            }
        }
    }
}
