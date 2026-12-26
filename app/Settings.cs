// What the person chose: which widgets, where, how big. Kept in data\widgets.json.
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Windows.Threading;

namespace ThisIsWarm
{
    static class Settings
    {
        /// <summary>A widget: is it shown, and where. No place yet: the program finds
        /// one.</summary>
        public class Spot
        {
            public bool On;
            public double? X, Y;
        }

        /// <summary>Null when nothing is kept, because the program only draws pictures.</summary>
        public static string FilePath;

        public static double Size = 1, Opacity = 1;
        public static bool OnTop, Locked;

        /// <summary>Nothing was ever chosen here, so the control centre opens by itself.</summary>
        public static bool Fresh = true;

        /// <summary>The window about the driver opened by itself once, and does not
        /// again.</summary>
        public static bool Told;

        /// <summary>The widgets that this PC had something to show in the last time.</summary>
        public static string[] Here;

        /// <summary>The 3D picture of the last time and its parts, such as desktop|base,gpu, so
        /// that it is there before the first reading.</summary>
        public static string Picture;

        public static readonly Dictionary<string, Spot> Spots = new Dictionary<string, Spot>();

        static readonly Regex picture = new Regex(@"^[a-z0-9-]+\|[a-z0-9,]+$");

        /// <summary>The choices are in the file and could not be read, so nothing is written over
        /// them.</summary>
        static bool unread;
        static DispatcherTimer later;

        public static Spot Of(string id)
        {
            Spot spot;
            if (!Spots.TryGetValue(id, out spot))
                Spots[id] = spot = new Spot { On = true };
            return spot;
        }

        public static void Load()
        {
            if (!File.Exists(FilePath))
                return;
            Fresh = false;
            string text = null;
            unread = !Log.Try("the settings", () => text = Read(FilePath));
            if (unread)
                return;
            object saved = null;
            if (Log.Try("the settings", () => saved = (Dictionary<string, object>)J.Parse(text)))
                Take(saved);
            else
                Log.Try("a copy of the damaged settings",
                    () => File.Copy(FilePath, FilePath + ".damaged", true));
        }

        /// <summary>A backup or an antivirus program may hold the file for a moment.</summary>
        static string Read(string path)
        {
            const int Tries = 5, PauseMs = 100;
            for (int i = 1;; i++)
            {
                try
                {
                    return File.ReadAllText(path, Encoding.UTF8);
                }
                catch (IOException)
                {
                    if (i == Tries)
                        throw;
                }
                Thread.Sleep(PauseMs);
            }
        }

        static void Take(object saved)
        {
            Size = Clamp(J.Num(saved, "size") ?? 1, .7, 2);
            Opacity = Clamp(J.Num(saved, "opacity") ?? 1, .4, 1);
            OnTop = J.Yes(saved, "on_top");
            Told = J.Yes(saved, "told");
            Locked = J.Yes(saved, "locked");
            Picture = J.Text(saved, "picture");
            if (Picture != null && !picture.IsMatch(Picture))
                Picture = null;
            object[] here = J.List(saved, "here");
            if (here.Length > 0)
                Here = here.OfType<string>().ToArray();
            var widgets = J.Get(saved, "widgets") as Dictionary<string, object>;
            if (widgets == null)
                return;
            foreach (KeyValuePair<string, object> widget in widgets)
                Spots[widget.Key] = new Spot
                {
                    On = J.Yes(widget.Value, "on"),
                    X = J.Num(widget.Value, "x"),
                    Y = J.Num(widget.Value, "y")
                };
        }

        static double Clamp(double value, double least, double most)
        {
            return Math.Max(least, Math.Min(most, value));
        }

        /// <summary>Writes in a moment: a slider or a drag changes something many times a
        /// second.</summary>
        public static void Save()
        {
            if (later == null)
            {
                later = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(400) };
                later.Tick += (s, e) =>
                {
                    later.Stop();
                    Write();
                };
            }
            later.Stop();
            later.Start();
        }

        public static void Write()
        {
            if (FilePath == null || unread)
                return;
            Func<Spot, object> spot = s =>
                new Dictionary<string, object> { { "on", s.On }, { "x", s.X }, { "y", s.Y } };
            var all = new Dictionary<string, object>
            {
                { "size", Size },
                { "opacity", Opacity },
                { "on_top", OnTop },
                { "told", Told },
                { "locked", Locked },
                { "here", Here ?? new string[0] },
                { "picture", Picture },
                { "widgets", Spots.ToDictionary(pair => pair.Key, pair => spot(pair.Value)) }
            };
            Log.Try("saving the settings", () =>
            {
                Directory.CreateDirectory(Path.GetDirectoryName(FilePath));
                string fresh = FilePath + ".new";
                File.WriteAllText(fresh, J.Write(all), new UTF8Encoding(false));
                if (File.Exists(FilePath))
                    File.Replace(fresh, FilePath, null);
                else
                    File.Move(fresh, FilePath);
            });
        }
    }
}
