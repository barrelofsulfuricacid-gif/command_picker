"""Build an OS-native desktop bundle and a release archive."""
import platform
import os
import shutil
import subprocess
import sys
from pathlib import Path


root = Path(__file__).resolve().parents[1]
dist = root / "dist"
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

build = root / "build"
build.mkdir(exist_ok=True)
image = QImage(1024, 1024, QImage.Format.Format_ARGB32)
image.fill(Qt.GlobalColor.transparent)
painter = QPainter(image)
QSvgRenderer(str(root / "resources" / "command-picker.svg")).render(painter)
painter.end()
icon_path = build / "command-picker.png"
if not image.save(str(icon_path)):
    raise RuntimeError("Could not render the application icon.")
subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--windowed",
                "--onedir", "--icon", str(icon_path), "--recursive-copy-metadata", "PySide6-Essentials",
                "--recursive-copy-metadata", "paramiko", "--name", "Command Picker", "launcher.pyw"], cwd=root, check=True)
system = platform.system()
machine = platform.machine().lower()
arch = {"amd64": "x86_64", "aarch64": "arm64"}.get(machine, machine)
name = "Command Picker.app" if system == "Darwin" else "Command Picker"
os_name = "macOS" if system == "Darwin" else system
archive = dist / f"Command-Picker-{os_name}-{arch}"
if system == "Darwin":
    # ditto preserves the Qt framework symlinks, permissions and .app layout.
    subprocess.run(["ditto", "-c", "-k", "--sequesterRsrc", "--keepParent", str(dist / name),
                    str(archive) + ".zip"], check=True)
else:
    shutil.make_archive(str(archive), "zip" if system == "Windows" else "gztar", dist, name)
