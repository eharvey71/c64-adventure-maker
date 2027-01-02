"""Text disk: an object answers to the words of its name, not only its ID.

The BASIC player (legacy/advplay-c64-current.bas) knows objects by ID. The
editor writes each object's usable name words into the .adv as a sixth
field, and the player swaps a typed name word for the ID before it looks at
the command. web/test_emulator.cjs types them on the emulated C64; these
tests cover which words are chosen and how they are written.
"""
import json
import re
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

import adventure_editor_v7 as ed  # noqa: E402

RUNTIME = (REPO / "legacy" / "advplay-c64-current.bas").read_text()


def game(objects, responses=(), vocabulary=None):
    return {
        "settings": {"title": "T"},
        "rooms": {"1": {"name": "R", "description": "D", "exits": [0, 0, 0, 0]}},
        "objects": {
            oid: {"name": name, "start_room": 1, "description": "D", "properties": "TAKEABLE"}
            for oid, name in objects.items()},
        "vocabulary": vocabulary or {},
        "messages": {},
        "responses": [{"command": c, "condition": "", "message": "M", "action": ""}
                      for c in responses],
    }


def object_lines(g):
    text = ed.generate_adv(g)
    block = text.split("[OBJECTS]")[1].split("[VOCABULARY]")[0]
    return [line for line in block.split("\n") if line and not line.startswith("#")]


class TestWhichWords(unittest.TestCase):
    def words(self, *args, **kwargs):
        return ed.text_name_words(game(*args, **kwargs))

    def test_the_other_words_of_a_name(self):
        self.assertEqual(self.words({"GREASE": "TIN OF GREASE"}), {"GREASE": ["TIN"]})

    def test_in_the_order_of_the_name_each_once(self):
        self.assertEqual(self.words({"BOOK": "OLD RED OLD BOOK"}), {"BOOK": ["OLD", "RED"]})

    def test_a_word_two_objects_share_means_neither(self):
        self.assertEqual(self.words({"LAMP": "GREAT LAMP", "OIL": "CAN OF LAMP OIL",
                                     "GLOBE": "GREAT GLOBE"}), {"OIL": ["CAN"]})

    def test_a_word_that_starts_an_id_is_left_to_that_object(self):
        # The player takes an ID's first letters, so KEY and KE mean the KEYRING.
        self.assertEqual(self.words({"KEYRING": "RING", "BOX": "KEY BOX", "CASE": "KE CASE"}),
                         {"KEYRING": ["RING"]})

    def test_a_word_a_response_uses_stays_as_typed(self):
        self.assertEqual(self.words({"GATE": "OAK DOOR"}, responses=["OPEN DOOR"]),
                         {"GATE": ["OAK"]})

    def test_vocabulary_and_the_players_own_words_are_left_out(self):
        self.assertEqual(
            self.words({"TOME": "READ LOOK STUDY QUIT TOME"},
                       vocabulary={"READ": ["STUDY"]}), {})

    def test_joining_words_and_words_with_other_characters_are_left_out(self):
        self.assertEqual(self.words({"LOGBOOK": "THE KEEPER'S LOG-BOOK OF 1890"}), {})

    def test_an_object_with_nothing_to_add_is_not_listed(self):
        self.assertEqual(self.words({"SWORD": "SWORD"}), {})

    def test_never_more_words_than_the_player_has_room_for(self):
        many = {"O%02d" % n: "AA%s BB%s CC%s" % ((chr(65 + n // 26) + chr(65 + n % 26),) * 3)
                for n in range(30)}
        words = self.words(many)
        self.assertEqual(sum(len(w) for w in words.values()), ed.TEXT_NAME_WORD_LIMIT)
        self.assertEqual(list(words)[:3], ["O00", "O01", "O02"])

    def test_the_samples(self):
        with open(REPO / "examples" / "lighthouse.json") as f:
            lighthouse = json.load(f)
        self.assertEqual(ed.text_name_words(lighthouse), {
            "DOOR": ["OAK"], "GREASE": ["TIN"], "HATCH": ["RUSTED"], "KEY": ["IRON"],
            "LAMP": ["GREAT"], "MATCHES": ["BOX"], "OIL": ["CAN"]})


class TestTheGameFile(unittest.TestCase):
    def test_the_words_are_a_sixth_field(self):
        self.assertEqual(object_lines(game({"GREASE": "TIN OF GREASE"})),
                         ["GREASE:1:TIN OF GREASE:D:TAKEABLE:TIN"])

    def test_several_words_are_separated_by_commas(self):
        self.assertEqual(object_lines(game({"BOOK": "OLD RED BOOK"})),
                         ["BOOK:1:OLD RED BOOK:D:TAKEABLE:OLD,RED"])

    def test_an_object_without_words_is_written_as_before(self):
        self.assertEqual(object_lines(game({"SWORD": "SWORD"})), ["SWORD:1:SWORD:D:TAKEABLE"])

    def test_the_file_the_c64_reads_has_them(self):
        self.assertIn(b"GREASE:1:TIN OF GREASE:D:TAKEABLE:TIN\r",
                      ed.adv_bytes(game({"GREASE": "TIN OF GREASE"})))


class TestThePlayer(unittest.TestCase):
    """The BASIC side, as far as it can be checked without running it."""

    def test_it_has_room_for_as_many_words_as_the_editor_writes(self):
        sizes = re.search(r"dim aw\$\((\d+)\),ai\((\d+)\)", RUNTIME).groups()
        self.assertEqual(sizes, (str(ed.TEXT_NAME_WORD_LIMIT),) * 2)
        self.assertIn("na<%d then na=na+1" % ed.TEXT_NAME_WORD_LIMIT, RUNTIME)

    def test_the_sixth_field_is_read_as_name_words(self):
        self.assertRegex(RUNTIME, r"(?m)^3165 if fi=5 then gosub 3200")

    def test_words_are_swapped_after_the_command_is_tidied(self):
        lines = [int(m) for m in re.findall(r"(?m)^(\d+) gosub 7[123]00", RUNTIME)]
        self.assertEqual(lines, sorted(lines))
        order = re.findall(r"(?m)^\d+ gosub (7[123]00)", RUNTIME)
        self.assertEqual(order, ["7100", "7200", "7300"])

    def test_the_first_word_is_never_swapped(self):
        self.assertRegex(RUNTIME, r"(?m)^7365 if zm=1 then zr\$=zw\$:return")

    def test_the_players_own_words_are_the_ones_the_editor_keeps_clear_of(self):
        for word in ed.TEXT_BUILTIN_WORDS:
            with self.subTest(word=word):
                self.assertIn('"%s' % word.lower(), RUNTIME)

    def test_the_new_lines_fit_a_c64_screen_line(self):
        for line in RUNTIME.split("\n"):
            number = int(line.split(" ", 1)[0]) if line[:1].isdigit() else 0
            if 3200 <= number <= 3280 or 7300 <= number <= 7395 or number in (66, 3165, 5178):
                self.assertLessEqual(len(line), 80, line)


if __name__ == "__main__":
    unittest.main()
