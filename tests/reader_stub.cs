// Stands in for LibreHardwareMonitorLib.dll in test_reader.py: a processor and a disk. Each has one
// sensor, whose value is how many times it was asked. No driver and no real hardware is touched.
using System;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Text;

[assembly: AssemblyVersion("0.9.6.0")]

namespace LibreHardwareMonitor.PawnIo
{
    public static class PawnIo
    {
        public static Version Version { get { return null; } }
    }
}

namespace LibreHardwareMonitor.Hardware
{
    public enum HardwareType
    {
        Cpu,
        Motherboard,
        Storage
    }

    public enum SensorType
    {
        Temperature,
        Load,
        Throughput
    }

    public interface ISensor
    {
        string Identifier { get; }
        string Name { get; }
        SensorType SensorType { get; }
        float? Value { get; }
    }

    public interface IHardware
    {
        string Identifier { get; }
        string Name { get; }
        HardwareType HardwareType { get; }
        IHardware[] SubHardware { get; }
        ISensor[] Sensors { get; }
        void Update();
    }

    class Part : IHardware, ISensor
    {
        int asked;

        public Part(HardwareType type, SensorType sensor, string name)
        {
            HardwareType = type;
            SensorType = sensor;
            Name = name;
        }

        public string Identifier { get { return "/" + HardwareType + "/0"; } }
        public string Name { get; private set; }
        public HardwareType HardwareType { get; private set; }
        public IHardware[] SubHardware { get { return new IHardware[0]; } }
        public ISensor[] Sensors { get { return new ISensor[] { this }; } }
        public SensorType SensorType { get; private set; }
        public float? Value { get { return asked; } }

        public void Update() { asked++; }
    }

    public class Computer
    {
        public bool IsCpuEnabled, IsMotherboardEnabled, IsGpuEnabled, IsStorageEnabled,
            IsControllerEnabled, IsPsuEnabled;

        public IHardware[] Hardware { get; private set; }

        // The real library asks in this way for the DLL of a maker of graphics cards.
        [DllImport("tiw-planted.dll", CharSet = CharSet.Unicode, EntryPoint = "VerLanguageNameW")]
        static extern uint Planted(uint language, StringBuilder name, uint size);

        [DllImport("version.dll", CharSet = CharSet.Unicode, EntryPoint = "VerLanguageNameW")]
        static extern uint OfWindows(uint language, StringBuilder name, uint size);

        public void Open()
        {
            OfWindows(1033, new StringBuilder(99), 99);
            string name = "nothing planted was loaded";
            try
            {
                Planted(1033, new StringBuilder(99), 99);
                name = "a planted DLL was loaded";
            }
            catch (DllNotFoundException)
            {
            }
            Hardware = new IHardware[]
            {
                new Part(HardwareType.Cpu, SensorType.Temperature, name),
                new Part(HardwareType.Storage, SensorType.Load, "a disk")
            };
        }

        public void Close() { }

        public string GetReport() { return "a report"; }
    }

    /// <summary>The time of the day on a PC whose clock is set back by an hour after two
    /// seconds.</summary>
    public static class SetBack
    {
        static readonly DateTime start = DateTime.UtcNow;

        public static DateTime UtcNow
        {
            get
            {
                DateTime now = DateTime.UtcNow;
                return (now - start).TotalSeconds < 2 ? now : now.AddHours(-1);
            }
        }
    }
}
