import os
import tempfile
import unittest
from pathlib import Path

from command_picker.library import LOCAL, Library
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
        values = dict(name="Scope test", script="echo test", category=category, shell="sh",
                      system="Linux", machine=linux["id"], cwd="")
        owned = l.save_command(values)
        shared = l.save_command(dict(values, name="Shared", system="Linux and macOS", machine=None))
        def rows(machine, sort="Recent"):
            return [c for _, commands in l.groups(machine, sort) for c in commands]
        self.assertTrue(all(c["shell"] != "PowerShell" for c in rows(linux)))
        self.assertIn(shared, [c["id"] for c in rows(mac)])
        self.assertNotIn(owned, [c["id"] for c in rows(mac)])
        self.assertNotIn(shared, [c["id"] for c in rows(windows)])
        l.used(linux["id"], owned)
        l.used(linux["id"], shared)
        l.used(linux["id"], owned)
        for sort in ("Recent", "Most used"):
            self.assertEqual([c["id"] for c in rows(linux, sort) if c["category"] == category], [owned, shared])
        self.assertIsNone(next(c for c in rows(mac) if c["id"] == shared)["last_used"])
        other = Library(self.directory / "library")
        self.assertEqual(len(other.machines()), 4)
        other.db.close()
        l.remove("machines", linux["id"])
        self.assertIn(shared, [c["id"] for c in rows(mac)])
        self.assertFalse(l.all("SELECT id FROM commands WHERE id=?", (owned,)))

    def test_local_output_exit_and_cwd(self):
        win = os.name == "nt"
        task = Task(self.local, dict(machine=LOCAL, system=self.local["os"], shell="PowerShell" if win else "sh",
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
        task = Task(self.local, dict(machine=LOCAL, system=self.local["os"], shell="PowerShell" if win else "sh",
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
        task = Task(self.local, dict(machine=LOCAL, system="Windows", shell="cmd", cwd="",
                                     script="echo first\necho second\nexit /b 4"))
        task.start()
        self.assertTrue(task.done.wait(15))
        self.assertEqual(task.code, 4, str(task.error) + task.output())
        self.assertIn("first", task.output())
        self.assertIn("second", task.output())
