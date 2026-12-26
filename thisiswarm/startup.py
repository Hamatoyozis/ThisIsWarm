"""What may start together with Windows: who made it, with which rights, and if it is on.

It only reads. Turning something on or off stays with the person, in Windows' own settings. What is
started is reduced to the program's file: the rest of the command line is dropped, because it can
hold secrets.
"""
from __future__ import annotations

import ctypes
import functools
import json
import logging
import os
import re
import winreg
from collections.abc import Callable, Iterable
from ctypes import wintypes as w

from .files import is_microsoft
from .lang import N, pack, t
from .processes import DRIVERS, SERVICES, filetime_ms, services
from .programs import Files, stable
from .store import Store, now_ms
from .system import WINDOWS, clean, is_of_windows

log = logging.getLogger("thisiswarm.startup")

LM, CU = winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER
CV = r"SOFTWARE\Microsoft\Windows\CurrentVersion"
APP_MODEL = r"SOFTWARE\Classes\Local Settings\Software\Microsoft\Windows\CurrentVersion\AppModel"
NT = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion"
SERVICES_KEY = r"SYSTEM\CurrentControlSet\Services"
_START_AUTO = 2  # 0 and 1 start with the kernel, 3 and 4 do not start by themselves
_OF_ONE_PERSON = 0x80  # a copy, for one person, of a service that is in the list already
_64, _32 = winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY

KINDS = {
    "run": N("Run entry"),
    "folder": N("Startup folder"),
    "task": N("Scheduled task"),
    "app": N("Windows app"),
    "service": N("Service"),
    "driver": N("Driver"),
    "special": N("A place that is kept for Windows"),
}
#: when each stage happens, in order
STAGES = {
    "kernel": N("With the kernel"),
    "system": N("Before signing in"),
    "signin": N("At sign-in"),
}
#: which part of the list finds each kind
PART_OF = {
    "run": "registry",
    "folder": "folders",
    "task": "tasks",
    "app": "apps",
    "service": "services",
    "driver": "services",
    "special": "special",
}
#: programs that only run something else: what they run matters more
HOSTS = set(
    "rundll32.exe cmd.exe powershell.exe pwsh.exe wscript.exe cscript.exe mshta.exe regsvr32.exe"
    " conhost.exe node.exe python.exe pythonw.exe py.exe pyw.exe msiexec.exe explorer.exe"
    " svchost.exe".split()
)
#: the keys that most programs use: for whom, the key, which view of it, and its switches
RUN_KEYS = [
    (LM, "Run", _64, "Run"),
    (LM, "Run", _32, "Run32"),
    (CU, "Run", _64, "Run"),
    (LM, "RunOnce", _64, None),
    (LM, "RunOnce", _32, None),
    (CU, "RunOnce", _64, None),
    (LM, r"Policies\Explorer\Run", _64, None),
    (CU, r"Policies\Explorer\Run", _64, None),
]


# -- reading the registry ------------------------------------------------------


def _values(root: int, path: str, view: int = _64) -> dict[str, object]:
    return dict(_read(root, path, view, lambda key, i: winreg.EnumValue(key, i)[:2], 1))


def _subkeys(root: int, path: str) -> list[str]:
    return _read(root, path, _64, winreg.EnumKey, 0)


def _read(root: int, path: str, view: int, read_one: Callable, count: int) -> list:
    """Everything in a key that read_one gives. What cannot be read is left out, not the rest.

    count: where winreg.QueryInfoKey says how many there are.
    """
    found = []
    try:
        with winreg.OpenKey(root, path, 0, winreg.KEY_READ | view) as key:
            for i in range(winreg.QueryInfoKey(key)[count]):
                try:
                    found.append(read_one(key, i))
                except (OSError, ValueError):
                    continue  # it was deleted a moment ago, or is not what its type says
    except (OSError, ValueError):
        pass  # there is no such key, or it is closed to this account
    return found


def _lower(values: dict[str, object]) -> dict[str, object]:
    """Windows does not care about capital letters in names."""
    return {name.lower(): value for name, value in values.items()}


def approved(switch: object) -> tuple[bool, int | None]:
    """Windows' own switch: the lowest bit means off, and then comes the time it was turned off."""
    if not isinstance(switch, bytes) or not switch or not switch[0] & 1:
        return True, None
    return False, filetime_ms(int.from_bytes(switch[4:12], "little") if len(switch) >= 12 else 0)


def _switches(root: int, name: str) -> dict[str, tuple[bool, int | None]]:
    values = _values(root, rf"{CV}\Explorer\StartupApproved\{name}")
    return {name: approved(switch) for name, switch in _lower(values).items()}


# -- which program a command starts --------------------------------------------


def _full(path: str) -> str:
    """The forms that Windows accepts for a program file, as one plain path."""
    path = os.path.expandvars(path.strip().strip('"')).replace("/", "\\")
    start = path.lower()
    if start.startswith(("\\??\\", "\\\\?\\")):
        return path[4:]
    if start.startswith("\\systemroot\\"):
        return WINDOWS + path[len("\\systemroot") :]
    if start.startswith(("system32\\", "syswow64\\")):
        return os.path.join(WINDOWS, path)
    if start.startswith("drivers\\"):
        return os.path.join(WINDOWS, "System32", path)
    if path and "\\" not in path:
        name = path if "." in path else path + ".exe"
        for folder in (os.path.join(WINDOWS, "System32"), WINDOWS):
            if os.path.isfile(os.path.join(folder, name)):
                return os.path.join(folder, name)
    return path


def _split(command: str) -> tuple[str, str]:
    """(the program, the rest) of a command."""
    if command.startswith('"'):
        path, _, rest = command[1:].partition('"')
        return path, rest
    # Without quotation marks Windows tries every space in turn, and so does this.
    words = command.split(" ")
    for i in range(1, len(words) + 1):
        path = _full(" ".join(words[:i]))
        for file in (path, path + ".exe"):
            if os.path.isfile(file):
                return file, " ".join(words[i:])
    known = re.match(r"(.+?\.(?:exe|com|bat|cmd|scr|sys|dll))(?:[\s,]|$)(.*)", command, re.I)
    if known:
        return known[1], known[2]
    return words[0], " ".join(words[1:])


def program_of(command: str) -> tuple[str | None, str | None]:
    """(the program file, what it is told to run when it only runs other things)."""
    command = os.path.expandvars((command or "").strip())
    if not command:
        return None, None
    path, rest = _split(command)
    path = _full(path)
    if os.path.basename(path).lower() not in HOSTS:
        return path, None
    file = re.search(r'"([A-Za-z]:\\[^"]+?\.\w{2,4})"|([A-Za-z]:\\[^\s",]+\.\w{2,4})', rest)
    return path, _full(file[1] or file[2]) if file else None


# -- the parts of the list -----------------------------------------------------


def _item(
    kind: str,
    key: str,
    name: str,
    stage: str,
    rights: str,
    path: str | None,
    on: bool = True,
    **more: object,
) -> dict:
    """One row of the list. stage: from STAGES. rights: user, admin, limited, system or kernel."""
    item = {
        "key": f"{kind}:{key}".lower(),
        "kind": kind,
        "name": name,
        "stage": stage,
        "rights": rights,
        "path": path,
        "on": on,
        **more,
    }
    return {
        field: clean(value) if isinstance(value, str) else value for field, value in item.items()
    }


def _each(rows: Iterable[tuple], make: Callable[..., dict | None]) -> list[dict]:
    """The items of all the rows. A row that Windows describes in a strange way is left out."""
    items = []
    for row in rows:
        try:
            item = make(*row)
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
            log.warning("an entry of the startup list could not be read: %r", e)
            continue
        if item:
            items.append(item)
    return items


def registry() -> list[dict]:
    """The Run keys: what most programs use."""
    items = []
    for root, place, view, switch in RUN_KEYS:
        switches = _switches(root, switch) if switch else {}
        entries = _values(root, rf"{CV}\{place}", view).items()
        shown = f"{place} (32)" if view == _32 else place
        items += _each(
            ((root, shown, name, command, switches) for name, command in entries), _run_entry
        )
    return items


def _run_entry(root: int, place: str, name: str, command: object, switches: dict) -> dict | None:
    program, runs = program_of(str(command))
    if not program and not name:
        return None
    is_on, off_since = switches.get(name.lower(), (True, None))
    scope, hive = ("all", "HKLM") if root == LM else ("user", "HKCU")
    return _item(
        "run",
        f"{scope}:{place}:{name}",
        name or t("(default)"),
        "signin",
        "user",
        program,
        is_on and bool(program),
        off_since=off_since,
        scope=scope,
        runs=runs,
        once="RunOnce" in place,
        place=f"{hive}\\…\\{place}",
    )


def folders(links: list[dict]) -> list[dict]:
    """The two Startup folders."""
    switches = {"all": _switches(LM, "StartupFolder"), "user": _switches(CU, "StartupFolder")}
    return _each(((link, switches) for link in links), _link)


def _link(link: dict, switches: dict[str, dict]) -> dict:
    scope, file = "all" if link["all"] else "user", link["file"]
    is_on, off_since = switches[scope].get(file.lower(), (True, None))
    return _item(
        "folder",
        f"{scope}:{file}",
        os.path.splitext(file)[0],
        "signin",
        "user",
        _full(link["target"]) if link.get("target") else None,
        is_on,
        off_since=off_since,
        scope=scope,
        place=N("Startup folder"),
    )


def tasks(rows: list[dict]) -> list[dict]:
    """Scheduled tasks that run at start or at sign-in."""
    return _each(((row,) for row in rows), _task)


def _task(task: dict) -> dict:
    program = runs = None
    if task.get("file"):
        file = task["file"].strip('"')
        program, runs = program_of(f'"{file}" {task.get("arguments") or ""}')
    rights = _task_rights(task.get("user") or "", bool(task.get("highest")))
    folder, _, name = task["path"].rpartition("\\")
    return _item(
        "task",
        task["path"],
        name,
        "system" if task["boot"] else "signin",
        rights,
        program,
        bool(task["enabled"]),
        runs=runs,
        scope="all" if rights == "system" else "user",
        place=folder or "\\",
        running=task.get("running"),
    )


def _task_rights(user: str, has_highest: bool) -> str:
    account = user.lower().rpartition("\\")[2]
    if account in ("system", "localsystem", *_names_of("S-1-5-18")):
        return "system"
    limited = _names_of("S-1-5-19") + _names_of("S-1-5-20")
    if account in ("local service", "network service", *limited):
        return "limited"
    return "admin" if has_highest else "user"


@functools.cache
def _names_of(sid: str) -> tuple[str, ...]:
    """What Windows calls an account of its own: its number, and a name in the language of Windows."""
    advapi, kernel = ctypes.WinDLL("advapi32"), ctypes.WinDLL("kernel32")
    account = ctypes.c_void_p()
    if not advapi.ConvertStringSidToSidW(w.LPCWSTR(sid), ctypes.byref(account)):
        return (sid.lower(),)
    name, domain = ctypes.create_unicode_buffer(256), ctypes.create_unicode_buffer(256)
    name_size, domain_size, kind = w.DWORD(len(name)), w.DWORD(len(domain)), w.DWORD()
    is_found = advapi.LookupAccountSidW(
        *(None, account, name, ctypes.byref(name_size)),
        *(domain, ctypes.byref(domain_size), ctypes.byref(kind)),
    )
    kernel.LocalFree(account)
    return (sid.lower(), name.value.lower()) if is_found else (sid.lower(),)


def _text(value: str) -> str:
    """The words behind a name such as @{package?ms-resource://…}."""
    if not value.startswith("@"):
        return value
    text = ctypes.create_unicode_buffer(512)
    failed = ctypes.windll.shlwapi.SHLoadIndirectString(value, text, len(text), None)
    return "" if failed else text.value


def _maker(package_folder: str) -> str | None:
    """Who made a packaged app, from the file that describes it."""
    try:
        manifest = os.path.join(package_folder, "AppxManifest.xml")
        with open(manifest, encoding="utf-8-sig") as file:
            name = re.search(r"<PublisherDisplayName>([^<]+)</", file.read())
    except (OSError, ValueError):
        return None
    return name[1] if name and not name[1].startswith("ms-resource") else None


def apps() -> list[dict]:
    """Apps from the Microsoft Store and other packages.

    Each declares its own startup task, and Windows keeps the choice.
    """
    installed = {}  # the family of a package -> its full name
    for package in _subkeys(CU, rf"{APP_MODEL}\Repository\Packages"):
        parts = package.split("_")  # name, version, architecture, resource, publisher
        if len(parts) == 5 and not parts[3]:
            installed[f"{parts[0]}_{parts[4]}".lower()] = package
    items = []
    for family in _subkeys(CU, rf"{APP_MODEL}\SystemAppData"):
        package = installed.get(family.lower())
        if package:
            entries = _subkeys(CU, rf"{APP_MODEL}\SystemAppData\{family}")
            items += _each(((family, task, package) for task in entries), _app)
    return items


def _app(family: str, task: str, package: str) -> dict | None:
    state = _values(CU, rf"{APP_MODEL}\SystemAppData\{family}\{task}").get("State")
    if state is None:
        return None  # not a startup task
    turned_off, on, on_by_policy = 1, 2, 4  # 0: off from the start, 3: off by policy
    about = _values(CU, rf"{APP_MODEL}\Repository\Packages\{package}")
    folder = about.get("PackageRootFolder")
    return _item(
        "app",
        f"{family}:{task}",
        _text(str(about.get("DisplayName") or "")) or family.split("_")[0],
        "signin",
        "user",
        None,
        state in (on, on_by_policy),
        scope="user",
        company=_maker(folder) if folder else None,
        folder=folder,
        place=N("Windows app"),
        by_person=state == turned_off,
    )


def system_services() -> list[dict]:
    """Services and drivers that start by themselves."""
    live = {**services(SERVICES), **services(DRIVERS)}
    return _each(
        ((name, live.get(name.lower()) or {}) for name in _subkeys(LM, SERVICES_KEY)), _service
    )


def _service(name: str, live: dict) -> dict | None:
    """live: what the manager of the services says about it now."""
    about = _lower(_values(LM, rf"{SERVICES_KEY}\{name}"))
    start, kind = about.get("start"), about.get("type")
    if not isinstance(start, int) or not isinstance(kind, int):
        return None
    if start > _START_AUTO or kind & _OF_ONE_PERSON:
        return None
    is_driver = bool(kind & DRIVERS)
    return _item(
        "driver" if is_driver else "service",
        name,
        name,
        "kernel" if is_driver and start < _START_AUTO else "system",
        "kernel" if is_driver else _service_rights(str(about.get("objectname") or "")),
        _driver_file(name, about) if is_driver else _service_file(name, about),
        title=live.get("title") or _text(str(about.get("displayname") or "")) or name,
        scope="all",
        running=bool(live.get("running")),
        delayed=bool(about.get("delayedautostart")),
        place=N("Drivers") if is_driver else N("Windows services"),
    )


def _service_rights(account: str) -> str:
    account = account.lower()
    if account in ("", "localsystem"):
        return "system"
    return "limited" if "service" in account else "user"


def _driver_file(name: str, about: dict) -> str:
    command = str(about.get("imagepath") or "")
    if not command:
        return os.path.join(WINDOWS, "System32", "drivers", name + ".sys")
    return _full(re.split(r"(?<=\.sys)\s", command, flags=re.I)[0])


def _service_file(name: str, about: dict) -> str | None:
    """The program of a service, or its library when it runs inside the one of Windows."""
    path = program_of(str(about.get("imagepath") or ""))[0]
    if path and path.lower().endswith("\\svchost.exe"):
        parameters = _lower(_values(LM, rf"{SERVICES_KEY}\{name}\Parameters"))
        library = parameters.get("servicedll") or about.get("servicedll")
        if library:
            return _full(str(library))
    return path


def special() -> list[dict]:
    """Places where only Windows itself should be.

    An item appears only when something else is there.
    """
    items = []
    usual = {
        "shell": {"explorer.exe"},
        "userinit": {"userinit.exe", rf"{WINDOWS}\system32\userinit.exe".lower()},
    }
    winlogon = _lower(_values(LM, rf"{NT}\Winlogon"))
    for name, expected in usual.items():
        for part in str(winlogon.get(name) or "").split(","):
            part = part.strip()
            if part and part.lower() not in expected:
                items.append(_special(f"winlogon:{name}:{part}", part, f"Winlogon {name}", "all"))
    own_shell = _lower(_values(CU, rf"{NT}\Winlogon")).get("shell")
    if own_shell:
        items.append(_special("winlogon:user-shell", str(own_shell), "Winlogon shell", "user"))
    # libraries that Windows puts into every program with a window
    windows = _lower(_values(LM, rf"{NT}\Windows"))
    libraries = str(windows.get("appinit_dlls") or "").strip()
    if windows.get("loadappinit_dlls") and libraries:
        first = _full(libraries.split(",")[0])
        items.append(_special("appinit", libraries, "AppInit_DLLs", "all", first))
    return items


def _special(key: str, command: str, place: str, scope: str, path: str | None = None) -> dict:
    path = path or program_of(command)[0]
    return _item("special", key, command, "signin", "user", path, place=place, scope=scope)


# -- the list ------------------------------------------------------------------


class Startup:
    """The list as it was at the last check, and since when each item is known."""

    EVERY = 1800

    def __init__(self, store: Store, files: Files, findings=None) -> None:
        self.store = store
        self.files = files
        self.findings = findings
        self.items: list[dict] = []
        self.ts: int | None = None
        self.problems: dict[str, str] = {}  # the parts that could not be read at the last check

    def check(self, helper: dict) -> None:
        """helper: what only PowerShell can read (the tasks and the shortcuts)."""
        items = self._read(helper)
        now = now_ms()
        with self.store.lock:
            rows = self.store.con.execute("SELECT * FROM startup").fetchall()
        old = {row["key"]: dict(row) for row in rows}
        # What was there before the first look at a part of the list is not new.
        never_read = set(PART_OF.values())
        if old:
            never_read = set((self.store.meta("startup_never_read") or "").split())
        for key, item in items.items():
            is_first_look = PART_OF[item["kind"]] in never_read
            was = old.get(key)
            if was and was["gone"]:
                was = None  # it is back, which is as good as new
            has_turned = bool(was) and bool(was["enabled"]) != item["on"]
            item["first"] = was["first"] if was else now
            item["known_from_start"] = is_first_look or (
                bool(was) and bool(json.loads(was["data"]).get("known_from_start"))
            )
            item["changed"] = now if has_turned else (old.get(key) or {}).get("changed")
            if item["on"] and not is_first_look and (not was or has_turned):
                self._tell(item, has_turned, now)
        self._save(items, old, now)
        self.store.set_meta("startup_never_read", " ".join(never_read & self.problems.keys()))
        for item in items.values():
            self.files.want(item["path"])
            self.files.want(item.get("runs"))
        self.items = list(items.values())
        self.ts = now

    def _read(self, helper: dict) -> dict[str, dict]:
        """Every part of the list that can be read now, by key."""
        parts = {  # name -> what reads it, and the part of the helper's answer that it needs
            "registry": (registry, None),
            "folders": (folders, "links"),
            "tasks": (tasks, "tasks"),
            "apps": (apps, None),
            "services": (system_services, None),
            "special": (special, None),
        }
        self.problems = {}
        items: dict[str, dict] = {}
        for name, (read, needs) in parts.items():
            try:
                found = read(_rows(helper, needs)) if needs else read()
            except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
                self.problems[name] = str(e)
                continue
            for item in found:
                items.setdefault(item["key"], item)
        return items

    def _save(self, items: dict[str, dict], old: dict[str, dict], now: int) -> None:
        rows = [
            (
                *(key, item["first"], now, int(item["on"]), item["changed"]),
                json.dumps(item, ensure_ascii=False),
            )
            for key, item in items.items()
        ]
        # A part that could not be read this time says nothing about what is gone.
        gone = [
            key
            for key in old
            if key not in items and PART_OF[key.split(":")[0]] not in self.problems
        ]
        with self.store.lock:
            self.store.con.executemany(
                "INSERT OR REPLACE INTO startup VALUES (?,?,?,?,NULL,?,?)", rows
            )
            self.store.con.executemany(
                "UPDATE startup SET gone=? WHERE key=? AND gone IS NULL",
                [(now, key) for key in gone],
            )
            self.store.con.commit()

    def _tell(self, item: dict, has_turned: bool, now: int) -> None:
        if not self.findings:
            return
        file = self.files.check(item["path"]) if item["path"] else {}
        name = item.get("title") or file.get("title") or item["name"]
        if has_turned:
            title = pack("It starts with Windows again: {0}", name)
        else:
            title = pack("Something new starts with Windows: {0}", name)
        self.findings.add(
            f"startup:{item['key']}",
            "startup",
            "info" if self.microsoft(item, file) else "warning",
            title,
            pack(
                "{0}, by {1}. The file: {2}. This happens when a program is installed or"
                " updated; if nothing was installed, it is worth checking what this is.",
                STAGES[item["stage"]],
                KINDS[item["kind"]],
                _signed(item["path"], file),
            ),
            "windows",
            now,
            evidence={
                "place": item["place"],
                "file": item["path"],
                "signature": file.get("signature"),
                "signer": file.get("signer"),
            },
            notify=False,
        )

    @staticmethod
    def microsoft(item: dict, file: dict) -> bool | None:
        """None: the file was not checked yet."""
        if item["path"] and not file:
            return None
        if file.get("signature") == "valid":
            return is_microsoft(file.get("signer"))
        # A task of Windows that calls a component has no file of its own. Only an administrator can
        # add one in that folder.
        is_task_of_windows = item["key"].startswith("task:\\microsoft\\windows\\")
        return not item["path"] and is_task_of_windows

    def view(self, running: dict[str, dict]) -> list[dict]:
        """One row per item, with who made it and whether it runs now.

        running: the programs that run, by their stable name.
        """
        folders_in_use: set[str] = set()
        for program in running:
            parts = program.split("\\")
            # not the folders right under the drive, such as Program Files
            folders_in_use.update("\\".join(parts[:i]) for i in range(3, len(parts)))
        rows = []
        for item in self.items:
            path = item.get("runs") or item["path"]
            file = self.files.get(path)
            program = stable(path) if path else None
            row = {
                **item,
                "title": item.get("title") or _title(item["name"], path, file),
                "company": item.get("company") or file.get("company"),
                "signer": file.get("signer"),
                "signature": file.get("signature"),
                "file_exists": file.get("exists"),
                "microsoft": self.microsoft(item, file),
                "running": _is_running(item, program, running, folders_in_use),
                "program": program,
            }
            rows.append(row)
        return rows


def _rows(helper: dict, part: str) -> list[dict]:
    rows = helper[part]
    if isinstance(rows, dict):
        raise OSError(rows.get("error"))
    return rows


def _signed(path: str | None, file: dict) -> str:
    """Who signed a file, in words."""
    if file.get("signature") == "valid":
        return pack("signed by {0}", file["signer"])
    if file.get("exists"):
        return pack("without a valid signature, so nobody can tell who made it")
    return pack("not found") if path else pack("of an unknown maker")


def _title(name: str, path: str | None, file: dict) -> str:
    """The name for people: the title in the file, or the name of the entry.

    A file that is only titled with its own file name says less than the name of the entry.
    """
    title = file.get("title")
    stem = os.path.splitext(os.path.basename(path or ""))[0].lower()
    if title and title.lower() not in (stem, stem + ".exe"):
        return title
    return re.sub(r"^electron\.app\.|[-_ ]*S-1-5-21[-\d]+", "", name)


def _is_running(item: dict, program: str | None, running: dict, folders_in_use: set[str]) -> bool:
    if item.get("running") is not None:
        return item["running"]  # Windows says so itself
    if item.get("folder"):
        return stable(item["folder"] + "\\x").rpartition("\\")[0] in folders_in_use
    if not program:
        return False
    # What starts is often a small program that starts the real one beside it. In the folder of
    # Windows, neighbours have nothing to do with each other.
    has_neighbour = program.rpartition("\\")[0] in folders_in_use and not is_of_windows(program)
    return program in running or has_neighbour
