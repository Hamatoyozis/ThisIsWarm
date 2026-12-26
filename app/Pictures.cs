// ThisIsWarm.exe --pictures: every widget, the control centre and the questions as PNG files, with
// the current readings. Nothing appears on the screen.
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Documents;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Threading;

namespace ThisIsWarm
{
    static class Pictures
    {
        /// <summary>What the monitor could ask about.</summary>
        static readonly object Example = new Dictionary<string, object>
        {
            { "name", "Notepad++" },
            { "windows", 2 },
            { "path", @"C:\Program Files\Notepad++\notepad++.exe" }
        };

        /// <summary>Waits a little for the first readings; without a monitor it draws what the
        /// widgets show then.</summary>
        public static int Run(Application app, string folder)
        {
            const int Least = 2, Most = 4; // seconds
            Directory.CreateDirectory(folder);
            Ink.Dpi = 1;
            lock (Feed.Wanted)
                Feed.Wanted.UnionWith(Pc.Order);
            int seconds = 0;
            var wait = new DispatcherTimer { Interval = TimeSpan.FromSeconds(1) };
            wait.Tick += (s, e) =>
            {
                seconds++;
                bool ready = Feed.Now != null && Feed.Trail.Count > 0 && seconds >= Least;
                if (!ready && seconds < Most)
                    return;
                wait.Stop();
                app.Shutdown(DrawAll(folder) ? 0 : 1);
            };
            app.Startup += (s, e) =>
            {
                Feed.Start(app.Dispatcher);
                wait.Start();
            };
            return app.Run();
        }

        static bool DrawAll(string folder)
        {
            try
            {
                Pc.Look(Feed.Now);
                foreach (Face face in Face.All())
                {
                    face.Refresh();
                    face.Zoom = 2;
                    Save(face, folder, face.Id);
                }
                DrawPanel(folder);
                DrawQuestion(new Question(Example), folder, "question");
                DrawQuestion(new Driver(), folder, "driver");
                File.WriteAllLines(Path.Combine(folder, "words.txt"), Face.All().Select(Words));
                return true;
            }
            catch (Exception e)
            {
                File.WriteAllText(Path.Combine(folder, "error.txt"), e.ToString());
                return false;
            }
        }

        /// <summary>What a screen reader and the tooltip say about a widget.</summary>
        static string Words(Face face)
        {
            face.Refresh();
            return "== " + face.Title + "\r\n" + face.Say(null);
        }

        /// <summary>The inside of a window, taken out of it, because a window is drawn only on a
        /// screen.</summary>
        static FrameworkElement Inside(Window window)
        {
            var inside = (FrameworkElement)window.Content;
            window.Content = null;
            return inside;
        }

        static void DrawPanel(string folder)
        {
            FrameworkElement inside = Inside(new Panel());
            inside.Width = 1170;
            inside.Height = 1500;
            TextElement.SetForeground(inside, Ink.Fill(Ink.White));
            TextElement.SetFontFamily(inside, new FontFamily("Segoe UI"));
            Save(new Border { Background = Ink.Fill(Ink.Bg), Child = inside }, folder, "panel");
        }

        static void DrawQuestion(Asking window, string folder, string name)
        {
            var card = new Border
            {
                Background = Ink.Fill(Ink.Card),
                Child = Inside(window)
            };
            TextElement.SetFontFamily(card, new FontFamily("Segoe UI"));
            Save(card, folder, name);
        }

        static void Save(FrameworkElement what, string folder, string name)
        {
            what.Measure(new Size(5000, 5000));
            what.Arrange(new Rect(what.DesiredSize));
            what.UpdateLayout();
            var picture = new RenderTargetBitmap((int)Math.Ceiling(what.ActualWidth),
                (int)Math.Ceiling(what.ActualHeight), 96, 96, PixelFormats.Pbgra32);
            picture.Render(what);
            var png = new PngBitmapEncoder();
            png.Frames.Add(BitmapFrame.Create(picture));
            using (FileStream file = File.Create(Path.Combine(folder, name + ".png")))
                png.Save(file);
        }
    }
}
