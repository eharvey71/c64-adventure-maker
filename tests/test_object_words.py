"""What a player can call an object in the graphical build.

The ID always works. So does every word of the name that can only mean
that object: TIN and GREASE for the TIN OF GREASE.
"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "tests"))

import adventure_editor_v7 as ed  # noqa: E402
import test_word_tables as tables  # noqa: E402

COMPILER = REPO / "tools" / "script_compiler"


def game(**objects):
    """A one-room game with the given objects, as ID=name."""
    return {
        "settings": {"title": "T", "author": "A", "start_room": 1, "maxscore": 0,
                     "winmessage": "W"},
        "rooms": {"1": {"name": "ROOM", "description": "A ROOM.", "exits": [0, 0, 0, 0],
                        "scene_id": ""}},
        "objects": {oid: {"name": name, "start_room": 1, "description": "IT.",
                          "properties": "TAKEABLE"} for oid, name in objects.items()},
        "vocabulary": {}, "messages": {}, "responses": [],
    }


def words_for(made, ident):
    """The words the script gives an object (its `syn:` line, or just the ID)."""
    lines = ed.Converter(made).emit().splitlines()
    at = next(n for n, line in enumerate(lines) if line.endswith("obj:" + ident)
              or line == "scenery:" + ident)
    for line in lines[at + 1:]:
        if not line.startswith("\t"):
            break
        if line.startswith("\tsyn:"):
            return set(line[5:].split(","))
    return {ident}


class TestNameWords(unittest.TestCase):
    def test_every_word_of_a_name_that_means_one_object(self):
        made = game(GREASE="TIN OF GREASE", KEY="IRON KEY")
        self.assertEqual(words_for(made, "grease"), {"grease", "tin"})
        self.assertEqual(words_for(made, "key"), {"key", "iron"})

    def test_a_word_two_objects_share_is_given_to_neither_by_this_rule(self):
        made = game(JAR="CLAY JAR", TABLET="CLAY TABLET")
        self.assertEqual(words_for(made, "jar"), {"jar"})
        self.assertEqual(words_for(made, "tablet"), {"tablet"})

    def test_a_word_that_is_another_objects_id_stays_with_that_object(self):
        made = game(LAMP="GREAT LAMP", OIL="CAN OF LAMP OIL")
        self.assertEqual(words_for(made, "lamp"), {"lamp", "great"})
        self.assertEqual(words_for(made, "oil"), {"oil", "can"})

    def test_joining_words_are_not_object_words(self):
        made = game(FLINT="FLINT AND STEEL", ROPE="A COIL OF THE ROPE", NOTE="NOTE FOR IN FROM OR YOU")
        self.assertEqual(words_for(made, "flint"), {"flint", "steel"})
        self.assertEqual(words_for(made, "rope"), {"rope", "coil"})
        self.assertEqual(words_for(made, "note"), {"note", "you"})

    def test_words_with_more_than_letters_are_left_out(self):
        made = game(LOGBOOK="KEEPER'S LOG-BOOK 2", CARD="KEY-CARD No.7 BLUE")
        self.assertEqual(words_for(made, "logbook"), {"logbook", "2"})     # last word, as before
        self.assertEqual(words_for(made, "card"), {"card", "blue"})

    def test_the_last_word_of_a_name_still_works_as_it_always_has(self):
        made = game(TREASURE="GOLDEN CHALICE")
        self.assertEqual(words_for(made, "treasure"), {"treasure", "golden", "chalice"})

    def test_an_object_with_a_one_word_name_needs_no_extra_words(self):
        self.assertEqual(words_for(game(SWORD="SWORD"), "sword"), {"sword"})

    def test_every_sample_still_converts_without_a_warning(self):
        for path in [REPO / "examples" / n for n in ("lighthouse.json", "station_zero.json",
                                                       "sun_king.json")]:
            conv = ed.Converter(json.loads(path.read_text()))
            conv.emit()
            self.assertEqual(conv.warnings, [], path.name)


@unittest.skipUnless(COMPILER.exists(), "needs tools/script_compiler (sh tools/setup_compiler.sh)")
class TestOnTheC64(unittest.TestCase):
    """The Lighthouse, compiled: what the player's own lookup finds."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        made = json.loads((REPO / "examples" / "lighthouse.json").read_text())
        proj = Path(cls.tmp.name)
        script = ed.prepare_graphical_project(
            made, proj, REPO / "engine" / "stdlib.hjt", REPO / "engine" / "font.png")
        done = subprocess.run([str(COMPILER), script, "tmp.h", "advcartridge"],
                              cwd=proj, capture_output=True, text=True)
        cls.errors = [l for l in (done.stdout + done.stderr).splitlines() if l.startswith("ERR")]
        cls.cartridge = ed.settle_word_tables((proj / "advcartridge").read_bytes())

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def found(self, word):
        return tables.find(self.cartridge, tables.OBJECTS, tables.petscii(word),
                           tables.OBJECT_INDEX)

    def test_it_compiles(self):
        self.assertEqual(self.errors, [])

    def test_tin_and_grease_are_the_same_object(self):
        self.assertIsNotNone(self.found("grease"))
        self.assertEqual(self.found("tin"), self.found("grease"))

    def test_the_other_objects_answer_to_their_words_too(self):
        for one, other in (("iron", "key"), ("can", "oil"), ("box", "matches"),
                           ("oak", "door"), ("rusted", "hatch"), ("great", "lamp")):
            self.assertIsNotNone(self.found(other), other)
            self.assertEqual(self.found(one), self.found(other), one)

    def test_lamp_means_the_lamp_not_the_lamp_oil(self):
        self.assertNotEqual(self.found("lamp"), self.found("oil"))

    def test_no_word_is_lost_to_the_players_lookup(self):
        self.assertEqual(tables.lost(self.cartridge), [])


if __name__ == "__main__":
    unittest.main()
