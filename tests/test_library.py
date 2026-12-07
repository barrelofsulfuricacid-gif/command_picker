import os
import tempfile
import unittest
from pathlib import Path

from command_picker.library import ALL_SYSTEMS, AUTOMATIC, Library
from command_picker.runner import Task


class LibraryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.lib = Library(self.directory / "library")
        self.addCleanup(self.lib.db.close)
        self.local = self.lib.machines()[0]

    def test_filters_scope_usage_and_persistence(self):
        l = self.lib
        def remote(name, system):
            key = l.save_machine(dict(name=name, os=system, host="localhost", username="test",
                                      port=22, auth="Automatic", keyfile=""))
            return next(m for m in l.machines() if m["id"] == key)
        linux = remote("Linux VM", "Linux")
        windows = remote("Windows VM", "Windows")
        mac = remote("Mac", "macOS")
        category = l.category("Maintenance")
        values = dict(name="Linux tool", script="echo test", category=category, shell="sh",
                      system="Linux", cwd="")
        linux_only = l.save_command(values)
        shared = l.save_command(dict(values, name="Shared", system="Linux and macOS"))
        def rows(machine, sort="Recent"):
            return [c for _, commands in l.groups(machine, sort) for c in commands]
        self.assertTrue(all(c["shell"] != "PowerShell" for c in rows(linux)))
        self.assertIn(shared, [c["id"] for c in rows(mac)])
        self.assertNotIn(linux_only, [c["id"] for c in rows(mac)])
        self.assertNotIn(shared, [c["id"] for c in rows(windows)])
        l.used(linux["id"], linux_only)
        l.used(linux["id"], shared)
        l.used(linux["id"], linux_only)
        for sort in ("Recent", "Most used"):
            self.assertEqual([c["id"] for c in rows(linux, sort) if c["category"] == category], [linux_only, shared])
        self.assertIsNone(next(c for c in rows(mac) if c["id"] == shared)["last_used"])
        other = Library(self.directory / "library")
        self.assertEqual(len(other.machines()), 4)
        other.db.close()
        l.remove("machines", linux["id"])
        self.assertIn(shared, [c["id"] for c in rows(mac)])
        second_linux = remote("Another Linux machine", "Linux")
        self.assertIn(linux_only, [c["id"] for c in rows(second_linux)])

    def test_upgrade_preserves_commands_and_usage(self):
        lib = self.lib
        machine = lib.save_machine(dict(name="Old connection", os="Linux", host="lab", username="u",
                                         port=22, auth="Automatic", keyfile=""))
        saved = lib.save_command(dict(name="Custom tool", script="echo hello", category=1, shell="sh",
                                      system="Linux", cwd="/tmp"))
        with lib.db:
            lib.db.execute("ALTER TABLE commands ADD COLUMN machine INTEGER REFERENCES machines ON DELETE CASCADE")
            lib.db.execute("UPDATE commands SET machine=? WHERE id=?", (machine, saved))
        lib.used(machine, saved)
        upgraded = Library(self.directory / "library")
        self.addCleanup(upgraded.db.close)
        self.assertEqual(upgraded.all("SELECT times FROM usage WHERE machine=? AND command=?", (machine, saved)),
                         [{"times": 1}])
        upgraded.remove("machines", machine)
        self.assertEqual(upgraded.all("SELECT name,script,cwd FROM commands WHERE id=?", (saved,)),
                         [dict(name="Custom tool", script="echo hello", cwd="/tmp")])

    def test_portable_command_uses_target_shell(self):
        task = Task(self.local, dict(system=ALL_SYSTEMS, shell=AUTOMATIC, cwd="", script="echo portable"))
        task.start()
        self.assertTrue(task.done.wait(15))
        self.assertEqual(task.code, 0, str(task.error))
        self.assertEqual(task.output().strip(), "portable")

    def test_local_output_exit_and_cwd(self):
        win = os.name == "nt"
        task = Task(self.local, dict(system=self.local["os"], shell="PowerShell" if win else "sh",
                                     cwd=str(self.directory), script=("Write-Output (Get-Location).Path" if win else "pwd")
                                     + "\n" + ("Write-Output 'héllo'" if win else "printf 'héllo\\n'") + "\nexit 7"))
        task.start()
        self.assertTrue(task.done.wait(15))
        self.assertEqual(task.code, 7, task.output() + str(task.error))
        self.assertIn("héllo", task.output())
        self.assertIn(self.directory.name, task.output())

    def test_stop_quiet_process(self):
        import time
        win = os.name == "nt"
        task = Task(self.local, dict(system=self.local["os"], shell="PowerShell" if win else "sh",
                                     cwd="", script="Start-Sleep 120" if win else "sleep 120"))
        task.start()
        deadline = time.monotonic() + 10
        while not task.started and not task.done.is_set() and time.monotonic() < deadline:
            time.sleep(.02)
        task.stop.set()
        self.assertTrue(task.done.wait(10))
        self.assertEqual(task.status, "Stopped")

    @unittest.skipUnless(os.name == "nt", "Windows command shell")
    def test_cmd_multiline(self):
        task = Task(self.local, dict(system="Windows", shell="cmd", cwd="",
                                     script="echo first\necho second\nexit /b 4"))
        task.start()
        self.assertTrue(task.done.wait(15))
        self.assertEqual(task.code, 4, str(task.error) + task.output())
        self.assertIn("first", task.output())
        self.assertIn("second", task.output())
