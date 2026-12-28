"""The AI option: an idea in, an adventure that can be finished out.

Claude is replaced by a stand-in here (tests/ai_fakes.py), so nothing is
spent and nothing needs a key. What is real is everything after Claude
answers: the translation into the editor's game, the editor's own checks,
and the walkthrough being played on the game engine.
"""
import json
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tests"))

from ai_fakes import FakeClaude, answer, good  # noqa: E402
import adventure_editor_v7 as ed  # noqa: E402
import ai_sketch  # noqa: E402
import test_examples  # noqa: E402


def room(sketch, rid):
    return next(r for r in sketch["rooms"] if r["id"] == rid)


def response(sketch, cmd):
    return next(r for r in sketch["responses"] if r["command"] == cmd)


class TestTheExampleClaudeIsShown(unittest.TestCase):
    def test_it_is_the_lighthouse_sample_exactly(self):
        game = json.loads((REPO / "examples" / "lighthouse.json").read_text())
        walk = test_examples.WALKTHROUGHS["lighthouse"].split(",")
        self.assertEqual(ai_sketch.EXAMPLE, ai_sketch.from_game(game, walk))

    def test_it_passes_its_own_checks(self):
        game, walk, must, look = ai_sketch.check(good())
        self.assertEqual((must, look), ([], []))
        self.assertTrue(ai_sketch.play(game, walk).win)

    def test_it_is_in_the_instructions(self):
        self.assertIn('"USE KEY DOOR"', ai_sketch.SYSTEM)

    def test_every_sample_but_the_castle_passes_the_checks(self):
        for entry in test_examples.entries():
            game = test_examples.load(entry)
            walk = test_examples.WALKTHROUGHS[entry["id"]].split(",")
            _, _, must, look = ai_sketch.check(ai_sketch.from_game(game, walk))
            if entry["id"] == "castle":     # its known quirks are found
                self.assertTrue(any("WIZARD" in m for m in must))
            else:
                self.assertEqual((must, look), ([], []), entry["id"])


class TestTheFormClaudeAnswersIn(unittest.TestCase):
    def walk(self, schema, path="answer"):
        yield path, schema
        if schema.get("type") == "object":
            for name, sub in schema["properties"].items():
                yield from self.walk(sub, path + "." + name)
        if schema.get("type") == "array":
            yield from self.walk(schema["items"], path + "[]")

    def test_every_object_is_closed_and_asks_for_all_its_fields(self):
        for path, schema in self.walk(ai_sketch.SCHEMA):
            if schema.get("type") == "object":
                self.assertIs(schema["additionalProperties"], False, path)
                self.assertEqual(schema["required"], list(schema["properties"]), path)

    def test_it_uses_only_what_structured_output_supports(self):
        allowed = {"type", "description", "properties", "required",
                   "additionalProperties", "items"}
        for path, schema in self.walk(ai_sketch.SCHEMA):
            self.assertLessEqual(set(schema), allowed, path)

    def test_the_example_fits_it(self):
        def fits(value, schema, path):
            kind = schema["type"]
            if kind == "object":
                self.assertEqual(list(value), list(schema["properties"]), path)
                for name, sub in schema["properties"].items():
                    fits(value[name], sub, path + "." + name)
            elif kind == "array":
                for item in value:
                    fits(item, schema["items"], path + "[]")
            else:
                want = {"string": str, "integer": int, "boolean": bool}[kind]
                self.assertIsInstance(value, want, path)
        fits(ai_sketch.EXAMPLE, ai_sketch.SCHEMA, "answer")


class TestTurningAnAnswerIntoAGame(unittest.TestCase):
    def test_it_is_the_game_the_editor_saves(self):
        game, walk, lost = ai_sketch.to_game(good())
        saved = json.loads((REPO / "examples" / "lighthouse.json").read_text())
        self.assertEqual(lost, [])
        for part in ("rooms", "objects", "vocabulary", "messages", "responses"):
            self.assertEqual(game[part], saved[part], part)
        self.assertEqual(game["scenes"], {})
        self.assertEqual(game["settings"]["title"], "THE LIGHTHOUSE")
        self.assertEqual(game["settings"]["author"], "AI SKETCH")
        self.assertEqual(walk[:3], ["E", "TAKE KEY", "TAKE GREASE"])

    def test_text_is_made_safe_for_the_c64_and_the_disk_format(self):
        clean = ai_sketch.clean
        self.assertEqual(clean("A note: \u201chello\u201d = hi\u2026", 99),
                         "A NOTE, 'HELLO' - HI...")
        self.assertEqual(clean("  two\n lines\tand   gaps ", 99), "TWO LINES AND GAPS")
        self.assertEqual(clean("caf\u00e9 \u2603", 99), "CAF")

    def test_long_text_is_cut_at_a_sentence_or_a_word(self):
        clean = ai_sketch.clean
        self.assertEqual(clean("One sentence here. And a second one that runs on.", 30),
                         "ONE SENTENCE HERE.")
        self.assertEqual(clean("no full stop anywhere in this line of text", 20),
                         "NO FULL STOP")
        self.assertLessEqual(len(clean("x" * 500, 30)), 30)

    def test_no_text_can_carry_a_separator_into_the_game(self):
        sketch = good()
        sketch["title"] = 'The "Light": house = 1'
        room(sketch, 1)["description"] = "Sign: KEEP OUT = danger"
        sketch["objects"][0]["description"] = "Label: property of keeper"
        sketch["messages"][0]["text"] = "It says: A = B"
        sketch["responses"][0]["message"] = 'Click: "open"'
        game, _, _ = ai_sketch.to_game(sketch)
        for text in list(test_examples.all_texts(game)) + list(game["messages"].values()) \
                + [game["settings"]["title"]]:
            self.assertNotIn(":", text)
            self.assertNotIn("=", text)
            self.assertNotIn('"', text)

    def test_filler_words_are_dropped_from_commands_as_the_engine_drops_them(self):
        sketch = good()
        response(sketch, "USE KEY DOOR")["command"] = "use the key on door"
        game, _, _ = ai_sketch.to_game(sketch)
        self.assertEqual(game["responses"][0]["command"], "USE KEY DOOR")

    def test_a_verb_the_list_forgot_is_added(self):
        sketch = good()
        sketch["verbs"] = []
        game, _, _ = ai_sketch.to_game(sketch)
        for verb in ("READ", "LIGHT", "FILL"):
            self.assertEqual(game["vocabulary"][verb], [])

    def test_a_synonym_cannot_take_a_word_already_in_use(self):
        sketch = good()
        sketch["verbs"] = [{"verb": "light", "synonyms": ["get", "ignite", "lamp"]},
                           {"verb": "TAKE", "synonyms": ["STEAL"]}]
        game, _, _ = ai_sketch.to_game(sketch)
        self.assertEqual(game["vocabulary"]["LIGHT"], ["IGNITE"])
        self.assertEqual(game["vocabulary"]["TAKE"], ["GET", "GRAB"])

    def test_ids_used_twice_are_reported_not_merged(self):
        sketch = good()
        sketch["rooms"].append(dict(room(sketch, 1)))
        sketch["objects"].append(dict(sketch["objects"][0]))
        _, _, lost = ai_sketch.to_game(sketch)
        self.assertEqual(len(lost), 2)

    def test_missing_parts_do_not_crash_it(self):
        game, walk, must, _ = ai_sketch.check({})
        self.assertEqual(walk, [])
        self.assertTrue(must)


class TestWhatTheChecksCatch(unittest.TestCase):
    def must(self, change):
        sketch = good()
        change(sketch)
        return "\n".join(ai_sketch.check(sketch)[2])

    def test_an_exit_to_nowhere(self):
        self.assertIn("Room 1's north exit leads to 99",
                      self.must(lambda s: room(s, 1).update(north=99)))

    def test_a_start_room_that_is_not_a_room(self):
        self.assertIn("start_room 42", self.must(lambda s: s.update(start_room=42)))

    def test_an_object_in_no_room(self):
        self.assertIn("Object KEY starts in room 77",
                      self.must(lambda s: s["objects"][0].update(room=77)))

    def test_a_noun_that_is_not_an_object(self):
        found = self.must(lambda s: response(s, "READ LOGBOOK").update(command="READ DIARY"))
        self.assertIn("names DIARY", found)

    def test_a_response_the_engine_would_never_reach(self):
        found = self.must(lambda s: s["responses"].append(
            {"command": "TAKE KEY", "condition": "", "message": "GOT IT.", "action": ""}))
        self.assertIn("never runs", found)

    def test_a_response_written_with_a_synonym_the_game_would_rewrite(self):
        found = self.must(lambda s: response(s, "READ LOGBOOK").update(command="STUDY LOGBOOK"))
        self.assertIn("the game turns STUDY into READ", found)
        found = self.must(lambda s: s["responses"].append(
            {"command": "X LAMP", "condition": "AT 7", "message": "A LAMP.", "action": ""}))
        self.assertIn("the game turns X into EXAMINE", found)

    def test_one_id_that_begins_another(self):
        found = self.must(lambda s: s["objects"].append(
            {"id": "KEYCARD", "name": "KEYCARD", "room": 1, "description": "A CARD.",
             "takeable": True}))
        self.assertIn("KEY is the beginning of KEYCARD", found)

    def test_an_action_the_engines_do_not_have(self):
        found = self.must(lambda s: response(s, "READ LOGBOOK").update(action="SPAWN GHOST"))
        self.assertIn("no 'SPAWN' action", found)

    def test_a_condition_the_engines_do_not_have(self):
        found = self.must(lambda s: response(s, "READ LOGBOOK").update(condition="SCORE > 5"))
        self.assertIn("does not understand the condition", found)

    def test_actions_that_point_at_nothing(self):
        for action, said in (("UNLOCK UP 2 TO 4", "UNLOCK <DIRECTION>"),
                             ("UNLOCK NORTH 2 TO 40", "UNLOCK <DIRECTION>"),
                             ("REMOVE SPOON", "removes 'SPOON'"),
                             ("MSG NOPE", "shows message 'NOPE'"),
                             ("MOVE TO 40", "moves the player to '40'"),
                             ("SCORE LOTS", "SCORE takes a number")):
            found = self.must(lambda s: response(s, "READ LOGBOOK").update(action=action))
            self.assertIn(said, found, action)

    def test_conditions_that_point_at_nothing(self):
        for condition, said in (("AT 40", "not a room"), ("HAS SPOON", "HAS takes one object id"),
                                ("NOT HAS DOOR", "DOOR cannot be carried")):
            found = self.must(lambda s: response(s, "READ LOGBOOK").update(condition=condition))
            self.assertIn(said, found, condition)

    def test_no_winning_move_or_two(self):
        self.assertIn("0 responses have the WINXXX",
                      self.must(lambda s: [r.update(action=r["action"].replace(",WINXXX", ""))
                                           for r in s["responses"]]))
        self.assertIn("2 responses have the WINXXX",
                      self.must(lambda s: response(s, "READ LOGBOOK").update(action="WINXXX")))

    def test_more_than_the_older_engine_holds(self):
        def many(s):
            s["responses"] += [{"command": "READ LOGBOOK", "condition": "AT %d" % (n % 7 + 1),
                                "message": "NOTHING NEW.", "action": ""} for n in range(15)]
        self.assertIn("the older engine holds 20", self.must(many))

    def test_too_few_rooms(self):
        self.assertIn("write between 3 and 12",
                      self.must(lambda s: s.update(rooms=s["rooms"][:2])))

    def test_a_walkthrough_that_does_not_win_comes_back_with_what_happened(self):
        found = self.must(lambda s: s["walkthrough"].remove("TAKE KEY"))
        self.assertIn("does not win", found)
        self.assertIn("> USE KEY DOOR  ->  NOTHING HAPPENS.", found.upper())
        self.assertIn("(now in room 2)", found)

    def test_no_walkthrough_and_an_endless_one(self):
        self.assertIn("no walkthrough", self.must(lambda s: s.update(walkthrough=[])))
        self.assertIn("keep it under 80", self.must(lambda s: s.update(walkthrough=["LOOK"] * 81)))


class TestWhatIsOnlyNoted(unittest.TestCase):
    def look(self, change):
        sketch = good()
        change(sketch)
        game, _, must, look = ai_sketch.check(sketch)
        self.assertEqual(must, [])
        return game, "\n".join(look)

    def test_points_that_can_be_had_twice(self):
        def farm(s):
            r = response(s, "USE OIL LAMP")
            r["action"] = "SET FLAG.LAMP_FULL,SCORE 50"
            s["walkthrough"] = ["USE OIL LAMP" if c == "FILL LAMP" else c
                                for c in s["walkthrough"]]
        _, found = self.look(farm)
        self.assertIn("Typing USE OIL LAMP a second time scores", found)

    def test_a_win_that_needs_nothing(self):
        def easy(s):
            s["responses"].insert(0, {"command": "READ LOGBOOK", "condition": "",
                                      "message": "YOU WIN.", "action": "WINXXX"})
            response(s, "LIGHT LAMP")  # still there
            for r in s["responses"][1:]:
                r["action"] = r["action"].replace(",WINXXX", "")
            s["walkthrough"] = ["READ LOGBOOK"]
        _, found = self.look(easy)
        self.assertIn("wins on its own", found)
        self.assertIn("Nothing gives points", found)

    def test_a_room_nobody_can_reach(self):
        def island(s):
            s["rooms"].append({"id": 8, "name": "ISLAND", "description": "ALONE.",
                               "north": 0, "south": 0, "east": 0, "west": 0})
        _, found = self.look(island)
        self.assertIn("Room 8 (ISLAND) can never be reached", found)

    def test_a_way_with_no_way_back(self):
        # the door the key opens: north from 2 to 4, and no way south again
        _, found = self.look(lambda s: room(s, 4).update(south=0))
        self.assertIn("go north from room 2 to room 4, but not back", found)

    def test_the_maximum_score_is_what_the_walkthrough_earns(self):
        def cheaper(s):
            r = response(s, "USE KEY DOOR")
            r["action"] = r["action"].replace("SCORE 20", "SCORE 5")
        game, found = self.look(cheaper)
        self.assertEqual(found, "")
        self.assertEqual(game["settings"]["maxscore"], 185)


class TestAskingClaude(unittest.TestCase):
    def test_a_good_answer_is_returned_after_one_request(self):
        claude = FakeClaude(good())
        made = ai_sketch.make_adventure(claude, "a lighthouse in a storm")
        self.assertEqual(made["attempts"], 1)
        self.assertEqual(made["notes"], [])
        self.assertEqual(made["game"]["settings"]["maxscore"], 200)
        self.assertTrue(ai_sketch.play(made["game"], made["walkthrough"]).win)
        self.assertEqual(len(claude.requests), 1)

    def test_the_request_is_the_one_the_api_expects(self):
        claude = FakeClaude(good())
        ai_sketch.make_adventure(claude, "a lighthouse")
        sent = claude.requests[0]
        self.assertEqual(sent["model"], "claude-opus-5-6")
        self.assertEqual(sent["max_tokens"], 16000)
        self.assertEqual(sent["output_config"],
                         {"effort": "medium",
                          "format": {"type": "json_schema", "schema": ai_sketch.SCHEMA}})
        self.assertEqual(sent["fallbacks"], "default")
        self.assertEqual(sent["betas"], ["server-side-fallback-2026-07-01"])
        self.assertEqual(sent["system"], ai_sketch.SYSTEM)
        self.assertEqual([m["role"] for m in sent["messages"]], ["user"])
        # nothing about thinking or sampling: this model takes neither
        self.assertLessEqual(set(sent), {"model", "max_tokens", "system", "messages",
                                         "output_config", "fallbacks", "betas"})

    def test_the_idea_is_passed_as_a_theme_and_trimmed(self):
        claude = FakeClaude(good())
        ai_sketch.make_adventure(claude, "  pirates\n\n and   parrots ")
        text = claude.requests[0]["messages"][0]["content"]
        self.assertIn("<idea>\npirates and parrots\n</idea>", text)

    def test_an_idea_longer_than_the_limit_is_cut(self):
        claude = FakeClaude(good())
        ai_sketch.make_adventure(claude, "z" * 5000)
        self.assertEqual(claude.requests[0]["messages"][0]["content"].count("z"), 400)

    def test_a_blank_idea_asks_for_a_surprise(self):
        claude = FakeClaude(good())
        ai_sketch.make_adventure(claude, "   ")
        self.assertIn("Surprise them", claude.requests[0]["messages"][0]["content"])

    def test_a_broken_answer_is_sent_back_once_with_the_findings(self):
        broken = good()
        broken["walkthrough"].remove("TAKE KEY")
        claude = FakeClaude(broken, good())
        made = ai_sketch.make_adventure(claude, "a lighthouse")
        self.assertEqual(made["attempts"], 2)
        again = claude.requests[1]["messages"][0]["content"]
        self.assertIn("does not win the game", again)
        self.assertIn('"IRON KEY"', again)            # its own answer, to correct
        self.assertIn("<idea>\na lighthouse\n</idea>", again)

    def test_an_answer_broken_twice_is_not_handed_over(self):
        broken = good()
        broken["walkthrough"] = ["N"]
        claude = FakeClaude(broken, broken)
        with self.assertRaises(ai_sketch.SketchError) as caught:
            ai_sketch.make_adventure(claude, "a lighthouse")
        self.assertEqual(caught.exception.reason, "failed_checks")
        self.assertEqual(len(claude.requests), 2)

    def test_things_only_worth_a_look_do_not_cost_a_second_request(self):
        noted = good()
        noted["rooms"].append({"id": 8, "name": "ISLAND", "description": "ALONE.",
                               "north": 0, "south": 0, "east": 0, "west": 0})
        claude = FakeClaude(noted)
        made = ai_sketch.make_adventure(claude, "a lighthouse")
        self.assertEqual(len(claude.requests), 1)
        self.assertEqual(made["notes"], ["Room 8 (ISLAND) can never be reached."])

    def test_a_declined_request_says_so(self):
        claude = FakeClaude(answer("", stop_reason="refusal"))
        with self.assertRaises(ai_sketch.SketchError) as caught:
            ai_sketch.make_adventure(claude, "something")
        self.assertEqual(caught.exception.reason, "declined")

    def test_an_answer_that_was_cut_off_is_not_read(self):
        for stop in ("max_tokens", "schema_enforcement_failed"):
            claude = FakeClaude(answer(json.dumps(good())[:200], stop_reason=stop))
            with self.assertRaises(ai_sketch.SketchError) as caught:
                ai_sketch.make_adventure(claude, "something")
            self.assertEqual(caught.exception.reason, "no_answer", stop)

    def test_an_answer_that_is_not_the_form_asked_for(self):
        for text in ("not json", "[1, 2]", ""):
            claude = FakeClaude(answer(text))
            with self.assertRaises(ai_sketch.SketchError) as caught:
                ai_sketch.make_adventure(claude, "something")
            self.assertEqual(caught.exception.reason, "no_answer", text)


class TestTheGameItHandsOver(unittest.TestCase):
    """What the editor and both disk builds do with it."""

    def setUp(self):
        self.game = ai_sketch.make_adventure(FakeClaude(good()), "a lighthouse")["game"]

    def test_the_text_disk_builds(self):
        runtime = (REPO / "legacy" / ed.AdventureEditor.BASIC_RUNTIME).read_text()
        self.assertEqual(len(ed.build_text_disk(self.game, runtime)["disk"]), 174848)

    def test_the_graphical_converter_takes_it_without_a_warning(self):
        conv = ed.Converter(self.game, crop_offset=ed.STORYTLLR_CROP_OFFSET)
        conv.emit()
        self.assertEqual(conv.warnings, [])

    def test_it_saves_and_loads_as_json(self):
        self.assertEqual(json.loads(json.dumps(self.game)), self.game)


if __name__ == "__main__":
    unittest.main()
