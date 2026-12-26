"""The languages, the colour themes, the 3D models and the guides."""
import ast
import json
import re
import struct
import tempfile
import unittest
from collections.abc import Iterator
from pathlib import Path
from unittest import mock

from helpers import OTHER, ROOT, two_languages

from thisiswarm import config, hardware, lang
from thisiswarm.look import COLORS, FIRST, MODELS, THEMES, Look, LookError, check
from tools import language

SCRIPTS = sorted((ROOT / "web" / "js").glob("*.js"))
GUIDES = ("use", "faq", "mcp", "privacy", "hack", "improve", "models", "colours")
AUTO = {"language": "en", "theme": FIRST, "model": "auto"}
#: what a person, or a full disk, may leave in a file: its content, and what is said about it
DAMAGED = {
    "cut": (b'{"language": "Test", ', "is not valid JSON"),
    "empty": (b"", "is not valid JSON"),
    "deep": (b"[" * 100_000, "is not valid JSON"),
    "ansi": ('{"language": "Español"}'.encode("cp1252"), "must be saved as UTF-8"),
    "list": (b"[]", "needs"),
    "number": (b"5", "needs"),
}


def read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def guide(name: str) -> Path:
    return ROOT / "docs" / f"{name}.md"


def called(call: ast.Call) -> str:
    """The name of the function, without what is before the dot."""
    return ast.unparse(call.func).rpartition(".")[2]


def texts_in(value: ast.expr) -> Iterator[ast.Constant]:
    """Every text that an expression may give: "a" if x else "b" gives two."""
    if isinstance(value, ast.Constant) and isinstance(value.value, str):
        yield value
    elif isinstance(value, ast.IfExp):
        yield from texts_in(value.body)
        yield from texts_in(value.orelse)
    elif isinstance(value, ast.BoolOp):
        for part in value.values:
            yield from texts_in(part)


class TwoLanguages(unittest.TestCase):
    """The program comes in English. Here somebody added a language."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = two_languages(Path(folder.name))
        patch = mock.patch.multiple(lang, LANG_DIR=self.dir, _files={}, now="en")
        patch.start()
        self.addCleanup(patch.stop)


class AnotherLanguageTest(TwoLanguages):
    def test_what_is_missing_and_what_is_not_used(self):
        self.assertEqual([row["code"] for row in lang.languages()], ["en", OTHER])
        self.assertEqual(language.compare(OTHER), ([], []))
        path = self.dir / f"{OTHER}.json"
        other = read(path)
        del other["texts"]["CPU"]
        other["texts"]["There is no such text"] = "x"
        path.write_text(json.dumps(other), encoding="utf-8")
        lang._files.clear()
        self.assertEqual(language.compare(OTHER), (["CPU"], ["There is no such text"]))

    def test_a_missing_text_is_in_english(self):
        lang.now = OTHER
        self.assertEqual(lang.t("There is no such text: {0}", 5), "There is no such text: 5")
        self.assertEqual(lang.t("CPU"), "«CPU»")
        kept = lang.pack("Drive {0}", "D:")
        self.assertEqual(lang.unpack(kept, "en"), "Drive D:")
        self.assertEqual(lang.unpack("a name that a person gave"), "a name that a person gave")

    def test_the_choice_is_kept(self):
        with tempfile.TemporaryDirectory() as data:
            look = Look(AUTO, Path(data))
            self.assertEqual(look.change(language=OTHER)["texts"]["CPU"], "«CPU»")
            self.assertEqual(set(look.full()["color_names"]), set(COLORS))
            Look(AUTO, Path(data))
            self.assertEqual(lang.now, OTHER)


class LanguageTest(unittest.TestCase):
    def test_every_language_file_can_be_used(self):
        for path in lang.LANG_DIR.glob("*.json"):
            for english, translation in lang.load(path.stem)["texts"].items():
                if translation:
                    slots = set(lang.SLOT.findall(translation))
                    self.assertEqual(slots, set(lang.SLOT.findall(english)), path.name)

    def test_a_text_with_a_place_for_a_value_gets_one(self):
        """tr('{0} sensors got warmer') without a value shows ' sensors got warmer'."""
        for path in (*SCRIPTS, *(ROOT / "app").glob("*.cs")):
            call = r"L\.T" if path.suffix == ".cs" else "tr"
            code = path.read_text(encoding="utf-8-sig")
            for match in re.finditer(rf"\b{call}\(\s*({language.TEXT}),?\s*\)", code):
                self.assertNotIn("{0}", match[1], path.name)

    def test_every_finding_is_marked_for_translation(self):
        """A title that is written with no N() or pack() would stay in English in every language."""
        keys = language.keys()
        for path in sorted((ROOT / "thisiswarm").rglob("*.py")):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if not isinstance(node, ast.Call):
                    continue
                adds = ast.unparse(node.func).endswith("findings.add")
                if not adds and called(node) not in ("out", "check", "_state", "pack"):
                    continue
                for text in (text for argument in node.args for text in texts_in(argument)):
                    if re.match(r"[A-Z].* \w", text.value):  # a sentence, and not a name
                        where = f"{path.name}:{text.lineno}: {text.value[:80]}"
                        self.assertTrue(text.value in keys, where)

    def test_the_example_of_the_settings_is_the_settings(self):
        example = read(ROOT / "config.example.json")
        self.assertEqual(example, config.DEFAULTS)
        self.assertLessEqual({rule["title"] for rule in example["alerts"]}, set(language.keys()))

    def test_mistakes_are_explained(self):
        good = {"language": "Test", "locale": "es-ES"}
        good["texts"] = {"CPU {0}": "{0}"}
        lang.check(good)
        for change in (
            {"texts": []},
            {"locale": "??"},
            {"locale": 5},
            {"texts": {"CPU": "{0}"}},
            {"texts": {"CPU": 5}},
            {"language": ""},
            {"language": 5},
        ):
            with self.subTest(change), self.assertRaises(lang.LanguageError):
                lang.check(good | change)


class DamagedLanguageTest(TwoLanguages):
    """A folder of languages where one file is not right."""

    def test_it_is_left_out_and_the_others_stay(self):
        for name, (raw, problem) in DAMAGED.items():
            (self.dir / "es.json").write_bytes(raw)
            lang._files.clear()
            with self.subTest(name), self.assertLogs("thisiswarm.lang", "WARNING") as log:
                for _ in range(3):  # said once, and not at every look
                    self.assertEqual([row["code"] for row in lang.languages()], ["en", OTHER])
                self.assertEqual(len(log.output), 1)
                self.assertIn("es.json", log.output[0])
                self.assertIn(problem, log.output[0])
                with self.assertRaises(lang.LanguageError):
                    lang.load("es")

    def test_a_file_that_is_right_again_comes_back(self):
        path = self.dir / "es.json"
        path.write_bytes(b"{")
        with self.assertLogs("thisiswarm.lang", "WARNING"):
            self.assertEqual(len(lang.languages()), 2)
        path.write_text(json.dumps(read(self.dir / f"{OTHER}.json")), encoding="utf-8-sig")
        self.assertEqual(len(lang.languages()), 3)

    def test_the_program_starts_when_the_chosen_language_is_damaged(self):
        for name in (OTHER, "en"):
            (self.dir / f"{name}.json").write_bytes(b"\xff\xfe\x00")
            with (
                self.subTest(name),
                tempfile.TemporaryDirectory() as data,
                self.assertLogs("thisiswarm.lang", "WARNING"),
            ):
                look = Look(AUTO | {"language": name}, Path(data))
                self.assertEqual((lang.now, look.full()["locale"]), ("en", "en-GB"))
                self.assertEqual(lang.t("Core {0}", 4), "Core 4")


class ThemeTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.data = Path(self.dir.name)
        self.look = Look(AUTO, self.data)

    def tearDown(self):
        self.dir.cleanup()
        lang.now = "en"

    def test_every_theme_is_right(self):
        for path in THEMES.glob("*.json"):
            with self.subTest(path.name):
                self.assertIn("en", check(read(path))["name"])

    def test_the_page_starts_with_the_first_theme(self):
        """The page draws with this one until the look has arrived, or when it does not."""
        code = (ROOT / "web/js/colors.js").read_text(encoding="utf-8")
        text = re.search(r"const FIRST = (\{.*?\n\});\n", code, re.S)[1].replace("'", '"')
        text = re.sub(r",(\s*[}\]])", r"\1", re.sub(r"(\w+):", r'"\1":', text))
        first = json.loads(text)
        theme = read(THEMES / f"{FIRST}.json")
        for part in ("heat", "change", "lines"):
            self.assertEqual(first[part], theme[part], part)
        self.assertLessEqual(first["colors"].items(), theme["colors"].items())

    def test_mistakes_are_explained(self):
        good = read(THEMES / f"{FIRST}.json")
        colors = good["colors"]
        without_one = {name: color for name, color in colors.items() if name != "warn"}
        for change in (
            {"colors": colors | {"ink": colors["bg"]}},
            {"colors": colors | {"ink": "white"}},
            {"colors": colors | {"ink": 5}},
            {"colors": without_one},
            {"colors": []},
            {"heat": good["heat"][::-1]},
            {"heat": [[25, "#000000"]]},
            {"heat": 5},
            {"heat": [["warm", "#000000"]] * 3},
            {"lines": good["lines"][:5]},
            {"name": {"es": "x"}},
            {"name": "x"},
            {"script": "x"},
        ):
            with self.subTest(str(change)[:40]), self.assertRaises(LookError):
                check(good | change)

    def test_a_theme_of_your_own(self):
        mine = read(THEMES / "forge.json") | {"name": {"en": "My night"}}
        name = self.look.save(mine)["theme"]
        self.assertEqual(name, "my-night")
        self.assertTrue((self.data / "themes/my-night.json").is_file())
        self.assertIn((name, True), [(row["id"], row["own"]) for row in self.look.themes()])

    def test_a_damaged_theme_is_left_out_and_the_others_stay(self):
        """The program goes on with the first theme, and the list says what is wrong."""
        mine = read(THEMES / "forge.json") | {"name": {"en": "My night"}}
        name = self.look.save(mine)["theme"]
        count = len(self.look.themes())
        for kind, (raw, problem) in DAMAGED.items():
            (self.data / "themes" / f"{name}.json").write_bytes(raw)
            with self.subTest(kind), self.assertLogs("thisiswarm.look", "WARNING") as log:
                look = Look(AUTO | {"theme": name}, self.data)
                look.refresh()
                self.assertEqual(len(log.output), 1)
                self.assertEqual((look.theme, look.full()["theme"]), (FIRST, FIRST))
                errors = [row["error"] for row in look.themes() if "error" in row]
                self.assertEqual((len(errors), len(look.themes())), (1, count))
                if problem != "needs":  # those are the words of the languages
                    self.assertIn(problem, errors[0])

    def test_a_mistake_in_the_theme_is_seen_at_once(self):
        name = self.look.save(read(THEMES / "forge.json") | {"name": {"en": "My night"}})["theme"]
        before = self.look.stamp
        (self.data / "themes" / f"{name}.json").write_text("{", encoding="utf-8")
        with self.assertLogs("thisiswarm.look", "WARNING"):
            self.assertNotEqual(self.look.refresh(), before)
        self.assertEqual(self.look.theme, FIRST)

    def test_a_damaged_choice_is_no_choice(self):
        for raw, _ in DAMAGED.values():
            (self.data / "look.json").write_bytes(raw)
            self.assertEqual(Look(AUTO, self.data).theme, FIRST)

    def test_the_choice_is_kept_and_checked(self):
        first = self.look.refresh()
        self.assertEqual(self.look.change(theme="daylight")["theme"], "daylight")
        self.assertNotEqual(self.look.stamp, first)
        self.assertEqual(Look(AUTO, self.data).theme, "daylight")
        for bad in ({"theme": "nothing"}, {"theme": "../config"}, {"model": "nothing"}):
            with self.assertRaises(LookError):
                self.look.change(**bad)
        with self.assertRaises(lang.LanguageError):
            self.look.change(language="../config")

    def test_every_colour_that_the_page_asks_for_exists(self):
        """A bar with a colour that nobody defined is there, and nobody sees it."""
        files = [*SCRIPTS, ROOT / "web/style.css", ROOT / "web/index.html"]
        texts = {path.name: path.read_text(encoding="utf-8") for path in files}
        everything = "".join(texts.values())
        known = {
            *COLORS,
            *re.findall(r"--([\w-]+)\s*:", everything),
            *re.findall(r"setProperty\([`']--([\w-]+)", everything),
        }
        for name, text in texts.items():
            asked = set(re.findall(r"var\(\s*--([\w-]+)\s*\)", text))
            self.assertEqual(asked - known, set(), name)

    def test_all_the_colours_are_explained(self):
        self.assertEqual(set(self.look.full()["color_names"]), set(COLORS))


class ModelTest(unittest.TestCase):
    def test_every_model_has_the_page_and_the_widget(self):
        folders = [path.parent for path in MODELS.glob("*/board.bin")]
        self.assertLessEqual({"desktop", "laptop"}, {folder.name for folder in folders})
        for folder in folders:
            with self.subTest(folder.name):
                self.check_model(folder)

    def check_model(self, folder: Path) -> None:
        raw = (folder / "board.bin").read_bytes()
        (size,) = struct.unpack_from("<I", raw)
        head = json.loads(raw[4 : 4 + size])
        self.assertEqual(len(raw), 4 + size + head["vertices"] * 16 + head["indices"] * 4)
        self.assertIn("pkg", head["anchors"])

        widget = read(folder / "widget.json")
        self.assertIn("pkg", widget["at"])
        self.assertEqual(len(widget["board"]), 9)
        # a part that the page can leave out of its picture, the widget can leave out as well
        only_on_the_page = {"gpu2", "satab"}
        self.assertLessEqual(set(head["parts"].values()) - only_on_the_page, set(widget["layers"]))
        layers = [f"widget-{part}.png" for part in widget["layers"]]
        for picture in ("board-pcb.jpg", "board-parts.jpg", *layers):
            self.assertTrue((folder / picture).is_file(), picture)

    def test_a_model_of_your_own_that_is_not_whole(self):
        """Its file is for the page and the widget, which draw. Here it is only found or not."""
        with tempfile.TemporaryDirectory() as data:
            folder = Path(data) / "models" / "mine"
            folder.mkdir(parents=True)
            look = Look(AUTO | {"model": "mine"}, Path(data))
            self.assertEqual((look.model, look.model_folder("mine")), ("auto", None))
            (folder / "board.bin").write_bytes(b"\xff" * 5)
            self.assertEqual(Look(AUTO | {"model": "mine"}, Path(data)).full()["model"], "mine")


class GuideTest(unittest.TestCase):
    PAGES = [ROOT / "README.md", *(guide(name) for name in GUIDES)]

    def test_every_guide_is_in_the_list(self):
        self.assertEqual({path.stem for path in (ROOT / "docs").glob("*.md")}, set(GUIDES))
        for name in GUIDES:
            self.assertIn(f"(docs/{name}.md)", self.PAGES[0].read_text(encoding="utf-8"))

    def test_the_examples_in_the_guides_are_right(self):
        """Whoever copies an example gets a file that the program takes."""

        def example(name: str) -> dict:
            text = guide(name).read_text(encoding="utf-8")
            return json.loads(re.search(r"```json\n(.*?)```", text, re.S)[1])

        check(example("colours"))
        hardware.check_board(example("improve"))

    def test_the_glow_is_the_same_on_the_page_and_in_the_models(self):
        """How far the glow of a place goes is written in two files."""

        def reach(path: str) -> dict[str, str]:
            code = (ROOT / path).read_text(encoding="utf-8")
            table = re.search(r"REACH = \{(.*?)\}", code, re.S)[1]
            return dict(re.findall(r'"?(\w+)"?: ([\d.]+)', table))

        self.assertEqual(reach("model/kit.py"), reach("web/js/model.js"))

    def test_links_lead_somewhere(self):
        for page in self.PAGES:
            links = re.findall(r"\]\((?!https?://|#)([^)#\s]+)", page.read_text(encoding="utf-8"))
            for link in links:
                if not re.fullmatch(r"(\.\./)+(issues|releases)", link):  # these are on GitHub
                    self.assertTrue((page.parent / link).exists(), f"{page.name}: {link}")

    def test_files_and_commands_that_the_guides_name_exist(self):
        folders = "thisiswarm|web|app|model|tools|tests|themes|lang|boards|sensors"
        # what the reader makes, and what the program makes
        not_here = re.compile(r".*my|data/|model/work/")
        for page in self.PAGES:
            text = page.read_text(encoding="utf-8")
            files = re.findall(rf"`((?:{folders})/[\w./-]+\.\w+)`", text)
            commands = re.findall(r"^py ((?:tools|app)/\w+\.py)", text, re.M)
            for name in {*files, *commands}:
                if not not_here.match(name):
                    self.assertTrue((ROOT / name).exists(), f"{page.name}: {name}")


if __name__ == "__main__":
    unittest.main()
