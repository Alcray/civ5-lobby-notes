"""Isolated Windows bridge installation tests. Uses only temporary game fixtures."""
import ctypes
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


BRIDGE = Path(__file__).resolve().parents[1] / "integration" / "Install-Bridge.ps1"
LAYOUTS = ("Assets/UI/FrontEnd/Multiplayer/StagingRoom.xml", "Assets/UI/InGame/InGame.xml",
           "Assets/DLC/Expansion/UI/InGame/InGame.xml", "Assets/DLC/Expansion2/UI/InGame/InGame.xml")


@unittest.skipUnless(os.name == "nt", "Windows PowerShell integration test")
class BridgeInstallation(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.game, self.profile = self.home / "Игра", self.home / "Profile"
        self.profile.mkdir()
        # The tested installer always receives explicit fixture roots. Stub
        # process discovery too, so running this suite never inspects a game.
        self.runner = self.home / "fixture.ps1"
        self.runner.write_text(
            "param($ScriptPath, $GamePath, $UserPath, [switch]$Uninstall, [switch]$Running)\n"
            "function Get-Process { [CmdletBinding()] param([string[]]$Name)\n"
            "if ($Running) { [pscustomobject]@{Path=(Join-Path $GamePath 'CivilizationV.exe')} } }\n"
            "& $ScriptPath -GamePath $GamePath -UserPath $UserPath -Uninstall:$Uninstall\n"
            "exit $LASTEXITCODE\n", encoding="ascii")
        self.config = self.profile / "config.ini"
        self.config.write_bytes(b"[Settings]\r\nLoggingEnabled = 0   ; custom\r\n")
        for rel in LAYOUTS:
            layout = self.game / rel
            layout.parent.mkdir(parents=True, exist_ok=True)
            layout.write_bytes(b'\xef\xbb\xbf<?xml version="1.0"?>\n<Context><!-- Other mod --></Context>\n')
        (self.game / "CivilizationV.exe").touch()

    def snapshot(self):
        return {p.relative_to(self.home): p.read_bytes() for p in self.home.rglob("*") if p.is_file()}

    def invoke(self, *args, expect_success=True, script=BRIDGE):
        command = ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                   "-File", str(self.runner), "-ScriptPath", str(script), "-GamePath", str(self.game),
                   "-UserPath", str(self.profile), *args]
        result = subprocess.run(command, capture_output=True, timeout=30)
        self.assertEqual(result.returncode == 0, expect_success, result.stdout + result.stderr)

    def test_install_steam_repair_uninstall_preserves_mods(self):
        before = self.snapshot()
        self.invoke()
        installed = self.snapshot()
        self.assertIn(b"LoggingEnabled = 1   ; custom", self.config.read_bytes())
        for rel in LAYOUTS:
            self.assertEqual((self.game / rel).read_bytes().count(b"<!-- Civ5LedgerBridge v1 -->"), 1)
        self.invoke()
        self.assertEqual(installed, self.snapshot())
        # A Steam verification might reset one of the shipped game layouts.
        victim = self.game / LAYOUTS[0]
        victim.write_bytes(before[victim.relative_to(self.home)])
        self.invoke()
        self.assertEqual(installed, self.snapshot())
        victim.write_bytes(victim.read_bytes().replace(b"Other mod", b"My edit"))
        before[victim.relative_to(self.home)] = before[victim.relative_to(self.home)].replace(b"Other mod", b"My edit")
        self.invoke("-Uninstall")
        self.invoke("-Uninstall")
        self.assertEqual(before, self.snapshot())

    def test_user_enabled_logging_stays_enabled(self):
        self.config.write_bytes(b"[Settings]\nLoggingEnabled=1\n")
        before = self.snapshot()
        self.invoke()
        self.invoke("-Uninstall")
        self.assertEqual(before, self.snapshot())

    def test_locked_config_rolls_back_all_previous_writes(self):
        before = self.snapshot()
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        open_file = kernel.CreateFileW
        open_file.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p,
                              ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p]
        open_file.restype = ctypes.c_void_p
        handle = open_file(str(self.config), 0x80000000, 1, None, 3, 128, None)
        self.assertNotEqual(handle, ctypes.c_void_p(-1).value)
        try:
            self.invoke(expect_success=False)
        finally:
            kernel.CloseHandle(ctypes.c_void_p(handle))
        self.assertEqual(before, self.snapshot())

    def test_upgrade_and_remove_from_a_later_release(self):
        # A newer executable may ship new resource bytes or different EOLs.
        v2 = self.home / "version2"
        shutil.copytree(BRIDGE.parent, v2)
        lua = v2 / "Civ5LedgerBridge.lua"
        lua.write_bytes(lua.read_bytes() + b"\n-- v2\n")
        newer = v2 / BRIDGE.name
        before = self.snapshot()
        self.invoke()
        self.invoke(script=newer)
        installed = self.snapshot()
        self.assertEqual(lua.read_bytes(), (self.game / "Assets/UI" / lua.name).read_bytes())
        self.invoke(script=newer)
        self.assertEqual(installed, self.snapshot())
        self.invoke("-Uninstall", script=newer)
        self.assertEqual(before, self.snapshot())
        self.invoke()
        self.invoke("-Uninstall", script=newer)  # remove v1 directly with v2 code
        self.assertEqual(before, self.snapshot())

    def test_local_edits_conflict_and_leave_other_files_untouched(self):
        self.invoke()
        existing = self.game / "Assets/UI/Civ5LedgerBridge.lua"
        existing.write_bytes(existing.read_bytes() + b"\n-- third party edit\n")
        before = self.snapshot()
        self.invoke(expect_success=False)
        self.invoke("-Uninstall", expect_success=False)
        self.assertEqual(before, self.snapshot())

    def test_running_game_guard_never_modifies_files(self):
        before = self.snapshot()
        self.invoke("-Running", expect_success=False)
        self.assertEqual(before, self.snapshot())


if __name__ == "__main__":
    unittest.main()
