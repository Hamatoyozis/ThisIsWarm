// Reads every hardware sensor through LibreHardwareMonitor and offers the numbers to the monitor.
// Runs as administrator, because only an administrator may talk to the PawnIO driver.
//
// It only reads: nothing here sets a fan, a voltage or any other control. The one thing it can be
// told is to stop. An approval for it cannot be turned into something else: it takes no path from
// whoever starts it, it loads libraries only from its own folder and from Windows, and it writes
// only into a folder that nobody but an administrator can change.
//
//   ThisIsWarm-sensors.exe                 reads until a minute after the monitor stopped
//   ThisIsWarm-sensors.exe --idle-exit 5   the same, with another number of seconds
//   ThisIsWarm-sensors.exe --report        also writes everything the library knows to
//                                          sensors-report.txt, beside its log
//   ThisIsWarm-sensors.exe --leave         tells the one that runs to stop, and waits for it.
//                                          For whoever replaces its files: they are in use until
//                                          then. It needs an administrator, as the reader does
//
// Exit codes: 0 it stopped as it should, 1 an error, 3 the shared memory is already there,
// 5 there is no safe folder for the report.
//
// The log is logs\sensors.log in an installed program, and data\sensors.log in any other copy.
// Every program of the user can change that data folder, and a link in it would lead an
// administrator's writing to any other file. So a reader that runs as administrator from such a
// copy keeps no log.
//
// Shared memory "Local\ThisIsWarm-sensors" (whoever sits at this PC may read it, not write it):
//   0 int32 magic 0x4D524157   4 int32 sequence (odd while being written)
//   8 int64 Unix time in ms   16 int32 length   20 UTF-8 JSON
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.IO.MemoryMappedFiles;
using System.Reflection;
using System.Runtime.CompilerServices;
using System.Runtime.InteropServices;
using System.Runtime.Versioning;
using System.Security.AccessControl;
using System.Security.Principal;
using System.Text;
using System.Threading;
using LibreHardwareMonitor.Hardware;
using Microsoft.Win32;

[assembly: AssemblyTitle("ThisIsWarm sensor reader")]
[assembly: AssemblyVersion("0.1.1.0")]
[assembly: TargetFramework(".NETFramework,Version=v4.8")]

/// <summary>The program: its arguments, its log, and when it stops. Nothing here may name a type of
/// the library in a field or in Main, because the library must not be loaded before Main has
/// limited where Windows looks for DLLs.</summary>
static class SensorReader
{
    const string MonitorAlive = @"Local\ThisIsWarm-running";
    const string LeaveName = @"Local\ThisIsWarm-sensors-leave";
    const int Stopped = 0, Failed = 1, AlreadyThere = 3, DriverCame = 4, NoSafeFolder = 5;
    const long LongestLog = 200000; // bytes

    const uint SearchApplicationFolder = 0x200, SearchSystem32 = 0x800;

    [DllImport("kernel32.dll", SetLastError = true)]
    static extern bool SetDefaultDllDirectories(uint flags);

    /// <summary>Where the log and the report go, or null when nothing may be written.</summary>
    static string logs;

    /// <summary>The library asks for the DLLs of graphics card makers by name, also when there is
    /// no such card. Without this limit Windows looks for them in the current folder and in PATH
    /// too, where any program of the user can put one.</summary>
    static int Main(string[] args)
    {
        if (!SetDefaultDllDirectories(SearchApplicationFolder | SearchSystem32))
            return Failed;
        return Begin(args);
    }

    [MethodImpl(MethodImplOptions.NoInlining)]
    static int Begin(string[] args)
    {
        string folder = AppDomain.CurrentDomain.BaseDirectory;
        // The library was built against slightly different versions of its own helper files.
        AppDomain.CurrentDomain.AssemblyResolve += delegate(object sender, ResolveEventArgs e)
        {
            string file = Path.Combine(folder, new AssemblyName(e.Name).Name + ".dll");
            return File.Exists(file) ? Assembly.LoadFrom(file) : null;
        };
        logs = LogFolder(Path.GetFullPath(Path.Combine(folder, @"..\..")));
        try
        {
            if (Array.IndexOf(args, "--leave") >= 0)
                return Leave();
            bool report = Array.IndexOf(args, "--report") >= 0;
            if (report && logs == null)
                return NoSafeFolder;
            int idleExit = IdleExit(args);
            int code = Run(idleExit, report);
            if (code != DriverCame)
                return code;
            // The library looks for the driver once, when it is loaded. So when the driver was
            // installed meanwhile, a new copy takes over. But an administrator does not start a
            // file that others can replace: there, the person starts the reader again.
            if (logs == null)
                return Stopped;
            Process.Start(new ProcessStartInfo(Assembly.GetExecutingAssembly().Location,
                "--idle-exit " + idleExit.ToString(CultureInfo.InvariantCulture))
            {
                UseShellExecute = false
            });
            return Stopped;
        }
        catch (Exception e)
        {
            Log(e.ToString());
            return Failed;
        }
    }

    /// <summary>How many seconds the reader stays after the monitor stopped.</summary>
    static int IdleExit(string[] args)
    {
        int at = Array.IndexOf(args, "--idle-exit");
        int seconds;
        if (at >= 0 && at + 1 < args.Length && int.TryParse(args[at + 1], NumberStyles.None,
                CultureInfo.InvariantCulture, out seconds))
            return seconds;
        return 60;
    }

    // -- the log

    static string LogFolder(string root)
    {
        bool installed = File.Exists(Path.Combine(root, "installed"));
        string folder = Path.Combine(root, installed ? "logs" : "data");
        var me = new WindowsPrincipal(WindowsIdentity.GetCurrent());
        if (!me.IsInRole(WindowsBuiltInRole.Administrator))
            return folder; // it can write nothing that the user could not write anyway
        try
        {
            return OnlyAdministratorsChange(folder) ? folder : null;
        }
        catch (IOException)
        {
            return null;
        }
        catch (UnauthorizedAccessException)
        {
            return null;
        }
    }

    /// <summary>Can nobody else put a link in the place of this folder, of one above it, or of a
    /// file in it?</summary>
    static bool OnlyAdministratorsChange(string folder)
    {
        const FileSystemRights Change = FileSystemRights.CreateFiles
            | FileSystemRights.WriteAttributes | FileSystemRights.Delete
            | FileSystemRights.DeleteSubdirectoriesAndFiles | FileSystemRights.ChangePermissions
            | FileSystemRights.TakeOwnership;
        const int GenericWriteOrAll = 0x50000000;
        for (var place = new DirectoryInfo(folder); place != null; place = place.Parent)
        {
            if (!place.Exists || (place.Attributes & FileAttributes.ReparsePoint) != 0)
                return false;
            DirectorySecurity security = place.GetAccessControl();
            if (!IsTrusted(security.GetOwner(typeof(SecurityIdentifier))))
                return false; // an owner may always change the rules
            foreach (FileSystemAccessRule rule in
                security.GetAccessRules(true, true, typeof(SecurityIdentifier)))
            {
                bool here = (rule.PropagationFlags & PropagationFlags.InheritOnly) == 0;
                int rights = (int)rule.FileSystemRights;
                bool changes = (rights & ((int)Change | GenericWriteOrAll)) != 0;
                if (rule.AccessControlType == AccessControlType.Allow && here && changes
                    && !IsTrusted(rule.IdentityReference))
                    return false;
            }
        }
        return true;
    }

    static bool IsTrusted(IdentityReference who)
    {
        // the service that installs the updates of Windows owns its folders
        const string TrustedInstaller =
            "S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464";
        var sid = (SecurityIdentifier)who;
        return sid.IsWellKnown(WellKnownSidType.BuiltinAdministratorsSid)
            || sid.IsWellKnown(WellKnownSidType.LocalSystemSid) || sid.Value == TrustedInstaller;
    }

    static void Log(string text)
    {
        if (logs == null)
            return;
        try
        {
            Directory.CreateDirectory(logs);
            string file = Path.Combine(logs, "sensors.log");
            if (File.Exists(file) && new FileInfo(file).Length > LongestLog)
                File.Delete(file);
            File.AppendAllText(file, DateTime.Now.ToString("s") + " " + text + Environment.NewLine);
        }
        catch (IOException)
        {
        }
        catch (UnauthorizedAccessException)
        {
        }
    }

    // -- when it stops

    static int Leave()
    {
        EventWaitHandle leave;
        if (!EventWaitHandle.TryOpenExisting(LeaveName, EventWaitHandleRights.Modify, out leave))
            return Stopped; // none is running
        using (leave)
            leave.Set();
        for (int i = 0; i < 100; i++)
        {
            if (!SharedMemory.IsThere())
                return Stopped;
            Thread.Sleep(100);
        }
        return Failed;
    }

    /// <summary>The event that --leave sets, and the installer. One that is there already belongs
    /// to another program, and that program could end the reader whenever it likes: it is not
    /// listened to, and the reader stops only after the monitor.</summary>
    static EventWaitHandle LeaveEvent()
    {
        var security = new EventWaitHandleSecurity();
        SecurityIdentifier[] mayStopIt =
        {
            new SecurityIdentifier(WellKnownSidType.BuiltinAdministratorsSid, null),
            WindowsIdentity.GetCurrent().Owner // the same, except when it runs as a regular user
        };
        foreach (SecurityIdentifier who in mayStopIt)
            security.AddAccessRule(new EventWaitHandleAccessRule(
                who, EventWaitHandleRights.FullControl, AccessControlType.Allow));
        try
        {
            bool isNew;
            var leave = new EventWaitHandle(
                false, EventResetMode.ManualReset, LeaveName, out isNew, security);
            if (isNew)
                return leave;
            leave.Dispose();
        }
        catch (UnauthorizedAccessException)
        {
        }
        catch (WaitHandleCannotBeOpenedException) // the name of a mutex or of something else
        {
        }
        Log("another program already uses the name " + LeaveName + ", so nothing listens to it");
        return new EventWaitHandle(false, EventResetMode.ManualReset);
    }

    static bool MonitorRuns()
    {
        try
        {
            Mutex alive;
            if (!Mutex.TryOpenExisting(MonitorAlive, MutexRights.Synchronize, out alive))
                return false;
            alive.Dispose();
            return true;
        }
        catch (UnauthorizedAccessException)
        {
            // It is there. The monitor runs as the person at this PC, and the approval was given
            // with the password of another account.
            return true;
        }
    }

    /// <summary>The version of the PawnIO driver that is installed, or null.</summary>
    static string Driver()
    {
        const string Entry = @"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\PawnIO";
        using (RegistryKey key = Registry.LocalMachine.OpenSubKey(Entry))
            return key == null ? null : key.GetValue("DisplayVersion") as string;
    }

    static int Run(int idleExit, bool report)
    {
        using (SharedMemory memory = SharedMemory.Create())
        {
            if (memory == null)
            {
                Log("not started: the name " + SharedMemory.Name + " is taken, by a reader that"
                    + " runs already or by another program");
                return AlreadyThere;
            }
            string driver = Driver();
            Log("started, " + (driver != null
                ? "PawnIO " + driver
                : "and the PawnIO driver is not installed: the CPU and the motherboard cannot be"
                    + " read"));
            using (EventWaitHandle leave = LeaveEvent())
            using (var sensors = new Sensors())
            {
                // A clock that nobody can set. The time of the day may jump in both directions.
                Stopwatch clock = Stopwatch.StartNew();
                TimeSpan monitorSeen = TimeSpan.Zero;
                for (int round = 1;; round++)
                {
                    TimeSpan start = clock.Elapsed;
                    sensors.Update(start);
                    memory.Write(sensors.ToJson());
                    if (report && round == 2) // some sensors have a value only the second time
                        File.WriteAllText(
                            Path.Combine(logs, "sensors-report.txt"), sensors.Report());

                    if (MonitorRuns())
                        monitorSeen = clock.Elapsed;
                    if ((clock.Elapsed - monitorSeen).TotalSeconds > idleExit)
                        return Stopped;
                    if (driver == null && round % 5 == 0 && Driver() != null)
                        return DriverCame;
                    TimeSpan left = start + TimeSpan.FromSeconds(1) - clock.Elapsed;
                    if (leave.WaitOne(left > TimeSpan.Zero ? left : TimeSpan.Zero))
                        return Stopped;
                }
            }
        }
    }
}

/// <summary>The place where the monitor finds the readings. The top of this file describes
/// it.</summary>
sealed class SharedMemory : IDisposable
{
    public const string Name = @"Local\ThisIsWarm-sensors";
    const int Magic = 0x4D524157;
    const int MagicAt = 0, SequenceAt = 4, TimeAt = 8, LengthAt = 16, JsonAt = 20;
    const int Capacity = 256 * 1024;

    readonly MemoryMappedFile map;
    readonly MemoryMappedViewAccessor view;
    int sequence;

    SharedMemory(MemoryMappedFile map)
    {
        this.map = map;
        view = map.CreateViewAccessor();
        view.Write(MagicAt, Magic);
    }

    /// <summary>Null when the name is taken. What is there already is never used: whoever made it
    /// could change the readings.</summary>
    public static SharedMemory Create()
    {
        // The one who sits at the PC is not always the administrator who approved the reader.
        var security = new MemoryMappedFileSecurity();
        security.AddAccessRule(new AccessRule<MemoryMappedFileRights>(
            new SecurityIdentifier(WellKnownSidType.InteractiveSid, null),
            MemoryMappedFileRights.Read, AccessControlType.Allow));
        security.AddAccessRule(new AccessRule<MemoryMappedFileRights>(
            new SecurityIdentifier(WellKnownSidType.BuiltinAdministratorsSid, null),
            MemoryMappedFileRights.FullControl, AccessControlType.Allow));
        try
        {
            return new SharedMemory(MemoryMappedFile.CreateNew(Name, Capacity,
                MemoryMappedFileAccess.ReadWrite, MemoryMappedFileOptions.None, security,
                HandleInheritability.None));
        }
        catch (IOException)
        {
            return null;
        }
        catch (UnauthorizedAccessException) // it is there, and belongs to somebody with more rights
        {
            return null;
        }
    }

    public static bool IsThere()
    {
        try
        {
            MemoryMappedFile.OpenExisting(Name, MemoryMappedFileRights.Read).Dispose();
            return true;
        }
        catch (FileNotFoundException)
        {
            return false;
        }
    }

    public void Write(string text)
    {
        byte[] json = Encoding.UTF8.GetBytes(text);
        if (json.Length > Capacity - JsonAt)
            throw new InvalidOperationException("too many sensors for the shared memory");
        var epoch = new DateTime(1970, 1, 1, 0, 0, 0, DateTimeKind.Utc);
        view.Write(SequenceAt, ++sequence);
        Thread.MemoryBarrier();
        view.Write(TimeAt, (long)(DateTime.UtcNow - epoch).TotalMilliseconds);
        view.Write(LengthAt, json.Length);
        view.WriteArray(JsonAt, json, 0, json.Length);
        Thread.MemoryBarrier();
        view.Write(SequenceAt, ++sequence);
    }

    public void Dispose()
    {
        view.Dispose();
        map.Dispose();
    }
}

/// <summary>What the library knows about the hardware of this PC.</summary>
sealed class Sensors : IDisposable
{
    /// <summary>In seconds: soon, but long enough to count something.</summary>
    const int SecondTimeAfter = 5;

    readonly Computer computer;
    readonly Dictionary<IHardware, TimeSpan> due = new Dictionary<IHardware, TimeSpan>();
    readonly Dictionary<IHardware, string> failed = new Dictionary<IHardware, string>();

    /// <summary>The disks that were asked only once. The library counts how busy a disk is from the
    /// time before, so what it says the first time is wrong, and usually 100%.</summary>
    readonly HashSet<IHardware> askedOnce = new HashSet<IHardware>();

    public Sensors()
    {
        // Not enabled: memory modules, because reading them uses the bus that RGB software writes
        // to; network and battery.
        computer = new Computer
        {
            IsCpuEnabled = true,
            IsMotherboardEnabled = true,
            IsGpuEnabled = true,
            IsStorageEnabled = true,
            IsControllerEnabled = true,
            IsPsuEnabled = true
        };
        computer.Open();
    }

    public void Dispose()
    {
        computer.Close();
    }

    /// <summary>How often this kind of hardware is asked, in seconds.</summary>
    static int Pace(HardwareType type)
    {
        switch (type)
        {
            case HardwareType.Cpu:
                return 1;
            case HardwareType.Motherboard:
                return 2;
            case HardwareType.Storage:
                return 60;
            default:
                return 5;
        }
    }

    /// <summary>Asks the hardware whose turn it is. One that fails does not stop the others: the
    /// monitor gets its error.</summary>
    public void Update(TimeSpan now)
    {
        foreach (IHardware hardware in computer.Hardware)
        {
            TimeSpan next;
            bool isFirst = !due.TryGetValue(hardware, out next);
            if (!isFirst && now < next)
                continue;
            int pace = Pace(hardware.HardwareType);
            if (!isFirst)
                askedOnce.Remove(hardware);
            else if (hardware.HardwareType == HardwareType.Storage)
            {
                askedOnce.Add(hardware);
                pace = SecondTimeAfter;
            }
            // a little less, so that a round that starts early is not left out
            due[hardware] = now + TimeSpan.FromSeconds(pace - 0.1);
            try
            {
                Update(hardware);
                failed.Remove(hardware);
            }
            catch (Exception e)
            {
                failed[hardware] = e.GetType().Name + ": " + e.Message;
            }
        }
    }

    static void Update(IHardware hardware)
    {
        hardware.Update();
        foreach (IHardware part in hardware.SubHardware)
            Update(part);
    }

    public string Report()
    {
        return computer.GetReport();
    }

    public string ToJson()
    {
        Version library = typeof(Computer).Assembly.GetName().Version;
        Version driver = LibreHardwareMonitor.PawnIo.PawnIo.Version;
        var hardware = new List<string>();
        foreach (IHardware one in computer.Hardware)
            Add(hardware, one, null);
        return "{\"library\":" + Quote("LibreHardwareMonitor " + library.ToString(3))
            + ",\"driver\":" + (driver == null ? "null" : Quote("PawnIO " + driver))
            + ",\"hardware\":[" + string.Join(",", hardware) + "]}";
    }

    /// <summary>One piece of hardware, and then its parts: they come after it in the same
    /// list.</summary>
    void Add(List<string> all, IHardware hardware, string parent)
    {
        string id = hardware.Identifier.ToString();
        var sensors = new List<string>();
        foreach (ISensor sensor in hardware.Sensors)
        {
            bool isCounted = sensor.SensorType == SensorType.Load
                || sensor.SensorType == SensorType.Throughput;
            float? value = isCounted && askedOnce.Contains(hardware) ? null : sensor.Value;
            sensors.Add("[" + Quote(sensor.Identifier.ToString()) + "," + Quote(sensor.Name) + ","
                + Quote(sensor.SensorType.ToString()) + "," + Number(value) + "]");
        }
        string error;
        all.Add("{\"id\":" + Quote(id) + ",\"name\":" + Quote(hardware.Name)
            + ",\"type\":" + Quote(hardware.HardwareType.ToString())
            + ",\"parent\":" + (parent == null ? "null" : Quote(parent))
            + (failed.TryGetValue(hardware, out error) ? ",\"error\":" + Quote(error) : "")
            + ",\"sensors\":[" + string.Join(",", sensors) + "]}");
        foreach (IHardware part in hardware.SubHardware)
            Add(all, part, id);
    }

    /// <summary>Null when there is no reading: a missing number is never written as 0.</summary>
    static string Number(float? value)
    {
        if (value == null || float.IsNaN(value.Value) || float.IsInfinity(value.Value))
            return "null";
        return value.Value.ToString("0.####", CultureInfo.InvariantCulture);
    }

    static string Quote(string text)
    {
        var quoted = new StringBuilder("\"");
        foreach (char ch in text ?? "")
        {
            if (ch == '"' || ch == '\\')
                quoted.Append('\\').Append(ch);
            else if (ch < 0x20)
                quoted.Append("\\u").Append(((int)ch).ToString("x4"));
            else
                quoted.Append(ch);
        }
        return quoted.Append('"').ToString();
    }
}
