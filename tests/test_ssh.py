"""A loopback SSH endpoint with an ephemeral key and exactly one test command."""
import socket
import threading
import unittest

import paramiko

from command_picker.runner import NewHost, Task


class Fixture(paramiko.ServerInterface):
    def __init__(self):
        self.request = threading.Event()

    def check_auth_password(self, username, password):
        return paramiko.AUTH_SUCCESSFUL if (username, password) == ("tester", "fixture") else paramiko.AUTH_FAILED

    def get_allowed_auths(self, username):
        return "password"

    def check_channel_request(self, kind, chanid):
        return paramiko.OPEN_SUCCEEDED if kind == "session" else paramiko.OPEN_FAILED_ADMINISTRATIVELY_PROHIBITED

    def check_channel_exec_request(self, channel, command):
        if command != b"sh -c 'printf sample'":
            return False
        self.request.set()
        return True


class SSHTests(unittest.TestCase):
    def test_trust_execution_and_changed_key(self):
        key = paramiko.RSAKey.generate(2048)
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen(3)
            listener.settimeout(12)
            def serve():
                for attempt in range(3):
                    conn, _ = listener.accept()
                    with paramiko.Transport(conn) as transport:
                        server = Fixture()
                        transport.add_server_key(key)
                        try:
                            transport.start_server(server=server)
                        except (EOFError, OSError, paramiko.SSHException):
                            if attempt == 1:
                                raise
                            continue  # Rejected host keys close the connection during the handshake.
                        channel = transport.accept(6)
                        if channel and server.request.wait(5):
                            channel.sendall(b"sample stdout\n")
                            channel.sendall_stderr(b"sample stderr\n")
                            channel.send_exit_status(7)
                            channel.close()
                            transport.join(2)
            thread = threading.Thread(target=serve, daemon=True)
            thread.start()
            machine = dict(id=2, os="Linux", host="127.0.0.1", port=listener.getsockname()[1],
                           auth="Password", username="tester", keyfile="")
            command = dict(machine=2, system="Linux", shell="sh", script="printf sample", cwd="")
            task = Task(machine, command)
            task.start(password="fixture")
            self.assertTrue(task.done.wait(10))
            self.assertIsInstance(task.error, NewHost)
            task.start(task.error.key, password="fixture")
            self.assertTrue(task.done.wait(10))
            self.assertEqual(task.code, 7, str(task.error))
            self.assertIn("sample stdout", task.output())
            self.assertIn("sample stderr", task.output())
            other = paramiko.RSAKey.generate(2048)
            task = Task(machine, command)
            task.start((other.get_name(), other.get_base64()), password="fixture")
            self.assertTrue(task.done.wait(10))
            self.assertIsInstance(task.error, paramiko.BadHostKeyException)
            thread.join(10)
