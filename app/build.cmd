@echo off
rem Builds ..\ThisIsWarm.exe with the compiler that is part of Windows. Nothing is downloaded or
rem installed.
setlocal
cd /d "%~dp0"
set "NET=%SystemRoot%\Microsoft.NET\Framework64\v4.0.30319"

"%NET%\csc.exe" /nologo /codepage:65001 /optimize /platform:x64 /target:winexe ^
 /out:..\ThisIsWarm.exe /win32icon:icon.ico /win32manifest:app.manifest ^
 /resource:theme.xaml,theme.xaml /resource:icon.ico,icon.ico ^
 /lib:"%NET%\WPF" ^
 /r:PresentationCore.dll /r:PresentationFramework.dll /r:WindowsBase.dll /r:System.Xaml.dll ^
 /r:UIAutomationProvider.dll /r:UIAutomationTypes.dll ^
 /r:System.Core.dll /r:System.Drawing.dll /r:System.Web.Extensions.dll ^
 /r:System.Windows.Forms.dll ^
 *.cs
