"""Persistent command library. All public writes are transactional."""
import platform
import sqlite3
import time
from pathlib import Path


SYSTEMS = ("Windows", "Linux", "macOS")
UNIX = "Linux and macOS"
ALL_SYSTEMS = "All operating systems"
AUTOMATIC = "Automatic"
SHELLS = {"Windows": ("PowerShell", "cmd"), "Linux": ("sh", "bash", "zsh"),
          "macOS": ("sh", "bash", "zsh"), UNIX: ("sh", "bash", "zsh"), ALL_SYSTEMS: (AUTOMATIC,)}
SORTS = ("Recent", "Name", "Most used")
LOCAL = 1


def current_system():
    return {"Darwin": "macOS"}.get(platform.system(), platform.system())


def compatible(command, machine):
    if command["system"] == ALL_SYSTEMS:
        return command["shell"] == AUTOMATIC and machine["os"] in SYSTEMS
    return (command["shell"] in SHELLS[machine["os"]]
            and (command["system"] == machine["os"]
                 or command["system"] == UNIX and machine["os"] in ("Linux", "macOS")))


class Library:
    def __init__(self, path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, timeout=5)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS machines (
                id INTEGER PRIMARY KEY, name TEXT NOT NULL, os TEXT NOT NULL,
                host TEXT NOT NULL DEFAULT '', username TEXT NOT NULL DEFAULT '',
                port INTEGER NOT NULL DEFAULT 22, auth TEXT NOT NULL DEFAULT 'Automatic',
                keyfile TEXT NOT NULL DEFAULT '');
            CREATE TABLE IF NOT EXISTS categories (
                id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE COLLATE NOCASE);
            CREATE TABLE IF NOT EXISTS commands (
                id INTEGER PRIMARY KEY, name TEXT NOT NULL, script TEXT NOT NULL,
                category INTEGER NOT NULL REFERENCES categories, shell TEXT NOT NULL,
                system TEXT NOT NULL, cwd TEXT NOT NULL DEFAULT '');
            CREATE TABLE IF NOT EXISTS usage (
                machine INTEGER REFERENCES machines ON DELETE CASCADE,
                command INTEGER REFERENCES commands ON DELETE CASCADE,
                last_used REAL NOT NULL, times INTEGER NOT NULL,
                PRIMARY KEY(machine, command));
            CREATE TABLE IF NOT EXISTS preferences (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS host_keys (
                host TEXT NOT NULL, port INTEGER NOT NULL, algorithm TEXT NOT NULL, key TEXT NOT NULL,
                PRIMARY KEY(host, port));
        """)
        with self.db:
            inserted = self.db.execute("INSERT OR IGNORE INTO machines(id,name,os) VALUES(1,?,?)",
                                       ("This PC", current_system())).rowcount
            # The 1.0 library owned commands through a cascading machine foreign key.
            # Dropping only that column preserves command IDs and their per-machine usage.
            if any(col["name"] == "machine" for col in self.db.execute("PRAGMA table_info(commands)")):
                self.db.execute("ALTER TABLE commands DROP COLUMN machine")
            if inserted:
                self.seed()
            self.db.execute("UPDATE machines SET os=? WHERE id=1", (current_system(),))

    def seed(self):
        system = self.db.execute("INSERT INTO categories(name) VALUES('System')").lastrowid
        git = self.db.execute("INSERT INTO categories(name) VALUES('Git')").lastrowid
        starters = [
            ("Disk usage", "Get-PSDrive -PSProvider FileSystem", "Windows"),
            ("Uptime", "(Get-Date) - (Get-CimInstance Win32_OperatingSystem).LastBootUpTime", "Windows"),
            ("Running processes", "Get-Process | Sort-Object CPU -Descending | Select-Object -First 10", "Windows"),
            ("Disk usage", "df -h", UNIX), ("Uptime", "uptime", UNIX),
            ("Memory usage", "free -h", "Linux"), ("Memory usage", "vm_stat", "macOS"),
        ]
        for target in ("Windows", UNIX):
            starters.extend([(name, script, target) for name, script in
                             (("Git version", "git --version"), ("Git settings", "git config --global --list"))])
        self.db.executemany("INSERT INTO commands(name,script,system,shell,category) VALUES(?,?,?,?,?)",
                            [(n, s, os, SHELLS[os][0], git if n.startswith("Git ") else system)
                             for n, s, os in starters])

    def all(self, query, args=()):
        return [dict(row) for row in self.db.execute(query, args)]

    def machines(self):
        return self.all("SELECT * FROM machines ORDER BY id")

    def categories(self):
        return self.all("SELECT * FROM categories ORDER BY id")

    def groups(self, machine, sort):
        ordering = {"Name": "c.name COLLATE NOCASE", "Recent": "u.last_used DESC",
                    "Most used": "u.times DESC, u.last_used DESC"}[sort]
        rows = self.all(f"""SELECT c.*, u.last_used, coalesce(u.times,0) AS times FROM commands c
                            LEFT JOIN usage u ON u.command=c.id AND u.machine=?
                            ORDER BY {ordering}, c.name COLLATE NOCASE, c.id""", (machine["id"],))
        groups = {c["id"]: [] for c in self.categories()}
        for cmd in rows:
            if compatible(cmd, machine):
                groups[cmd["category"]].append(cmd)
        # Keep newly created empty categories visible, hide categories whose commands are all incompatible.
        occupied = {cmd["category"] for cmd in rows}
        return [(category, groups[category["id"]]) for category in self.categories()
                if groups[category["id"]] or category["id"] not in occupied]

    def category(self, name, identifier=None):
        name = name.strip()
        if not name:
            raise ValueError("Enter a category name.")
        with self.db:
            if identifier is None:
                return self.db.execute("INSERT INTO categories(name) VALUES(?)", (name,)).lastrowid
            self.db.execute("UPDATE categories SET name=? WHERE id=?", (name, identifier))
            return identifier

    def save_machine(self, values, identifier=None):
        if values["os"] not in SYSTEMS or not all(values[k].strip() for k in ("name", "host", "username")):
            raise ValueError("Enter a name, host, user and operating system.")
        if identifier == LOCAL:
            raise ValueError("This PC represents the local computer.")
        return self._save("machines", ("name", "os", "host", "username", "port", "auth", "keyfile"),
                          values, identifier)

    def save_command(self, values, identifier=None):
        if not values["name"].strip() or not values["script"].strip():
            raise ValueError("Enter a name and a command.")
        if values["shell"] not in SHELLS.get(values["system"], ()):
            raise ValueError("Choose a compatible shell.")
        return self._save("commands", ("name", "script", "category", "shell", "system", "cwd"),
                          values, identifier)

    def _save(self, table, fields, values, identifier):
        args = [values[k] for k in fields]
        with self.db:
            if identifier is None:
                marks = ",".join("?" for _ in args)
                return self.db.execute(f"INSERT INTO {table}({','.join(fields)}) VALUES({marks})", args).lastrowid
            sets = ",".join(k + "=?" for k in fields)
            if not self.db.execute(f"UPDATE {table} SET {sets} WHERE id=?", (*args, identifier)).rowcount:
                raise ValueError("This item was removed. Reopen the library to refresh.")
            return identifier

    def remove(self, table, identifier):
        if table not in ("commands", "categories", "machines") or (table == "machines" and identifier == LOCAL):
            raise ValueError("This item cannot be removed.")
        with self.db:
            self.db.execute(f"DELETE FROM {table} WHERE id=?", (identifier,))

    def used(self, machine, command):
        with self.db:
            self.db.execute("""INSERT INTO usage VALUES(?,?,?,1) ON CONFLICT(machine,command)
                               DO UPDATE SET last_used=excluded.last_used,times=times+1""",
                            (machine, command, time.time()))

    def pref(self, key, default):
        row = self.db.execute("SELECT value FROM preferences WHERE key=?", (key,)).fetchone()
        return row[0] if row else default

    def set_pref(self, key, value):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO preferences VALUES(?,?)", (key, str(value)))

    def host_key(self, host, port):
        row = self.db.execute("SELECT algorithm,key FROM host_keys WHERE host=? AND port=?",
                              (host.lower(), port)).fetchone()
        return tuple(row) if row else None

    def trust(self, host, port, key):
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO host_keys VALUES(?,?,?,?)", (host.lower(), port, *key))
            if self.host_key(host, port) != key:
                raise ValueError("The saved host key differs from the presented key.")
