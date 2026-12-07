# Command Picker

Run saved commands on your computer or over SSH. Choose a machine in the sidebar, expand a category, and click a command. The bottom panel shows the command, output, and exit status. Collapse it to keep browsing while a command runs.

![Command Picker with the Explorer library and the output panel expanded](docs/command-picker.png)

## Download

Get the archive for your operating system from [GitHub Releases](https://github.com/barrelofsulfuricacid-gif/command_picker/releases/latest).

| Platform | Launch |
| --- | --- |
| Windows x64 | Extract the entire ZIP, open the **Command Picker** folder, and double-click **Command Picker.exe**. |
| macOS Apple silicon | Extract the ZIP and open **Command Picker.app**. The release is unsigned. |
| Linux x86-64 | Extract the tarball and run the **Command Picker** executable inside its folder. The binary is built on Ubuntu 24.04. |

## Use the library

- **This PC** runs commands locally. Choose **SSH connection** to add a machine. Enter its host, user, operating system and authentication method. **Test connection** checks the settings before saving. Automatic authentication uses your SSH agent or standard key files. You can also choose a private key or enter a password at connection time.
- **New category** adds a group. **New command** lets you choose a category or type a new one, select the shell, and enter a command and optional working directory. Use an absolute path on the target machine for a project directory. A blank directory starts in the account’s home directory.
- **New command** saves to a shared library. Choose the operating systems and shell in the editor. Every compatible local or SSH machine lists the command, including machines added later. For a portable command such as `git --version`, choose **All operating systems**. It runs in PowerShell on Windows and sh on Linux and macOS. Each target needs the programs used by the command.
- When upgrading from 1.0, existing commands become available on all machines matching their saved operating system. Their categories, scripts, working directories and per-machine usage history are preserved.
- Click a command to execute it. Right-click to edit, move, duplicate or delete it. Right-click a category to rename it, or an SSH machine to edit its connection.
- Sort by **Recent**, **Name**, or **Most used** within each category. Usage is tracked separately for each machine.
- Click **Output** to expand or collapse the panel. Drag its top edge to resize it. The run selector appears after a second run. Each run opens at the left edge, and incoming output keeps your horizontal position. Enable **Settings → Wrap long output lines** to fit long lines to the panel. Wrapping is off by default to keep table columns aligned.
- **Stop** terminates a local run. **Disconnect** closes the SSH channel. A remote program may continue after disconnection.

The library, connection settings, host-key decisions, and usage counts are stored in a per-user SQLite database in the operating system’s application-data directory. Passwords and key passphrases are requested when needed and kept in memory for that connection attempt. Commands are noninteractive. The output panel keeps the latest 192,000 characters per run and up to 24 completed runs alongside active runs during the session.

## Run from source

Use Python 3.11 or newer. From the repository folder, create and activate a virtual environment, then run the following commands.

```shell
python -m pip install .
python -m command_picker
```

## Test and package

```shell
python -m unittest discover -s tests -v
python -m pip install pyinstaller pillow
python scripts/package.py
```

On a headless machine set `QT_QPA_PLATFORM=offscreen` for the tests. Packaging produces a native application and an archive in `dist/`. GitHub Actions tests all three operating systems and publishes their archives for version tags.
