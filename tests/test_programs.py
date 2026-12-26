"""Which program uses what, who made it, and closing one."""
import json
import os
import unittest
import winreg
from types import SimpleNamespace
from unittest import mock

from helpers import APP, BAD, GONE, IDLE, MB, Base, entry, proc, sample

from thisiswarm import closing, files, findings, processes, startup, system
from thisiswarm.collector import Collector
from thisiswarm.history import History
from thisiswarm.programs import HOUR, hour_start, place, stable
from thisiswarm.service import RequestError, Service
from thisiswarm.software import Software, hint, label
from thisiswarm.startup import Startup
from thisiswarm.store import now_ms

#: two graphics cards, as the counters of Windows name their engines
FIRST, SECOND = "luid_0x00000000_0x0000D3B4_phys_0", "luid_0x00000000_0x0001A2C1_phys_0"
DRAWS, DECODES = f"{FIRST}_eng_0_engtype_3D", f"{FIRST}_eng_5_engtype_VideoDecode"
ALSO_DRAWS = f"{SECOND}_eng_0_engtype_3D"


class SoftwareTest(Base):
    """Programs, and what starts with Windows, from made-up readings."""

    def setUp(self):
        super().setUp()
        self.findings = findings.Findings(self.cfg, self.store)
        self.s = Software(self.cfg, self.store, self.findings)
        self.s.programs._cpus = 10
        self.paths = {1: APP, 2: APP, 3: r"C:\Windows\System32\svchost.exe", 4: None}
        self.ends = {}
        self.used = 15  # seconds of a core that each process of the app used, for next_look()
        for patch in (
            mock.patch("thisiswarm.programs.process_path", lambda pid: self.paths.get(pid)),
            mock.patch("thisiswarm.programs.hold", lambda pid: pid),
            mock.patch("thisiswarm.programs.last_use", self.ends.get),
            mock.patch("thisiswarm.files.describe", self.describe),
            mock.patch.object(findings, "toast"),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        self.signed = {
            APP: ("valid", "Maker Ltd"),
            self.paths[3]: ("valid", "Microsoft Windows Publisher"),
        }

    def describe(self, path):
        signature, signer = self.signed.get(path, ("none", None))
        return {
            "exists": True,
            "size": 1,
            "mtime": 1,
            "signature": signature,
            "signer": signer,
            "title": "The App" if path == APP else None,
            "company": None,
            "product": None,
        }

    def look(self, *seconds, gpu=None):
        """One look at the table for each value: how much the two processes of the app used by then."""
        for i, used in enumerate(seconds):
            self.s.programs.sample(
                [
                    proc(1, "app.exe", used, 300),
                    proc(2, "app.exe", used, 200),
                    proc(3, "svchost.exe", 1, 50),
                    proc(4, "System", 2, 1),
                ],
                gpu or {},
                1000.0 + 5 * i,
            )
        while self.s.files.check_next():
            pass

    def test_names_of_programs_are_forgotten(self):
        """docs/privacy.md promises it."""
        day, now = 86_400_000, 1_800_000_000_000
        for i, (name, days) in enumerate((("old", 40), ("recent", 3), ("used", 40)), 101):
            self.store.execute(
                "INSERT INTO programs(id,key,name,path,first,last) VALUES (?,?,?,?,?,?)",
                (i, name, name, name, 0, now - days * day),
            )
            self.store.execute("INSERT INTO files VALUES (?,?,?)", (name, now - days * day, "{}"))
        self.store.execute(
            "INSERT INTO program_use(hour,program,seconds) VALUES (?,103,1)", (now - 2 * day,)
        )
        self.store.forget_programs({"keep_program_days": 30}, now)
        keys = {r[0] for r in self.store.con.execute("SELECT key FROM programs")} & {
            "old",
            "recent",
            "used",
        }
        self.assertEqual(
            (keys, {r[0] for r in self.store.con.execute("SELECT path FROM files")}),
            ({"recent", "used"}, {"recent"}),
        )

    def test_one_name_across_updates(self):
        self.assertEqual(
            stable(r"C:\Program Files\Maker\1.2.3\app.exe"),
            stable(r"c:\program files\maker\1.2.4\APP.exe"),
        )
        self.assertNotEqual(stable(r"C:\A\app.exe"), stable(r"C:\B\app.exe"))
        self.assertEqual((place(BAD), place(APP), place(None)), ("temp", None, None))
        self.assertEqual(
            hint(r"c:\programdata\microsoft\windows defender\platform\*-0\msmpeng.exe"), "platform"
        )
        self.assertEqual(
            hint(r"e:\work\shop\web\node_modules\@esbuild\win32-x64\esbuild.exe"), "shop/web"
        )
        # the plain name is only for the real one
        self.assertEqual(label("c:\\x\\svchost.exe", "svchost.exe", {}), "svchost.exe")

    def test_who_uses_the_most(self):
        self.assertFalse(self.s.leaders()["available"])
        self.look(10, 15, gpu={2: {"memory": 64 * MB, "engines": {DRAWS: 30.0, DECODES: 12.0}}})
        d = self.s.leaders()
        # Both processes used 5 seconds of a core within 5 seconds, out of 10 threads: 20% of the
        # processor.
        self.assertEqual(
            [(x["name"], x["value"], x["processes"]) for x in d["cpu"]], [("The App", 20.0, 2)]
        )
        self.assertEqual((d["gpu"][0]["value"], d["gpu_memory"][0]["value"]), (30.0, 64))
        self.assertEqual([x["value"] for x in d["ram"]], [500, 50, 1])
        self.assertEqual(
            (d["total"]["cpu"], d["total"]["ram"], d["total"]["gpu_busiest_part"]),
            (20.0, 551, "3D"),
        )

    def test_the_load_of_the_graphics_cards_never_passes_100(self):
        """The cards and their engines work side by side, and Task Manager shows the busiest one."""
        gpu = {
            1: {"memory": 0, "engines": {DRAWS: 40.0, ALSO_DRAWS: 70.0}},
            2: {"memory": 0, "engines": {DRAWS: 20.0, DECODES: 50.0}},
            3: {"memory": 0, "engines": {DRAWS: 25.0, ALSO_DRAWS: 5.0}},
        }
        self.look(10, 15, gpu=gpu)
        d = self.s.leaders()
        self.assertEqual([x["value"] for x in d["gpu"]], [70.0, 25.0])
        self.assertEqual((d["total"]["gpu"], d["total"]["gpu_busiest_part"]), (85.0, "3D"))
        gpu[3]["engines"][ALSO_DRAWS] = 60.0
        for _ in range(self.s.programs.AVERAGE_OF):
            self.next_look(gpu)
        self.assertEqual(self.s.leaders()["total"]["gpu"], 100.0)

    def next_look(self, gpu=None, after=2):
        """One more look, in which the app used one more second in each of its two processes."""
        self.used += 1
        rows = [proc(pid, "app.exe", self.used) for pid in (1, 2)]
        rows.append(proc(3, "svchost.exe", 1))
        self.s.programs.sample(rows, gpu or {}, self.s.programs._at + after)

    def test_the_counters_of_the_graphics_cards(self):
        gpu = processes.GpuUse.__new__(processes.GpuUse)
        gpu.reason, gpu._query, gpu._pdh = None, None, mock.Mock()
        gpu._counters = {"load": "load", "memory": "memory"}
        rows = {
            "load": [(f"pid_1_{DRAWS}", 30.0), (f"pid_1_{ALSO_DRAWS}", 0.0), ("strange", 5.0)],
            "memory": [(f"pid_1_{FIRST}", 5.0 * MB), (f"pid_2_{SECOND}", 7.0 * MB)],
        }
        gpu._rows = rows.get
        self.assertEqual(
            gpu.read(),
            {
                1: {"engines": {DRAWS: 30.0}, "memory": 5 * MB},
                2: {"engines": {}, "memory": 7 * MB},
            },
        )

    def test_after_a_sleep_a_new_minute_begins(self):
        self.look(10, 15)
        self.next_look()
        self.assertTrue(self.s.leaders()["available"])
        self.next_look(after=8 * 3600)
        self.assertFalse(self.s.leaders()["available"])
        self.assertEqual({x["cpu_now"] for x in self.s.rows()}, {None})
        self.next_look()
        self.assertEqual(self.s.leaders()["cpu"][0]["value"], 10.0)  # 2 of 10 threads, half of 2 s

    def test_what_was_used_around_a_sleep_is_still_added_up(self):
        self.look(10, 10)
        self.s.programs.save()
        self.s.programs.sample([proc(1, "app.exe", 13)], {}, 1005.0 + 8 * 3600)
        use = self.s.programs._use[hour_start(now_ms()), stable(APP)]
        self.assertEqual((use.cpu, use.seconds), (3 * 10**7, self.s.programs.MOST_COUNTED_S))

    def test_a_table_that_windows_did_not_give_ends_no_program(self):
        self.look(10, 15)
        live = self.s.programs.live
        with self.assertRaises(OSError):
            self.s.programs.sample([], {}, 1010.0)
        self.assertIs(self.s.programs.live, live)
        self.s.programs.sample([proc(1, "app.exe", 16)], {}, 1010.0)
        self.assertEqual(self.s.programs.live["programs"][stable(APP)]["cpu_now"], 2.0)

    def test_hours_and_days_begin_together_in_every_time_zone(self):
        noon = 1_800_000_000_000 - 1_800_000_000_000 % HOUR
        for minutes, start in ((0, 0), (60, 0), (-300, 0), (330, 30), (345, 15), (-210, 30)):
            zone = SimpleNamespace(tm_gmtoff=minutes * 60)
            with (
                self.subTest(minutes=minutes),
                mock.patch("thisiswarm.programs.time.localtime", lambda seconds: zone),
            ):
                first = hour_start(noon + 59 * 60_000)
                self.assertEqual(first, noon + start * 60_000)
                self.assertEqual((first + minutes * 60_000) % HOUR, 0)
                self.assertEqual(hour_start(first), first)
                self.assertEqual(hour_start(first - 1), first - HOUR)

    def test_the_use_of_a_day_leaves_out_the_day_before(self):
        """India is 5:30 ahead of UTC, so its midnight is in the middle of an hour of UTC."""
        zone = SimpleNamespace(tm_gmtoff=19_800)
        midnight = 1_800_037_800_000
        self.assertEqual((midnight + 19_800_000) % (24 * HOUR), 0)
        self.s.programs.since = 0
        with mock.patch("thisiswarm.programs.time.localtime", lambda seconds: zone):
            for used, now in ((10, -20), (15, -15), (16, 5)):  # minutes from midnight
                with mock.patch("thisiswarm.programs.now_ms", lambda: midnight + now * 60_000):
                    self.s.programs.sample([proc(1, "app.exe", used)], {}, 1000.0 + used)
            self.s.programs.save()
            with History(self.db) as r:
                d = self.s.used(r, midnight, midnight + HOUR)
                later = self.s.used(r, midnight + 45 * 60_000, midnight + HOUR)
        self.assertEqual((d["cpu_seconds"], d["from"]), (1, midnight))
        self.assertEqual(later["cpu_seconds"], 1)  # the hour that this period begins in

    def test_first_look_counts_nothing(self):
        self.look(5000)
        self.assertIsNone(self.s.programs.live["programs"][stable(APP)]["cpu_now"])
        self.assertEqual(self.s.programs._use, {})

    def test_use_is_added_up(self):
        self.look(10, 15)
        self.s.programs.save()
        self.s.programs.save()  # nothing is added twice
        with History(self.db) as r:
            d = self.s.used(r, now_ms() - HOUR, now_ms() + 1)
            self.assertFalse(self.s.used(r, 0, HOUR)["available"])
        self.assertEqual(
            (d["cpu"][0]["name"], d["cpu"][0]["cpu_seconds"], d["cpu"][0]["share"]),
            ("The App", 10, 100.0),
        )
        self.assertEqual((d["ram"][0]["average"], d["ram"][0]["max"], d["gpu"]), (500, 500, []))

    def test_what_ended_between_two_looks_is_counted(self):
        s, second = self.s.programs, 10**7
        s.sample([proc(1, "app.exe", 10), proc(3, "svchost.exe", 1)], {}, 1000.0, busy=100 * second)
        self.ends[1] = (14 * second, 0, 0)  # it used 4 more seconds, and ended
        s.sample([proc(3, "svchost.exe", 2)], {}, 1005.0, busy=110 * second)
        self.assertEqual(
            (
                s.live["busy"],
                self.s.leaders()["total"]["cpu"],
                self.s.leaders()["total"]["cpu_rest"],
            ),
            (20.0, 20.0, 10.0),
        )
        self.assertEqual(
            [(x["exe"], x["value"], x.get("closed", False)) for x in self.s.leaders()["cpu"]],
            [("app.exe", 8.0, True), ("svchost.exe", 2.0, False)],
        )
        s.save()
        with History(self.db) as r:
            d = self.s.used(r, now_ms() - HOUR, now_ms() + 1)
        self.assertEqual(
            [(x["exe"], x["cpu_seconds"], x["share"]) for x in d["cpu"]],
            [("app.exe", 4, 40.0), ("svchost.exe", 1, 10.0)],
        )
        self.assertEqual((d["cpu_seconds"], d["cpu_rest_share"]), (10, 50.0))

    def test_the_average_is_of_the_whole_minute(self):
        s, base = self.s.programs, [proc(3, "svchost.exe", 1)]
        for i in range(4):
            s.sample(base, {}, 1000.0 + 5 * i)
        # 10 seconds of a core, in the last 5 of 20 seconds
        s.sample([*base, proc(1, "app.exe", 10)], {}, 1020.0)
        self.assertEqual(
            (
                s.live["programs"][stable(APP)]["cpu_now"],
                s.live["programs"][stable(APP)]["cpu_avg"],
            ),
            (20.0, 5.0),
        )

    def test_new_means_something_after_a_day(self):
        self.look(1, 2)
        self.assertFalse(self.s.programs.is_new(stable(APP)))
        self.s.programs.since -= 2 * 24 * HOUR
        self.assertTrue(self.s.programs.is_new(stable(APP)))

    def test_rows_say_who_made_it(self):
        self.look(1, 2)
        self.s.startup.items = [entry()]
        rows = {x["name"]: x for x in self.s.rows()}
        self.assertEqual(
            (rows["The App"]["signer"], rows["The App"]["microsoft"], rows["The App"]["startup"]),
            ("Maker Ltd", False, ["Run entry"]),
        )
        self.assertTrue(rows["Windows services"]["microsoft"])
        self.assertEqual(rows["The Windows kernel"]["signature"], "windows")

    def test_a_windows_name_in_another_folder(self):
        self.look(1)
        self.s._impostors()
        self.assertEqual(self.kinds(), [])
        self.paths[5] = BAD
        self.s.programs.sample([proc(5, "svchost.exe")], {}, 1010.0)
        self.s._impostors()
        self.s._impostors()
        self.assertEqual(self.kinds(), [("impostor", "critical")])

    def kinds(self):
        with self.store.lock:
            return [
                (x["kind"], x["severity"])
                for x in self.store.con.execute("SELECT kind, severity FROM findings ORDER BY id")
            ]

    def starts(self, *items, tasks=()):
        parts = {
            "registry": lambda: [dict(x) for x in items],
            "folders": lambda x: [],
            "tasks": lambda x: [dict(task) for task in tasks],
            "apps": lambda: [],
            "system_services": lambda: [],
            "special": lambda: [],
        }
        with mock.patch.multiple("thisiswarm.startup", **parts):
            self.s.startup.check({"tasks": [], "links": []})

    def test_startup_tells_only_what_is_new(self):
        self.starts(entry("Old"), entry("Off", on=False))
        self.assertEqual(self.kinds(), [])  # the first list is what was there before
        self.starts(entry("Old"), entry("Off", on=False))
        self.assertEqual(self.kinds(), [])
        self.starts(entry("Old"), entry("Off"), entry("New"), entry("Quiet", on=False))
        self.assertEqual(self.kinds(), [("startup", "warning")] * 2)
        rows = {x["name"]: x for x in self.s.startup_rows()}
        self.assertEqual([rows[n]["new"] for n in ("Old", "Off", "New")], [False, False, True])
        self.starts(entry("Old"))
        with self.store.lock:
            self.assertEqual(
                self.store.con.execute(
                    "SELECT COUNT(*) FROM startup WHERE gone IS NOT NULL"
                ).fetchone()[0],
                3,
            )

    def test_a_part_that_was_not_read_says_nothing_about_what_is_gone(self):
        self.starts(entry("Old"))
        with mock.patch.multiple(
            startup,
            registry=mock.Mock(side_effect=OSError("closed")),
            **dict.fromkeys(("apps", "system_services", "special"), list),
        ):
            self.s.startup.check({"tasks": {"error": "no answer"}, "links": []})
        self.assertEqual(self.s.startup.problems, {"registry": "closed", "tasks": "no answer"})
        self.starts(entry("Old"))
        self.assertEqual(self.kinds(), [])

    def test_a_part_that_is_read_late_is_not_new(self):
        """Without the tasks at the first check, all of them would seem new at the second."""
        task = {"path": "\\Maker\\Update", "boot": False, "enabled": True, "file": APP}
        parts = dict.fromkeys(("registry", "apps", "system_services", "special"), list)
        parts["registry"] = lambda: [entry("Old")]
        no_answer = {"error": "no answer"}
        with mock.patch.multiple(startup, **parts):
            self.s.startup.check({"tasks": no_answer, "links": []})
            self.s.startup.check({"tasks": no_answer, "links": []})
            self.s.startup.check({"tasks": [task], "links": []})
            self.assertEqual(self.kinds(), [])
            new = {**task, "path": "\\Maker\\Another"}
            self.s.startup.check({"tasks": [task, new], "links": []})
        self.assertEqual(self.kinds(), [("startup", "warning")])

    def test_the_library_of_a_service_in_any_capitals(self):
        library = r"C:\Windows\System32\one.dll"
        about = {"imagepath": self.paths[3]}
        with mock.patch.object(startup, "_values", lambda root, path: {"serviceDll": library}):
            self.assertEqual(startup._service_file("One", about), library)

    def test_one_strange_entry_loses_no_other(self):
        task = {"path": "\\Maker\\Update", "boot": False, "enabled": True, "file": APP}
        with self.assertLogs("thisiswarm.startup", "WARNING"):
            found = startup.tasks([{"file": 5}, {}, task])
        self.assertEqual([x["name"] for x in found], ["Update"])
        with self.assertLogs("thisiswarm.startup", "WARNING"):
            found = startup.folders([{"all": True}, {"all": True, "file": "Tool.lnk"}])
        self.assertEqual([x["name"] for x in found], ["Tool"])

    def test_a_registry_entry_that_fails_loses_no_other(self):
        def value(key, i):
            if i == 1:
                raise OSError("it was deleted a moment ago")
            return f"name {i}", "app.exe", winreg.REG_SZ

        with (
            mock.patch.object(winreg, "OpenKey", mock.MagicMock()),
            mock.patch.object(winreg, "QueryInfoKey", lambda key: (0, 3, 0)),
            mock.patch.object(winreg, "EnumValue", value),
        ):
            self.assertEqual(list(startup._values(startup.LM, "x")), ["name 0", "name 2"])

    def test_the_rights_of_a_task_in_every_language(self):
        names = {
            "S-1-5-18": ("s-1-5-18", "système"),
            "S-1-5-19": ("s-1-5-19", "service local"),
            "S-1-5-20": ("s-1-5-20", "service réseau"),
        }
        with mock.patch.object(startup, "_names_of", names.get):
            for user, rights in (
                ("AUTORITE NT\\Système", "system"),
                ("SYSTEM", "system"),
                ("S-1-5-18", "system"),
                ("SERVICE LOCAL", "limited"),
                ("NT AUTHORITY\\NETWORK SERVICE", "limited"),
                ("PC\\someone", "user"),
                ("", "user"),
            ):
                self.assertEqual(startup._task_rights(user, False), rights, user)
            self.assertEqual(startup._task_rights("PC\\someone", True), "admin")
        self.assertIn("s-1-5-18", startup._names_of("S-1-5-18"))

    def test_windows_on_another_drive(self):
        with (
            mock.patch.object(system, "WINDOWS", r"D:\WINNT"),
            mock.patch.object(startup, "WINDOWS", r"D:\WINNT"),
        ):
            own = r"d:\winnt\explorer.exe"
            self.assertEqual(label(own, "explorer.exe", {}), "File Explorer and the desktop")
            self.assertIn("Windows", closing.why_not(own, {}))
            self.assertEqual(startup._full(r"\SystemRoot\x.sys"), r"D:\WINNT\x.sys")
            winlogon = {"Userinit": r"D:\WINNT\system32\userinit.exe,", "Shell": "explorer.exe"}
            with mock.patch.object(
                startup, "_values", lambda root, path: winlogon if root == startup.LM else {}
            ):
                self.assertEqual(startup.special(), [])
                winlogon["Shell"] = f"explorer.exe,{BAD}"
                self.assertEqual([x["path"] for x in startup.special()], [BAD])

    def test_half_a_character_in_a_name(self):
        """Windows allows it in the name of a file, and SQLite and JSON do not."""
        self.assertEqual(
            system.clean("C:\\a\ud83d\\b\U0001f600.exe"), "C:\\a\ufffd\\b\U0001f600.exe"
        )
        self.s.programs.sample([proc(6, "x\ud83d.exe"), proc(1, "app.exe")], {}, 1000.0)
        self.assertEqual(list(self.s.programs.live["programs"]), ["x\ufffd.exe", stable(APP)])
        item = startup._item("run", "all:x\ud83d", "x\ud83d", "signin", "user", None)
        self.starts(item)
        self.assertEqual(self.s.startup.items[0]["name"], "x\ufffd")

    def test_startup_not_checked_is_not_blamed(self):
        self.assertIsNone(Startup.microsoft(entry(), {}))
        self.assertFalse(Startup.microsoft(entry(), {"signature": "none"}))
        self.assertTrue(
            Startup.microsoft(entry(), {"signature": "valid", "signer": "Microsoft Windows"})
        )
        self.starts(entry())
        service = Service(self.cfg, self.db, None)
        self.assertEqual(service._startup_counts(self.s.startup_rows())["not_checked_yet"], 1)

    def test_microsoft_only_by_its_own_signature(self):
        self.assertTrue(files.is_microsoft("Microsoft Corporation"))
        # checked by Microsoft, made by others
        self.assertFalse(files.is_microsoft("Microsoft Windows Hardware Compatibility Publisher"))
        self.assertFalse(files.is_microsoft(None))

    def closing(self, answer, windows, name="app.exe", post="sent"):
        """One request to close the app.

        answer: what the person says. open: which of its windows are there at each look.
        """
        c, looks, sent = self.s.closer, iter(windows), []
        c.WATCH_S, c.REST_S, last = 0.3, 0.05, [windows[-1]]

        def look(key):
            last[0] = next(looks, last[0])
            return last[0]

        with (
            mock.patch.object(closing, "windows_of", look),
            mock.patch.object(closing, "ask_to_close", lambda h: sent.append(h) or post),
            mock.patch.object(c, "ask", lambda about: answer),
            mock.patch.object(closing.time, "sleep", lambda s: None),
            mock.patch.object(closing.threading, "Thread") as thread,
        ):
            c.request(stable(APP), "The App")
            waiting = c.view()["state"]
            thread.call_args.kwargs["target"](*thread.call_args.kwargs["args"])
        return waiting, c.view()["state"], sent

    def shown(self, *pids):
        self.s.programs.sample(
            [proc(1, "app.exe", 10, 300), proc(3, "svchost.exe", 1, 50), proc(4, "System", 2, 1)],
            {},
            2000.0,
            set(pids),
        )

    def test_nothing_closes_without_a_yes_on_the_screen(self):
        self.shown(1, 3)
        for answer in ("refused", "late", "failed"):
            self.assertEqual(self.closing(answer, [[7]]), ("waiting", answer, []))
        self.assertEqual(self.store.con.execute("SELECT COUNT(*) FROM findings").fetchone()[0], 0)

    def test_a_yes_closes_the_windows_that_are_open_then(self):
        self.shown(1)
        # the process is still in the table
        self.assertEqual(self.closing("yes", [[7], [7, 8], []]), ("waiting", "background", [7, 8]))
        self.assertEqual(self.closing("yes", [[7], [7]]), ("waiting", "open", [7]))
        self.assertEqual(self.closing("yes", [[7], [7]], post="blocked")[1], "blocked")
        self.assertEqual(self.closing("yes", [[7], [7]], post="busy")[1], "open")
        rows = self.store.con.execute("SELECT kind, severity, state FROM findings").fetchall()
        self.assertEqual({tuple(r) for r in rows}, {("action", "info", "handled")})

    def test_closed_is_said_only_when_the_program_is_gone(self):
        self.shown(1)
        c = self.s.closer
        with (
            mock.patch.object(closing, "windows_of", lambda key: []),
            mock.patch.object(closing, "ask_to_close", lambda h: "sent"),
            mock.patch.object(
                closing.time,
                "sleep",
                lambda s: setattr(
                    self.s.programs,
                    "live",
                    {**self.s.programs.live, "ts": now_ms() + 1000, "programs": {}},
                ),
            ),
        ):
            self.assertEqual(c._close(stable(APP)), "closed")

    def test_what_is_never_closed_from_here(self):
        self.shown(1, 3)
        live = self.s.programs.live["programs"]
        self.assertIsNone(closing.why_not(stable(APP), live[stable(APP)]))
        self.assertIn(
            "Windows", closing.why_not(stable(self.paths[3]), live[stable(self.paths[3])])
        )
        self.assertIn("Windows", closing.why_not("system", live["system"]))
        one = live[stable(APP)]
        self.assertIn(
            "the monitor",
            closing.why_not(stable(APP), {**one, "processes": [{"pid": os.getpid()}]}),
        )
        self.assertIn(
            "AI agent", closing.why_not("c:\\x\\claude.exe", {**one, "name": "Claude.exe"})
        )
        self.assertIn("background", closing.why_not(stable(APP), {**one, "window": False}))
        service = Service(self.cfg, self.db)
        service.store, service.software = self.store, self.s
        for bad in (
            {},
            {"program": ""},
            {"program": 5},
            {"program": "svchost.exe"},
            {"program": "nothing.exe"},
            {"program": "app"},
        ):
            with self.assertRaises(RequestError):
                service.close_program(bad)
        self.assertIsNone(self.s.closer.view())

    def test_questions_do_not_pile_up(self):
        self.shown(1)
        for _ in range(closing.Closer.MOST):
            self.closing("refused", [[7]])
        with self.assertRaisesRegex(closing.CannotClose, "There were already"):
            self.closing("refused", [[7]])
        self.s.closer._asked.clear()
        self.s.closer.last = {**self.s.closer.last, "state": "waiting"}
        with self.assertRaisesRegex(closing.CannotClose, "still open"):
            self.closing("refused", [[7]])

    def test_a_packaged_app_is_signed_as_a_package(self):
        self.assertIsNone(files.package_signer(APP))
        manifest = (
            '<Package><Identity Name="Shop" Publisher="O=Shops, CN=Shop Ltd, C=US"'
            ' Version="1.0.0.0"/></Package>'
        )
        with (
            mock.patch("os.path.isfile", return_value=True),
            mock.patch("builtins.open", mock.mock_open(read_data=manifest)),
        ):
            self.assertEqual(
                files.package_signer(
                    r"C:\Program Files\WindowsApps\Shop_1.0.0.0_x64__abc\shop.exe"
                ),
                "Shop Ltd",
            )
            # a folder anyone can write to
            self.assertIsNone(
                files.package_signer(r"C:\Users\me\WindowsApps\Shop_1.0.0.0_x64__abc\shop.exe")
            )

    def test_the_tools_answer(self):
        service = Service(self.cfg, self.db, None)
        with self.assertRaises(RequestError):
            service.programs({})
        service.software = self.s
        self.look(10, 15)
        self.starts(entry())
        self.assertEqual(service.programs({"program": "the app"})["rows"][0]["name"], "The App")
        self.assertEqual(service.programs({"unsigned_only": True})["rows"], [])
        with self.assertRaises(RequestError):
            service.programs({"sort": "luck"})
        self.assertEqual([x["name"] for x in service.startup({})["rows"]], ["Thing"])
        self.store.add(sample(now_ms()))
        service.collector = c = Collector(self.cfg, self.store, mock.Mock(active={}))
        c._sample(GONE, IDLE, GONE, [], [], lambda: GONE)
        self.assertIn("The App", json.dumps(service.dashboard({"full": False}), ensure_ascii=False))
        view = service._software_view()
        self.assertEqual(len(view["programs"]["rows"][0]), len(view["programs"]["columns"]))
        self.assertEqual(len(view["startup"]["rows"]), 1)


if __name__ == "__main__":
    unittest.main()
