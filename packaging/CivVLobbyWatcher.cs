// Per-user background launcher. It observes process names and session IDs only.
using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Threading;
using Microsoft.Win32.SafeHandles;

[assembly: AssemblyTitle("Civ V Lobby Notes Game Watcher")]
[assembly: AssemblyProduct("Civ V Lobby Notes")]

internal static class CivVLobbyWatcher
{
    private const string WatcherMutex = @"Local\CivVLobbyNotesGameWatcher";
    private const string OverlayMutex = @"Local\CivVLobbyNotesApp";
    private const string StopEventPrefix = @"Local\CivVLobbyNotesStopWatcher.";
    private const int PollMilliseconds = 2000;
    private static readonly HashSet<string> GameImages = new HashSet<string>(
        new[] { "CivilizationV.exe", "CivilizationV_DX11.exe", "CivilizationV_Tablet.exe", "CivilizationV_Vulkan.exe" },
        StringComparer.OrdinalIgnoreCase);

    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    private struct ProcessEntry
    {
        public uint Size, Usage, ProcessId;
        public UIntPtr DefaultHeap;
        public uint ModuleId, Threads, ParentId;
        public int Priority;
        public uint Flags;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 260)]
        public string Image;
    }

    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern SafeFileHandle CreateToolhelp32Snapshot(uint flags, uint processId);
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true, ExactSpelling = true)]
    private static extern bool Process32FirstW(SafeFileHandle snapshot, ref ProcessEntry entry);
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true, ExactSpelling = true)]
    private static extern bool Process32NextW(SafeFileHandle snapshot, ref ProcessEntry entry);
    [DllImport("kernel32.dll")]
    private static extern bool ProcessIdToSessionId(uint processId, out uint sessionId);

    private static HashSet<uint> GameProcesses(uint session)
    {
        var ids = new HashSet<uint>();
        using (var snapshot = CreateToolhelp32Snapshot(2, 0)) // TH32CS_SNAPPROCESS
        {
            if (snapshot.IsInvalid) return null;
            var entry = new ProcessEntry { Size = (uint)Marshal.SizeOf(typeof(ProcessEntry)) };
            bool found = Process32FirstW(snapshot, ref entry);
            while (found)
            {
                uint ownerSession;
                if (GameImages.Contains(entry.Image) &&
                    ProcessIdToSessionId(entry.ProcessId, out ownerSession) && ownerSession == session)
                    ids.Add(entry.ProcessId);
                found = Process32NextW(snapshot, ref entry);
            }
            if (Marshal.GetLastWin32Error() != 18) return null; // ERROR_NO_MORE_FILES
        }
        return ids;
    }

    private static bool StartOverlay()
    {
        Mutex running;
        if (Mutex.TryOpenExisting(OverlayMutex, out running))
        {
            running.Dispose();
            return true;
        }
        string executable = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "CivVLobbyNotes.exe");
        try
        {
            using (Process child = Process.Start(new ProcessStartInfo(executable, "--start-in-tray")
            {
                UseShellExecute = false,
                CreateNoWindow = true,
                WorkingDirectory = AppDomain.CurrentDomain.BaseDirectory
            })) return child != null;
        }
        catch (Win32Exception) { return false; } // Retry next poll if the app is temporarily unavailable.
    }

    private static int Watch(Process self)
    {
        using (var stop = new EventWaitHandle(false, EventResetMode.ManualReset, StopEventPrefix + self.Id))
        {
            bool first;
            using (var singleton = new Mutex(false, WatcherMutex, out first))
            {
                if (!first) return 0;
                uint session = (uint)self.SessionId;
                var previous = new HashSet<uint>();
                do
                {
                    var current = GameProcesses(session);
                    // An unreadable snapshot says nothing about the previous session.
                    if (current == null) continue;
                    // Track PIDs so an exit/relaunch between two polls is still detected.
                    if (current.Count > 0 && !previous.Overlaps(current) && !StartOverlay()) continue;
                    previous = current;
                } while (!stop.WaitOne(PollMilliseconds));
            }
        }
        return 0;
    }

    private static int StopWatchers(Process self)
    {
        foreach (var candidate in Process.GetProcessesByName(self.ProcessName))
        {
            using (candidate)
            {
                try
                {
                    if (candidate.Id == self.Id || candidate.SessionId != self.SessionId) continue;
                    // Only this app's watcher creates this PID-specific stop event.
                    // Waiting for process exit also releases the EXE for Inno Setup.
                    var deadline = Stopwatch.StartNew();
                    while (!candidate.HasExited)
                    {
                        EventWaitHandle stop;
                        if (EventWaitHandle.TryOpenExisting(StopEventPrefix + candidate.Id, out stop))
                        {
                            using (stop) stop.Set();
                            if (!candidate.WaitForExit(5000)) return 1;
                            break;
                        }
                        // A process may still be initializing the .NET runtime.
                        if (deadline.ElapsedMilliseconds >= 2500) return 1;
                        candidate.WaitForExit(50);
                    }
                }
                catch (InvalidOperationException) { } // Exited between enumeration and inspection.
            }
        }
        return 0;
    }

    private static int Main(string[] args)
    {
        try
        {
            using (var self = Process.GetCurrentProcess())
            {
                if (args.Length == 0) return Watch(self);
                if (args.Length == 1 && args[0] == "--stop") return StopWatchers(self);
                return 2;
            }
        }
        catch (UnauthorizedAccessException) { return 1; }
        catch (Win32Exception) { return 1; }
        catch (IOException) { return 1; }
    }
}
