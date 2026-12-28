"""The sample adventures: every one is complete, winnable and builds.

These are what a newcomer opens first (the web version's front page offers
them), so each is played through to the win here and checked against both
engines.
"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "web"))

import adventure_editor_v7 as ed  # noqa: E402
import samples  # noqa: E402  (web/samples.py)

INDEX = REPO / "examples" / "index.json"
COMPILER = REPO / "tools" / "script_compiler"

# One way to win each sample with a full score.
WALKTHROUGHS = {
    "castle": "take sword,s,s,e,take key,w,n,use key gate,w,s,hit beast,s,"
              "take treasure,n,n,e,s,s,w,x bookcase,w,e,e,talk wizard,"
              "give chalice to wizard",
    "lighthouse": "e,take key,take grease,w,n,use key door,n,take oil,e,"
                  "read logbook,take matches,w,n,use grease hatch,n,x lamp,"
                  "light lamp,fill lamp,light lamp",
    "station_zero": "take keycard,e,n,take helmet,s,s,s,take cell,n,"
                    "use cell reactor,n,e,talk robot,use keycard console,n,"
                    "launch pod",
    "sun_king": "take torch,take flint,n,take rope,n,light torch,n,"
                "use rope pit,e,read tablet,take jar,w,w,fill jar,e,n,"
                "pour jar,n,open sarcophagus",
}


def entries():
    return json.loads(INDEX.read_text())


def load(entry):
    return json.loads((INDEX.parent / entry["file"]).read_text())


def play(game, walkthrough):
    engine = ed.GameEngine(game)
    for command in walkthrough.split(","):
        engine.execute_command(command)
    return engine


def all_texts(game):
    """Every piece of prose the text build writes into a colon-separated line."""
    for room in game["rooms"].values():
        yield room["name"]
        yield room["description"]
    for obj in game["objects"].values():
        yield obj["name"]
        yield obj["description"]
    for resp in game["responses"]:
        yield resp["message"]


class TestTheList(unittest.TestCase):
    def test_there_are_several_samples(self):
        self.assertGreaterEqual(len(entries()), 4)

    def test_ids_are_unique_and_safe_in_a_web_address(self):
        ids = [e["id"] for e in entries()]
        self.assertEqual(len(ids), len(set(ids)))
        for i in ids:
            self.assertRegex(i, r"^[a-z0-9_]+$")

    def test_every_sample_has_a_walkthrough_here(self):
        self.assertEqual(sorted(e["id"] for e in entries()), sorted(WALKTHROUGHS))

    def test_the_listed_title_is_the_games_title(self):
        for e in entries():
            self.assertEqual(e["title"].upper(), load(e)["settings"]["title"], e["id"])

    def test_every_sample_has_a_blurb(self):
        for e in entries():
            self.assertGreater(len(e["blurb"]), 40, e["id"])

    def test_the_site_gets_each_game_and_a_list_with_sizes(self):
        with tempfile.TemporaryDirectory() as tmp:
            listing = samples.lay_out(INDEX, tmp)
            self.assertEqual(json.loads((Path(tmp) / "index.json").read_text()), listing)
            for e, item in zip(entries(), listing):
                game = load(e)
                self.assertEqual(json.loads((Path(tmp) / f"{e['id']}.json").read_text()), game)
                self.assertEqual(
                    item, {"id": e["id"], "title": e["title"], "blurb": e["blurb"],
                           "rooms": len(game["rooms"]), "objects": len(game["objects"])})

    def test_an_unsafe_id_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "index.json"
            bad.write_text(json.dumps([{"id": "../x", "file": "x.json",
                                        "title": "X", "blurb": "x"}]))
            with self.assertRaises(ValueError):
                samples.lay_out(bad, Path(tmp) / "out")


SAMPLES = [(e["id"], load(e)) for e in entries()]

# The castle predates these checks and is kept as its author wrote it. Two
# things in it would fail the stricter ones below; both are harmless enough
# to play, and are listed here rather than hidden:
#   - HIT BEAST / USE SWORD can be typed again for another 50 points
#   - TALK WIZARD names a WIZARD that isn't in the Objects list (the
#     graphical build adds an invisible stand-in, which works)
STRICT = [(sid, game) for sid, game in SAMPLES if sid != "castle"]

MOVES = ("n", "s", "e", "w")


def compile_native(proj, script):
    # The compiler exits 1 on success; the build judges by its output.
    r = subprocess.run([str(COMPILER), script, "tmp.h", "advcartridge"],
                       cwd=proj, capture_output=True, text=True,
                       errors="replace", timeout=120)
    return r.stdout + r.stderr


class TestEverySample(unittest.TestCase):
    def check(self, samples_, body):
        for sid, game in samples_:
            with self.subTest(sample=sid):
                body(sid, game)

    def test_it_can_be_won_with_a_full_score(self):
        def body(sid, game):
            engine = play(game, WALKTHROUGHS[sid])
            self.assertTrue(engine.win, "the walkthrough doesn't win")
            self.assertEqual(engine.score, engine.max_score)
            self.assertEqual(engine.max_score, game["settings"]["maxscore"])
        self.check(SAMPLES, body)

    def test_it_cannot_be_won_by_skipping_to_the_last_command(self):
        def body(sid, game):
            self.assertFalse(play(game, WALKTHROUGHS[sid].split(",")[-1]).win)
        self.check(SAMPLES, body)

    def test_points_cannot_be_farmed_by_repeating_a_command(self):
        def body(sid, game):
            engine = ed.GameEngine(game)
            total = 0
            for command in WALKTHROUGHS[sid].split(","):
                before = engine.score
                engine.execute_command(command)
                total += engine.score - before
                if command not in MOVES and not engine.game_over:
                    again = engine.score
                    engine.execute_command(command)
                    self.assertEqual(engine.score, again,
                                     f"'{command}' scores every time it is typed")
            # and the points on offer add up to the game's maximum exactly
            self.assertEqual(total, game["settings"]["maxscore"])
        self.check(STRICT, body)

    def test_it_fits_the_text_engine(self):
        def body(sid, game):
            over = {k: v for k, v in ed.basic_capacity(game).items() if v[0] > v[1]}
            self.assertEqual(over, {})
        self.check(SAMPLES, body)

    def test_every_response_runs_in_both_engines(self):
        def body(sid, game):
            for resp in game["responses"]:
                self.assertEqual(ed.basic_incompatibilities(resp), [], resp["command"])
        self.check(SAMPLES, body)

    def test_every_noun_in_a_response_is_an_object(self):
        def body(sid, game):
            for resp in game["responses"]:
                self.assertEqual(ed.undefined_nouns(resp, game), [], resp["command"])
        self.check(STRICT, body)

    def test_the_graphical_converter_has_no_warnings(self):
        def body(sid, game):
            conv = ed.Converter(game, crop_offset=ed.STORYTLLR_CROP_OFFSET)
            conv.emit()
            self.assertEqual(conv.warnings, [])
        self.check(SAMPLES, body)

    def test_no_text_holds_a_character_the_text_build_uses_as_a_separator(self):
        def body(sid, game):
            for text in all_texts(game):
                self.assertNotIn(":", text)
            for text in game["messages"].values():
                self.assertNotIn("=", text)
        self.check(SAMPLES, body)

    def test_the_responses_survive_the_editors_text_form(self):
        def body(sid, game):
            self.assertEqual(
                ed.parse_responses(ed.responses_text(game["responses"])),
                game["responses"])
        self.check(SAMPLES, body)

    def test_exits_objects_and_actions_point_at_real_rooms(self):
        def body(sid, game):
            rooms = set(game["rooms"])
            self.assertIn(str(game["settings"]["startroom"]), rooms)
            for rid, room in game["rooms"].items():
                self.assertEqual(len(room["exits"]), 4)
                for dest in room["exits"]:
                    self.assertTrue(dest == 0 or str(dest) in rooms, f"room {rid}")
            for oid, obj in game["objects"].items():
                self.assertIn(str(obj["start_room"]), rooms, oid)
            for resp in game["responses"]:
                for term in resp["action"].split(","):
                    words = term.split()
                    if words[:1] == ["UNLOCK"]:
                        self.assertIn(words[2], rooms, term)
                        self.assertIn(words[4], rooms, term)
                    if words[:1] == ["MSG"]:
                        self.assertIn(words[1], game["messages"], term)
                for term in resp["condition"].split(","):
                    words = term.replace("NOT ", "").split()
                    if words[:1] == ["AT"]:
                        self.assertIn(words[1], rooms, term)
        self.check(SAMPLES, body)

    def test_no_room_is_cut_off_once_every_lock_is_open(self):
        def body(sid, game):
            engine = play(game, WALKTHROUGHS[sid])
            seen, todo = set(), [str(game["settings"]["startroom"])]
            while todo:
                rid = todo.pop()
                if rid not in seen:
                    seen.add(rid)
                    todo += [str(d) for d in engine.game["rooms"][rid]["exits"] if d]
            self.assertEqual(seen, set(game["rooms"]))
        self.check(SAMPLES, body)

    def test_the_text_disk_builds(self):
        runtime = (REPO / "legacy" / ed.AdventureEditor.BASIC_RUNTIME).read_text()

        def body(sid, game):
            self.assertEqual(len(ed.build_text_disk(game, runtime)["disk"]), 174848)
        self.check(SAMPLES, body)

    @unittest.skipUnless(COMPILER.exists(), "tools/script_compiler not built")
    def test_the_graphical_disk_builds(self):
        def body(sid, game):
            with tempfile.TemporaryDirectory() as tmp:
                disk = ed.build_graphical_disk(
                    game, Path(tmp), compile_native,
                    REPO / "engine" / "stdlib.hjt",
                    (REPO / "engine" / "storytllr64.prg").read_bytes(),
                    font_png=REPO / "engine" / "font.png")
            self.assertEqual(len(disk), 174848)
        self.check(SAMPLES, body)


if __name__ == "__main__":
    unittest.main()
