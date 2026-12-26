// What went wrong, in data\widgets.log.
using System;
using System.Collections.Generic;
using System.IO;
using System.Net;

namespace ThisIsWarm
{
    static class Log
    {
        const long Longest = 200000; // bytes; after that the file begins again

        /// <summary>Off while the installer runs this program as an administrator: every program of
        /// the user can put a link in the place of this file.</summary>
        public static bool ToFile = true;

        /// <summary>The last problem of every part, because most of them come again every
        /// second.</summary>
        static readonly Dictionary<string, string> last = new Dictionary<string, string>();

        public static string FilePath { get { return Path.Combine(Wear.Data, "widgets.log"); } }

        /// <summary>Does this, and answers whether it went well. What fails is written down, and
        /// does not stop the parts that come after it.</summary>
        public static bool Try(string part, Action act)
        {
            try
            {
                act();
            }
            catch (Exception e)
            {
                Write(part, e);
                return false;
            }
            lock (last)
                last.Remove(part);
            return true;
        }

        /// <summary>The same problem of the same part is written once. Where in the code a request
        /// failed says nothing, so that is left out.</summary>
        public static void Write(string part, Exception problem)
        {
            lock (last)
            {
                string before;
                if (last.TryGetValue(part, out before) && before == problem.Message)
                    return;
                last[part] = problem.Message;
                if (!ToFile)
                    return;
                string text = problem is WebException ? problem.Message : problem.ToString();
                try
                {
                    Directory.CreateDirectory(Wear.Data);
                    var file = new FileInfo(FilePath);
                    if (file.Exists && file.Length > Longest)
                        file.Delete();
                    File.AppendAllText(FilePath, DateTime.Now.ToString("s") + " " + part + ": "
                        + text + Environment.NewLine);
                }
                catch (IOException)
                {
                }
                catch (UnauthorizedAccessException)
                {
                }
            }
        }
    }
}
