"""The C64 player must be able to find every word of a graphical game.

The player shipped in engine/ has a fault in its word lookup: it loses its
place in a table of words that starts at a memory address ending in $FF
(see settle_word_tables in the editor). Where a table starts depends on the
game's text, so most games never meet it. The Lighthouse sample did: W, S,
TAKE, X and USE were unknown words on the C64 while N and E worked.

`find` below is that lookup as the player's machine code does it
(_findstring in tools/StoryTllrC64-src/bin/storytllr64.asm), fault and
all, so these tests can say what a real C64 would find without one.
"""
import json
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

import adventure_editor_v7 as ed  # noqa: E402

COMPILER = REPO / "tools" / "script_compiler"
VERBS, OBJECTS, OBJECT_INDEX, ROOMS = 10, 11, 12, 13
NAMES = {VERBS: "verbs", OBJECTS: "objects", ROOMS: "rooms"}


def petscii(word):
    """A word as the player holds it: A-Z are 1-26, the rest as typed."""
    return bytes(ord(c) - 96 if "a" <= c <= "z" else ord(c) for c in word.lower())


def unpack(cartridge):
    """(data, directory) of a compiled game."""
    length = struct.unpack_from("<H", cartridge, 2)[0]
    return (cartridge[4:4 + length],
            list(ed.CARTRIDGE_DIRECTORY.unpack_from(cartridge, 4 + length)))


def address(cartridge, table):
    return ed.CARTRIDGE_DATA_ADDRESS + unpack(cartridge)[1][table]


def words(cartridge, table):
    """Every word in a table with its number, read the straightforward way."""
    data, directory = unpack(cartridge)
    at, found = directory[table], []
    while data[at]:
        size = data[at]
        word = bytes(data[at + 1:at + 1 + size])
        number = data[at + 1 + size]
        at += size + 2
        if number == 255:                 # a word that means different things by room
            at += 2 * data[at] + 1
        found.append((word, number))
    return found


def find(cartridge, table, word, index=None):
    """The number the C64 player finds for a typed word, or None.

    `word` is bytes as petscii() gives them. With `index` (the objects'
    first-letter index) the search starts at that letter's first word and
    gives up at the first word with another letter, as the player's does.
    """
    memory = bytearray(0x10000)
    memory[0x4000:0x4000 + len(cartridge) - 2] = cartridge[2:]
    typed = word + b"\0"
    start = address(cartridge, table)
    i = 0
    if index is not None and typed[0] < 26:
        at = address(cartridge, index) + 2 * typed[0]
        i = memory[at] | memory[at + 1] << 8
        if i == 0xFFFF:
            return None
    if memory[start + i] == 0:
        return None
    low = start & 0xFF
    while True:
        size = memory[start + i]
        i += 1
        if memory[start + i] == typed[0]:
            ends = typed[size] if size < len(typed) else 1
            if ends in (0, 32) and bytes(memory[start + i:start + i + size]) == typed[:size]:
                return memory[start + i + size]
        elif index is not None:
            return None
        # To step past this word the player puts the low byte of the table's
        # address in Y, reads the word's number, then INY and reads the next
        # word's length. INY wraps at $FF: that read lands a page too low.
        base = (start - low) + i + size
        number = memory[(base + low) & 0xFFFF]
        after = memory[(base + ((low + 1) & 0xFF)) & 0xFFFF]
        if number == 255:
            i += size + 2 * after + 2
            if memory[start + i] == 0:
                return None
            continue
        i += size + 1
        if after == 0:
            return None


def lost(cartridge):
    """The words the player cannot find, as "table: word"."""
    missing = []
    for table, index in ((VERBS, None), (OBJECTS, OBJECT_INDEX), (ROOMS, None)):
        listed = dict(words(cartridge, table))
        for word, number in listed.items():
            # "put down" is not reached in a game that also has the verb
            # "put": the shorter one is met first. That is the game's
            # vocabulary, not the fault.
            parts = word.split(b" ")
            if any(b" ".join(parts[:n]) in listed for n in range(1, len(parts))):
                continue
            if find(cartridge, table, word, index) != number:
                missing.append("%s: %r" % (NAMES[table], word))
    return missing


def cartridge(before_verbs, verbs, objects=(), rooms=()):
    """A made-up compiled game: `before_verbs` bytes, then the three tables."""
    def table(entries):
        out = b""
        for word, number in entries:
            out += bytes([len(word)]) + petscii(word) + bytes([number])
        return out + b"\0"

    # text before the tables ends in a zero byte, as the compiler's does
    data = bytearray(b"\x07" * (before_verbs - 1) + b"\0")
    directory = [0] * 38
    directory[VERBS] = len(data)
    data += table(verbs)
    directory[OBJECTS] = len(data)
    data += table(objects)
    directory[OBJECT_INDEX] = len(data)       # not used by these tests
    directory[ROOMS] = len(data)
    data += table(rooms)
    for n in range(ROOMS + 1, 37):
        directory[n] = len(data)
    data += b"\x55" * 40                       # the tables that follow
    return (struct.pack("<HH", 0x4000, len(data)) + bytes(data)
            + ed.CARTRIDGE_DIRECTORY.pack(*directory))


# Three-letter verbs take five bytes each, so a word starts exactly 255
# bytes into the list: the step onto it is the one that reads the zero
# byte just before the table and stops.
MANY = [("v" + chr(97 + n // 26) + chr(97 + n % 26), n) for n in range(5, 75)]


def file_on_disk(disk, name):
    """A file's bytes, read back off a .d64 image."""
    def offset(track, sector):
        before = sum(21 if t < 18 else 19 if t < 25 else 18 if t < 31 else 17
                     for t in range(1, track))
        return (before + sector) * 256

    track, sector = 18, 1
    while track:
        block = disk[offset(track, sector):offset(track, sector) + 256]
        for at in range(0, 256, 32):
            entry = block[at:at + 32]
            if entry[2] and entry[5:21].rstrip(b"\xa0").decode("ascii").lower() == name:
                data, (track, sector) = b"", (entry[3], entry[4])
                while track:
                    block = disk[offset(track, sector):offset(track, sector) + 256]
                    data += block[2:] if block[0] else block[2:block[1] + 1]
                    track, sector = block[0], block[1]
                return data
        track, sector = block[0], block[1]
    raise KeyError(name)


class TestThePlayersLookup(unittest.TestCase):
    """What the fault does, on a made-up game."""

    def test_a_table_on_an_ordinary_address_is_searched_to_its_end(self):
        game = cartridge(0x200, MANY)
        self.assertEqual(address(game, VERBS) & 0xFF, 0x02)
        self.assertEqual(lost(game), [])

    def test_a_table_on_an_ff_address_loses_the_words_past_the_first_page(self):
        game = cartridge(0x1FD, MANY)
        self.assertEqual(address(game, VERBS) & 0xFF, 0xFF)
        missing = lost(game)
        self.assertTrue(missing)
        first = [w for w, _ in words(game, VERBS)][0]
        self.assertNotIn("verbs: %r" % first, missing)     # the start of the list still works

    def test_a_word_that_is_only_the_start_of_another_is_not_found(self):
        game = cartridge(0x200, [("with", 18), ("west", 9)])
        self.assertIsNone(find(game, VERBS, petscii("w")))
        self.assertEqual(find(game, VERBS, petscii("west")), 9)


class TestSettling(unittest.TestCase):
    def test_a_table_on_an_ff_address_is_moved_and_every_word_is_found(self):
        game = cartridge(0x1FD, MANY)
        settled = ed.settle_word_tables(game)
        self.assertEqual(address(settled, VERBS) & 0xFF, 0x00)
        self.assertEqual(lost(settled), [])
        self.assertEqual(len(settled), len(game) + 1)

    def test_each_of_the_three_word_tables_is_checked(self):
        for table in (VERBS, OBJECTS, ROOMS):
            for pad in range(0x100, 0x200):
                game = cartridge(pad, MANY[:6], [("lamp", 1), ("key", 2)],
                                 [("hall", 0), ("attic", 1)])
                if address(game, table) & 0xFF == 0xFF:
                    break
            else:
                self.fail("no layout put the %s on an FF address" % NAMES[table])
            settled = ed.settle_word_tables(game)
            for each in (VERBS, OBJECTS, ROOMS):
                self.assertNotEqual(address(settled, each) & 0xFF, 0xFF, NAMES[each])

    def test_moving_one_table_onto_ff_moves_the_next_one_on_again(self):
        # verbs on $FF, and objects one byte short of $FF: moving the verbs
        # would push the objects onto it
        verbs = [("go", 5)]                     # the table is 5 bytes: $FF, then objects at $04
        for size in range(1, 300):
            verbs = [("v" * 3 + str(n), n) for n in range(5, 5 + size)]
            game = cartridge(0x1FD, verbs)
            if address(game, OBJECTS) & 0xFF == 0xFE:
                break
        else:
            self.skipTest("no such layout")
        settled = ed.settle_word_tables(game)
        for each in (VERBS, OBJECTS, ROOMS):
            self.assertNotEqual(address(settled, each) & 0xFF, 0xFF, NAMES[each])
        self.assertEqual(len(settled), len(game) + 2)

    def test_every_table_keeps_its_contents(self):
        game = cartridge(0x1FD, MANY, [("lamp", 1)], [("hall", 0)])
        settled = ed.settle_word_tables(game)
        old_data, old = unpack(game)
        new_data, new = unpack(settled)
        self.assertEqual(old[:5] + old[37:], new[:5] + new[37:])    # the counts are not positions
        starts = sorted(set(old[n] for n in ed.CARTRIDGE_TABLES)) + [len(old_data)]
        for n in ed.CARTRIDGE_TABLES:
            size = starts[starts.index(old[n]) + 1] - old[n]
            self.assertEqual(old_data[old[n]:old[n] + size],
                             new_data[new[n]:new[n] + size], "table %d" % n)
        self.assertEqual(struct.unpack_from("<H", settled, 2)[0], len(new_data))

    def test_a_game_with_no_table_on_ff_is_left_exactly_as_it_was(self):
        game = cartridge(0x200, MANY)
        self.assertIs(ed.settle_word_tables(game), game)

    def test_something_that_is_not_a_compiled_game_is_left_alone(self):
        game = cartridge(0x1FD, MANY)
        for other in (b"", b"\x00", b"not a game at all", game[:-1], game + b"\0",
                      b"\x01\x08" + game[2:]):
            self.assertEqual(ed.settle_word_tables(other), other)


class TestFixingByHand(unittest.TestCase):
    """--fix-cartridge, for disks built outside the editor."""

    def run_it(self, *args):
        return subprocess.run([sys.executable, str(REPO / "adventure_editor_v7.py"), *args],
                              capture_output=True, text=True, timeout=60)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "advcartridge"

    def test_a_game_on_an_ff_address_is_fixed_in_place(self):
        game = cartridge(0x1FD, MANY)
        self.path.write_bytes(game)
        done = self.run_it("--fix-cartridge", str(self.path))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("moved 1 word table the C64 player could not search", done.stdout)
        self.assertEqual(self.path.read_bytes(), ed.settle_word_tables(game))
        self.assertEqual(lost(self.path.read_bytes()), [])

    def test_running_it_again_changes_nothing(self):
        self.path.write_bytes(cartridge(0x1FD, MANY))
        self.run_it("--fix-cartridge", str(self.path))
        once = self.path.read_bytes()
        done = self.run_it("--fix-cartridge", str(self.path))
        self.assertIn("nothing to fix", done.stdout)
        self.assertEqual(self.path.read_bytes(), once)

    def test_a_game_that_needs_nothing_is_not_rewritten(self):
        game = cartridge(0x200, MANY)
        self.path.write_bytes(game)
        done = self.run_it("--fix-cartridge", str(self.path))
        self.assertEqual(done.returncode, 0)
        self.assertIn("nothing to fix", done.stdout)
        self.assertEqual(self.path.read_bytes(), game)

    def test_a_missing_file_is_an_error_not_a_traceback(self):
        done = self.run_it("--fix-cartridge", str(self.path))
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("There is no file named", done.stderr)
        self.assertIn("only for a disk you build by hand", done.stderr)
        self.assertIn("does it for you", done.stderr)
        self.assertNotIn("Traceback", done.stderr)

    def test_a_folder_is_an_error_not_a_traceback(self):
        done = self.run_it("--fix-cartridge", self.tmp.name)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("Could not fix", done.stderr)
        self.assertNotIn("Traceback", done.stderr)

    def test_no_file_named_shows_how_to_use_it(self):
        done = self.run_it("--fix-cartridge")
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("Usage", done.stderr)

    def test_the_export_tells_you_to_run_it_between_compiling_and_the_disk(self):
        steps = ed.manual_build_steps(Path("/tmp/my games/castle"), "castle")
        kinds = [step.split()[0] for step in steps]
        self.assertEqual(kinds, ["cd", "script_compiler", "python3", "c1541", "c1541",
                                 "c1541", "c1541", "for", "x64sc"])
        self.assertIn("--fix-cartridge advcartridge", steps[2])
        self.assertIn("adventure_editor_v7.py", steps[2])
        self.assertEqual(steps[0], "cd '/tmp/my games/castle'")     # a folder with a space

    def test_the_hand_built_disk_is_laid_out_like_the_editors(self):
        steps = ed.manual_build_steps(Path("/tmp/x"), "the_haunted_castle_of_doom")
        label = "the_haunted_cast"                                  # 16 characters, as disk_label
        self.assertEqual(label, ed.disk_label({"settings": {"title": "The Haunted Castle of Doom"}}))
        self.assertEqual(steps[3], 'c1541 -format "%s,%s" d64 the_haunted_castle_of_doom.d64'
                         % (label, ed.GRAPHICAL_DISK_ID))
        # the order the editor writes them in: player, font, game, room pictures
        self.assertTrue(steps[4].endswith("engine/storytllr64.prg " + label), steps[4])
        self.assertTrue(steps[5].endswith("-write img/font font"))
        self.assertTrue(steps[6].endswith("-write advcartridge advcartridge"))
        self.assertIn("img/room*", steps[7])
        self.assertTrue((REPO / "engine" / "storytllr64.prg").exists())
        for step in steps:
            self.assertNotIn("make_d64", step)                      # a script this project never had


@unittest.skipUnless(COMPILER.exists(), "needs tools/script_compiler (sh tools/setup_compiler.sh)")
class TestTheSamples(unittest.TestCase):
    """Every sample, compiled for real: what the C64 would find."""

    @classmethod
    def setUpClass(cls):
        cls.compiled = {}
        index = json.loads((REPO / "examples" / "index.json").read_text())
        cls.tmp = tempfile.TemporaryDirectory()
        for entry in index["games"] if isinstance(index, dict) else index:
            game = json.loads((REPO / "examples" / entry["file"]).read_text())
            proj = Path(cls.tmp.name) / entry["id"]
            proj.mkdir()
            script = ed.prepare_graphical_project(
                game, proj, REPO / "engine" / "stdlib.hjt", REPO / "engine" / "font.png")
            subprocess.run([str(COMPILER), script, "tmp.h", "advcartridge"],
                           cwd=proj, capture_output=True, text=True)
            cls.compiled[entry["id"]] = (game, proj)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_the_lighthouse_as_compiled_has_its_verbs_on_an_ff_address(self):
        # the game that showed the fault; if its text changes this may stop
        # being true, and the check below still covers it
        raw = (self.compiled["lighthouse"][1] / "advcartridge").read_bytes()
        if address(raw, VERBS) & 0xFF != 0xFF:
            self.skipTest("the Lighthouse no longer lands on an FF address")
        missing = lost(raw)
        for word in ("w", "s", "take", "x", "use"):
            self.assertIn("verbs: %r" % petscii(word), missing)
        for word in ("n", "e", "look"):
            self.assertNotIn("verbs: %r" % petscii(word), missing)

    def test_every_word_of_every_sample_is_found_on_the_disk(self):
        player = (REPO / "engine" / "storytllr64.prg").read_bytes()
        for name, (game, proj) in self.compiled.items():
            with self.subTest(game=name):
                disk = ed.graphical_disk(game, proj, player)
                settled = file_on_disk(disk, "advcartridge")
                raw = (proj / "advcartridge").read_bytes()
                self.assertEqual(settled, ed.settle_word_tables(raw))
                self.assertEqual(lost(settled), [])
                for table in (VERBS, OBJECTS, ROOMS):
                    self.assertNotEqual(address(settled, table) & 0xFF, 0xFF)


if __name__ == "__main__":
    unittest.main()
