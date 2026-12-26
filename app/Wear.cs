// The language and the colours. They are the files of the page: lang/<code>.json,
// themes/<name>.json, and the choice in data/look.json.
using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;
using System.Windows;

namespace ThisIsWarm
{
    /// <summary>Every text a person reads. The English text in the code is the key; a text without
    /// a translation stays in English.</summary>
    static class L
    {
        public static Dictionary<string, object> Texts = new Dictionary<string, object>();
        public static string Code = "en";
        public static CultureInfo Culture = CultureInfo.InvariantCulture;

        static readonly Regex place = new Regex(@"\{(\d)\}");

        /// <summary>The text in the chosen language, with the arguments at {0}, {1} and so
        /// on.</summary>
        public static string T(string text, params object[] args)
        {
            object translated;
            Texts.TryGetValue(text, out translated);
            string words = translated as string;
            if (string.IsNullOrEmpty(words))
                words = text;
            if (args.Length == 0)
                return words;
            return place.Replace(words, match =>
            {
                int i = match.Value[1] - '0';
                return i < args.Length ? Convert.ToString(args[i], Culture) : match.Value;
            });
        }

        public static string Num(double value, string format)
        {
            return value.ToString(format, Culture);
        }
    }

    /// <summary>What is chosen now. The files are looked at once a second, so whoever edits a theme
    /// or a translation sees it at once.</summary>
    static class Wear
    {
        const string FirstTheme = "thermal";

        /// <summary>The folder of the data, and the path of config.json.</summary>
        public static string Data, Config;

        /// <summary>What is chosen. "auto" is the choice of the program.</summary>
        public static string Language = "auto", Theme = FirstTheme, Model = "auto";

        /// <summary>The colours that every theme must have.</summary>
        static readonly string[] colorNames =
        {
            "bg", "glow", "card", "tube", "line", "axis", "ink", "soft", "accent", "cpu", "gpu",
            "ram", "bad", "warn"
        };

        static readonly Regex isColor = new Regex("^#[0-9a-fA-F]{6}$");
        static readonly Regex isName = new Regex("^[a-z0-9][a-z0-9-]{0,39}$");
        static readonly Regex isLanguage = new Regex("^[a-z]{2,3}(-[A-Za-z]{2,4})?$");

        /// <summary>The files that were read the last time, and when each was changed.</summary>
        static string stamp;

        /// <summary>A language or a theme that can be chosen.</summary>
        public class Entry
        {
            public string Id, Name;

            /// <summary>What is written in the file of a theme.</summary>
            public object File;
        }

        // -- the files

        /// <summary>Null when the file is missing or is not JSON.</summary>
        static object ReadJson(string path)
        {
            try
            {
                return File.Exists(path) ? J.Parse(File.ReadAllText(path, Encoding.UTF8)) : null;
            }
            catch (Exception)
            {
                return null;
            }
        }

        static string Changed(string path)
        {
            if (!File.Exists(path))
                return "-";
            return File.GetLastWriteTimeUtc(path).Ticks.ToString(CultureInfo.InvariantCulture);
        }

        static string LookFile { get { return Path.Combine(Data, "look.json"); } }

        static string LanguageFile(string id)
        {
            return Path.Combine(Feed.Root, "lang", id + ".json");
        }

        /// <summary>A theme that came with the program goes before one of the same name that the
        /// person made.</summary>
        static string ThemeFile(string id)
        {
            string ours = Path.Combine(Feed.Root, "themes", id + ".json");
            return File.Exists(ours) ? ours : Path.Combine(Data, "themes", id + ".json");
        }

        /// <summary>Where the data and config.json are: the same rule as in config.py.</summary>
        public static void Places(string data)
        {
            const int LeastPort = 1024, MostPort = 65535;
            string own = Path.Combine(
                Environment.GetEnvironmentVariable("LOCALAPPDATA")
                    ?? Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                "ThisIsWarm");
            Data = data ?? (Feed.Installed ? own : Path.Combine(Feed.Root, "data"));
            Config = Path.Combine(Feed.Installed ? own : Feed.Root, "config.json");
            double? port = J.Num(ReadJson(Config), "port");
            if (port >= LeastPort && port <= MostPort)
                Feed.Port = (int)port;
        }

        // -- putting on what was chosen

        static string Stamp()
        {
            return string.Join("|", Changed(LookFile), Changed(Config),
                Theme, Changed(ThemeFile(Theme)), L.Code, Changed(LanguageFile(L.Code)));
        }

        /// <summary>Reads the choice again. The answer is true when something is not as it
        /// was.</summary>
        public static bool Read()
        {
            if (Stamp() == stamp)
                return false;
            object chosen = ReadJson(LookFile), config = ReadJson(Config);
            Func<string, string, string> pick = (key, otherwise) =>
                J.Text(chosen, key) ?? J.Text(config, key) ?? otherwise;
            Language = pick("language", "auto");
            Theme = pick("theme", FirstTheme);
            Model = pick("model", "auto");
            PutOnLanguage();
            PutOnTheme();
            stamp = Stamp();
            return true;
        }

        static void PutOnLanguage()
        {
            string id = Language == "auto" ? OfWindows() : Language;
            object file = isLanguage.IsMatch(id) ? ReadJson(LanguageFile(id)) : null;
            if (J.Get(file, "texts") == null)
            {
                id = "en";
                file = ReadJson(LanguageFile(id));
            }
            L.Code = id;
            L.Texts = J.Get(file, "texts") as Dictionary<string, object>
                ?? new Dictionary<string, object>();
            try
            {
                L.Culture = CultureInfo.GetCultureInfo(J.Text(file, "locale") ?? "en-GB");
            }
            catch (CultureNotFoundException)
            {
                L.Culture = CultureInfo.InvariantCulture;
            }
        }

        static void PutOnTheme()
        {
            object theme = isName.IsMatch(Theme) ? ReadTheme(ThemeFile(Theme)) : null;
            theme = theme ?? ReadTheme(ThemeFile(FirstTheme));
            if (theme != null)
                Ink.Wear(theme);
            if (Application.Current != null)
                Dress(Application.Current.Resources);
        }

        /// <summary>The colours of the buttons, the menus and the window come from here: theme.xaml
        /// only names them.</summary>
        static void Dress(ResourceDictionary resources)
        {
            resources["Bg"] = Ink.Fill(Ink.Bg);
            resources["Card"] = Ink.Fill(Ink.Card);
            resources["Tube"] = Ink.Fill(Ink.Tube);
            resources["Line"] = Ink.Fill(Ink.Line);
            resources["Axis"] = Ink.Fill(Ink.Axis);
            resources["White"] = Ink.Fill(Ink.White);
            resources["Soft"] = Ink.Fill(Ink.Soft);
            resources["Ice"] = Ink.Fill(Ink.Ice);
            resources["OnIce"] = Ink.Fill(Ink.Over(Ink.Ice));
        }

        /// <summary>The theme when every part of it is there, or null. The page explains what is
        /// wrong with a file.</summary>
        static object ReadTheme(string path)
        {
            object theme = ReadJson(path);
            object[] heat = J.List(theme, "heat");
            if (heat.Length < 2)
                return null;
            if (!colorNames.All(n => isColor.IsMatch(J.Text(theme, "colors", n) ?? "")))
                return null;
            double before = double.MinValue;
            foreach (object item in heat)
            {
                var step = item as object[];
                if (step == null || step.Length != 2 || !isColor.IsMatch(step[1] as string ?? ""))
                    return null;
                double? degrees = J.Num(step[0]);
                if (degrees == null || degrees <= before)
                    return null;
                before = degrees.Value;
            }
            return theme;
        }

        // -- what can be chosen

        static IEnumerable<string> JsonFiles(string folder)
        {
            if (!Directory.Exists(folder))
                return new string[0];
            return Directory.GetFiles(folder, "*.json")
                .OrderBy(path => path, StringComparer.Ordinal);
        }

        public static List<Entry> Themes()
        {
            var themes = new List<Entry>();
            IEnumerable<string> files = JsonFiles(Path.Combine(Feed.Root, "themes"))
                .Concat(JsonFiles(Path.Combine(Data, "themes")));
            foreach (string path in files)
            {
                string id = Path.GetFileNameWithoutExtension(path);
                if (!isName.IsMatch(id) || themes.Any(theme => theme.Id == id))
                    continue;
                object file = ReadTheme(path);
                if (file == null)
                    continue;
                string name = J.Text(file, "name", L.Code) ?? J.Text(file, "name", "en") ?? id;
                themes.Add(new Entry { Id = id, Name = name, File = file });
            }
            return themes.OrderBy(theme => theme.Id == FirstTheme ? 0 : 1).ToList();
        }

        public static List<Entry> Languages()
        {
            return JsonFiles(Path.Combine(Feed.Root, "lang"))
                .Select(path => new Entry
                {
                    Id = Path.GetFileNameWithoutExtension(path),
                    Name = J.Text(ReadJson(path), "language")
                })
                .Where(language => language.Name != null)
                .OrderBy(language => language.Id == "en" ? 0 : 1)
                .ToList();
        }

        /// <summary>Keeps a choice in the file that the page uses too, so both change together.
        /// Null: this one stays as it is.</summary>
        public static void Choose(string language, string theme)
        {
            var choice = new Dictionary<string, object>
            {
                { "language", language ?? Language },
                { "theme", theme ?? Theme },
                { "model", Model }
            };
            Log.Try("saving the language and the colours", () =>
            {
                Directory.CreateDirectory(Data);
                File.WriteAllText(LookFile, J.Write(choice), new UTF8Encoding(false));
            });
        }

        /// <summary>The folder with the pictures of a 3D model, or null. A person's own one comes
        /// first.</summary>
        public static string ModelFolder(string model)
        {
            if (model == null || !isName.IsMatch(model))
                return null;
            string[] folders =
            {
                Path.Combine(Data, "models", model),
                Path.Combine(Feed.Root, "web", "models", model)
            };
            return folders.FirstOrDefault(f => File.Exists(Path.Combine(f, "widget.json")));
        }

        // -- the language of Windows

        const uint LanguageNames = 8; // MUI_LANGUAGE_NAME: es-ES, and not a number

        [DllImport("kernel32.dll", CharSet = CharSet.Unicode)]
        static extern bool GetUserPreferredUILanguages(
            uint flags, out uint count, char[] buffer, ref uint size);

        /// <summary>The language of Windows itself, or the one that its dates are set to: the same
        /// choice as in lang.py.</summary>
        static string OfWindows()
        {
            var chosen = new List<string>();
            uint count, size = 0;
            if (GetUserPreferredUILanguages(LanguageNames, out count, null, ref size) && size > 0)
            {
                var names = new char[size];
                if (GetUserPreferredUILanguages(LanguageNames, out count, names, ref size))
                    chosen.AddRange(new string(names).Split('\0'));
            }
            chosen.Add(CultureInfo.CurrentCulture.Name);
            foreach (string full in chosen)
                foreach (string id in new[] { full, full.Split('-')[0] })
                    if (id != "en" && isLanguage.IsMatch(id) && File.Exists(LanguageFile(id)))
                        return id;
            return "en";
        }
    }
}
