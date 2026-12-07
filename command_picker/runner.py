"""Noninteractive local and SSH execution, with a bounded output buffer."""
import base64
import codecs
import os
import shlex
import signal
import subprocess
import threading
import time
from collections import deque
from pathlib import Path

import paramiko

from .library import AUTOMATIC, LOCAL, SHELLS, compatible


def powershell(script):
    preamble = ("$ErrorActionPreference='Stop'\n$ProgressPreference='SilentlyContinue'\n"
                "[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)\n")
    payload = (preamble + script + '\nif (!$?) { exit 1 }; exit $LASTEXITCODE').encode("utf-16le")
    return ["powershell.exe", "-NoLogo", "-NoProfile", "-NonInteractive", "-OutputFormat", "Text", "-EncodedCommand",
            base64.b64encode(payload).decode("ascii")]


def argv(command, remote=False):
    script, cwd, shell = command["script"], command["cwd"], command["shell"]
    if shell == "PowerShell":
        if remote and cwd:
            script = "Set-Location -LiteralPath '" + cwd.replace("'", "''") + "'\n" + script
        args = powershell(script)
        return " ".join(args) if remote else args
    if shell == "cmd":
        # A temporary batch file preserves cmd quoting and multiline scripts over SSH.
        script = "@echo off\n@chcp 65001 >nul\n" + script
        content = base64.b64encode(script.replace("\r\n", "\n").replace("\n", "\r\n").encode("utf-8")).decode()
        batch = ("$p=Join-Path ([IO.Path]::GetTempPath()) (([guid]::NewGuid()).ToString()+'.cmd')\n"
                 f"try {{ [IO.File]::WriteAllBytes($p,[Convert]::FromBase64String('{content}'))\n"
                 "& $p\n$code=$LASTEXITCODE } finally { Remove-Item -LiteralPath $p -ErrorAction SilentlyContinue }\nexit $code")
        return argv({**command, "script": batch, "shell": "PowerShell"}, remote)
    if remote and cwd:
        script = "cd " + shlex.quote(cwd) + " || exit $?\n" + script
    args = [shell, "-c", script]
    return shlex.join(args) if remote else args


class NewHost(Exception):
    def __init__(self, key):
        self.key = (key.get_name(), key.get_base64())
        self.fingerprint = key.fingerprint
        super().__init__("Verify the SSH host key.")


class VerifyHost(paramiko.MissingHostKeyPolicy):
    def missing_host_key(self, client, hostname, key):
        raise NewHost(key)


class Task:
    limit = 192_000

    def __init__(self, machine, command=None):
        self.machine, self.command = machine.copy(), command.copy() if command else None
        self.shell = self.command["shell"] if self.command else None
        if self.shell == AUTOMATIC:
            self.shell = SHELLS[machine["os"]][0]
        self.stop = threading.Event()
        self.done = threading.Event()
        self.started = False
        self.counted = False
        self.status = "Connecting…" if machine["id"] != LOCAL else "Starting…"
        self.code = None
        self.error = None
        self.lock = threading.Lock()
        self.chunks = deque()
        self.length = self.revision = 0
        self.trimmed = False

    def start(self, known=None, password=None, passphrase=None):
        self.done.clear()
        self.error = None
        threading.Thread(target=self._work, args=(known, password, passphrase), daemon=True).start()

    def write(self, text):
        if not text:
            return
        with self.lock:
            self.chunks.append(text)
            self.length += len(text)
            while self.length > self.limit:
                overflow = self.length - self.limit
                head = self.chunks.popleft()
                if len(head) > overflow:
                    self.chunks.appendleft(head[overflow:])
                self.length -= min(overflow, len(head))
                self.trimmed = True
            self.revision += 1

    def output(self):
        with self.lock:
            return ("[Earlier output omitted]\n" if self.trimmed else "") + "".join(self.chunks)

    def _work(self, known, password, passphrase):
        try:
            if self.command and not compatible(self.command, self.machine):
                raise ValueError("This command is incompatible with the selected machine.")
            if self.machine["id"] == LOCAL:
                self.code = self._local()
            else:
                self.code = self._ssh(known, password, passphrase)
            self.status = f"Exit {self.code}" if self.command else "Connected"
        except Exception as error:
            self.error = error
            self.status = "Failed"
        finally:
            if self.stop.is_set():
                self.status = "Stopped" if self.machine["id"] == LOCAL else "Disconnected"
            self.done.set()

    def _local(self):
        win = os.name == "nt"
        with subprocess.Popen(argv(dict(self.command, shell=self.shell)), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, cwd=self.command["cwd"] or Path.home(),
                              start_new_session=not win, creationflags=subprocess.CREATE_NO_WINDOW if win else 0) as proc:
            self.started, self.status = True, "Running…"

            def read():
                decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
                while data := proc.stdout.read1(8192):
                    self.write(decoder.decode(data))
                self.write(decoder.decode(b"", final=True))

            reader = threading.Thread(target=read, daemon=True)
            reader.start()
            while proc.poll() is None or reader.is_alive():
                if self.stop.wait(0.05):
                    if win:
                        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                                       capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
                    else:
                        try:
                            os.killpg(proc.pid, signal.SIGKILL)
                        except ProcessLookupError:
                            pass
                    break
            reader.join(timeout=2)
            return proc.wait()

    def _ssh(self, known, password, passphrase):
        m = self.machine
        host, port = m["host"], m["port"]
        with paramiko.SSHClient() as client:
            if known:
                key = paramiko.PKey.from_type_string(known[0], base64.b64decode(known[1]))
                client.get_host_keys().add(host if port == 22 else f"[{host}]:{port}", known[0], key)
            else:
                client.load_system_host_keys()
            client.set_missing_host_key_policy(VerifyHost())
            automatic = m["auth"] == "Automatic"
            client.connect(host, port=port, username=m["username"], timeout=8, banner_timeout=8,
                           auth_timeout=15, channel_timeout=10, password=password, passphrase=passphrase,
                           allow_agent=automatic, look_for_keys=automatic,
                           key_filename=str(Path(m["keyfile"]).expanduser()) if m["auth"] == "Key file" else None)
            if self.command is None or self.stop.is_set():
                return 0
            with client.get_transport().open_session(timeout=10) as channel:
                channel.settimeout(10)
                channel.set_combine_stderr(True)
                channel.exec_command(argv(dict(self.command, shell=self.shell), remote=True))
                channel.shutdown_write()
                self.started, self.status = True, "Running…"
                decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
                while not self.stop.is_set():
                    if channel.recv_ready():
                        self.write(decoder.decode(channel.recv(32768)))
                    elif channel.closed or (channel.eof_received and channel.exit_status_ready()):
                        break
                    else:
                        time.sleep(.035)
                self.write(decoder.decode(b"", final=True))
                return -1 if self.stop.is_set() else channel.recv_exit_status()
