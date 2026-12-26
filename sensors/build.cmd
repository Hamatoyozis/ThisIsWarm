@echo off
rem Builds bin\ThisIsWarm-sensors.exe with the compiler that is part of Windows.
setlocal
cd /d "%~dp0"
set "LIBRARIES=..\vendor\lhm-0.9.6"
set "CSC=%SystemRoot%\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
if not exist bin mkdir bin

rem LibreHardwareMonitor, and what it needs
for %%f in (
  LibreHardwareMonitorLib
  BlackSharp.Core
  DiskInfoToolkit
  HidSharp
  RAMSPDToolkit-NDD
  Microsoft.Bcl.AsyncInterfaces
  Microsoft.Bcl.HashCode
  System.Buffers
  System.CodeDom
  System.Collections.Immutable
  System.Formats.Nrbf
  System.IO.Pipelines
  System.Memory
  System.Numerics.Vectors
  System.Reflection.Metadata
  System.Resources.Extensions
  System.Runtime.CompilerServices.Unsafe
  System.Security.AccessControl
  System.Security.Principal.Windows
  System.Text.Encodings.Web
  System.Text.Json
  System.Threading.AccessControl
  System.Threading.Tasks.Extensions
) do copy /y "%LIBRARIES%\%%f.dll" bin >nul || exit /b 1

"%CSC%" /nologo /optimize /platform:x64 /target:winexe ^
 /out:bin\ThisIsWarm-sensors.exe /win32icon:..\app\icon.ico ^
 /r:bin\LibreHardwareMonitorLib.dll /r:System.Core.dll ^
 SensorReader.cs
