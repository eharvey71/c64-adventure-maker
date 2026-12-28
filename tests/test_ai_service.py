"""The AI option's web address: who may ask, how often, what comes back.

The daily count is what keeps a public button from running up a bill, so
most of this is about when it moves.
"""
import json
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tests"))

from ai_fakes import Count, FakeClaude, good  # noqa: E402
import ai_sketch  # noqa: E402
import service  # noqa: E402

SITE = "https://c64-adventure-maker.web.app"


def body(idea):
    return json.dumps({"idea": idea}).encode()


class Asked:
    """Stands in for the function that asks Claude; remembers the ideas."""

    def __init__(self, fail=None):
        self.ideas, self.fail = [], fail

    def __call__(self, idea):
        self.ideas.append(idea)
        if self.fail:
            raise self.fail
        return ai_sketch.make_adventure(FakeClaude(good()), idea)


class TestAskingIfItIsOn(unittest.TestCase):
    def test_it_says_how_many_are_left_today(self):
        status, _, said = service.handle("GET", SITE, b"", Count(30, used=12), Asked())
        self.assertEqual((status, said), (200, {"available": True, "left": 18, "cap": 30}))

    def test_asking_costs_nothing(self):
        count, asked = Count(30), Asked()
        service.handle("GET", SITE, b"", count, asked)
        self.assertEqual((count.used, asked.ideas), (0, []))

    def test_a_broken_count_reads_as_not_available(self):
        status, _, said = service.handle("GET", SITE, b"", Count(30, broken=True), Asked())
        self.assertEqual((status, said), (200, {"available": False}))

    def test_the_cap_is_thirty_a_day(self):
        self.assertEqual(service.DAILY_CAP, 30)


class TestAskingForAnAdventure(unittest.TestCase):
    def test_it_returns_the_game_its_solution_and_what_is_left(self):
        count = Count(30, used=4)
        status, _, said = service.handle("POST", SITE, body("a lighthouse"), count, Asked())
        self.assertEqual(status, 200)
        self.assertEqual(said["game"]["settings"]["title"], "THE LIGHTHOUSE")
        self.assertEqual(said["walkthrough"][-1], "LIGHT LAMP")
        self.assertEqual(said["notes"], [])
        self.assertEqual(said["left"], 25)
        self.assertEqual(count.used, 5)

    def test_the_idea_reaches_claude_tidied(self):
        asked = Asked()
        service.handle("POST", SITE, body("  a  haunted\nmill "), Count(30), asked)
        self.assertEqual(asked.ideas, ["a haunted mill"])

    def test_no_idea_at_all_is_fine(self):
        asked = Asked()
        status, _, _ = service.handle("POST", SITE, b"{}", Count(30), asked)
        self.assertEqual((status, asked.ideas), (200, [""]))

    def test_the_answer_is_json_the_page_can_read(self):
        _, _, said = service.handle("POST", SITE, body("x"), Count(30), Asked())
        self.assertEqual(json.loads(json.dumps(said)), said)


class TestTheDailyCap(unittest.TestCase):
    def test_once_used_up_claude_is_not_asked(self):
        count, asked = Count(30, used=30), Asked()
        status, _, said = service.handle("POST", SITE, body("x"), count, asked)
        self.assertEqual(status, 429)
        self.assertEqual(said["error"], "used_up")
        self.assertIn("Come back tomorrow", said["message"])
        self.assertEqual((asked.ideas, count.used), ([], 30))

    def test_the_last_one_of_the_day_works_and_the_next_does_not(self):
        count, asked = Count(30, used=29), Asked()
        first, _, said = service.handle("POST", SITE, body("x"), count, asked)
        second, _, _ = service.handle("POST", SITE, body("x"), count, asked)
        self.assertEqual((first, said["left"], second), (200, 0, 429))
        self.assertEqual(len(asked.ideas), 1)

    def test_it_is_counted_before_claude_is_asked(self):
        count = Count(30)
        seen = []

        def generate(idea):
            seen.append(count.used)
            return ai_sketch.make_adventure(FakeClaude(good()), idea)

        service.handle("POST", SITE, body("x"), count, generate)
        self.assertEqual(seen, [1])

    def test_an_answer_that_fails_its_checks_still_counts(self):
        # Claude was asked and paid for, whatever came back
        for reason in ("failed_checks", "declined", "no_answer"):
            count = Count(30)
            status, _, said = service.handle(
                "POST", SITE, body("x"), count, Asked(fail=ai_sketch.SketchError(reason)))
            self.assertEqual(said["error"], reason)
            self.assertEqual(status, service.STATUS[reason])
            self.assertEqual((count.used, said["left"]), (1, 29), reason)
            self.assertNotIn("game", said)

    def test_when_claude_cannot_be_reached_the_count_is_given_back(self):
        count = Count(30, used=7)
        status, _, said = service.handle(
            "POST", SITE, body("x"), count, Asked(fail=service.Unavailable("down")))
        self.assertEqual((status, said["error"]), (503, "unavailable"))
        self.assertEqual((count.used, said["left"]), (7, 23))

    def test_a_broken_count_stops_the_request_before_claude(self):
        asked = Asked()
        status, _, said = service.handle("POST", SITE, body("x"), Count(30, broken=True), asked)
        self.assertEqual((status, said["error"], asked.ideas), (503, "unavailable", []))


class TestWhatIsTurnedAway(unittest.TestCase):
    def refused(self, method="POST", origin=SITE, data=None):
        count, asked = Count(30), Asked()
        status, _, said = service.handle(method, origin, data, count, asked)
        self.assertEqual((asked.ideas, count.used), ([], 0), "it reached Claude")
        return status, said["error"]

    def test_another_website(self):
        self.assertEqual(self.refused(origin="https://elsewhere.example", data=body("x")),
                         (403, "not_allowed"))

    def test_no_origin_at_all(self):
        self.assertEqual(self.refused(origin="", data=body("x")), (403, "not_allowed"))

    def test_an_idea_that_is_too_long(self):
        self.assertEqual(self.refused(data=body("z" * 401)), (400, "too_long"))
        self.assertEqual(self.refused(data=b"x" * 4001), (400, "too_long"))

    def test_an_idea_at_the_limit_is_taken(self):
        status, _, _ = service.handle("POST", SITE, body("z" * 400), Count(30), Asked())
        self.assertEqual(status, 200)

    def test_a_body_that_is_not_what_the_page_sends(self):
        for data in (b"not json", b"[1]", body(12), b"\xff\xfe"):
            self.assertEqual(self.refused(data=data), (400, "bad_request"), data)

    def test_other_methods(self):
        self.assertEqual(self.refused(method="DELETE")[0], 405)


class TestBrowsersFromTheSite(unittest.TestCase):
    def test_the_sites_two_addresses_are_let_in(self):
        for origin in (SITE, "https://c64-adventure-maker.firebaseapp.com"):
            _, headers, _ = service.handle("GET", origin, b"", Count(30), Asked())
            self.assertEqual(headers["Access-Control-Allow-Origin"], origin)

    def test_nobody_else_is(self):
        for origin in ("https://elsewhere.example", "", "null",
                       "https://c64-adventure-maker.web.app.evil.example"):
            _, headers, _ = service.handle("GET", origin, b"", Count(30), Asked())
            self.assertNotIn("Access-Control-Allow-Origin", headers, origin)

    def test_the_browsers_question_before_a_post_is_answered(self):
        status, headers, said = service.handle("OPTIONS", SITE, b"", Count(30), Asked())
        self.assertEqual((status, said), (204, None))
        self.assertIn("POST", headers["Access-Control-Allow-Methods"])
        self.assertEqual(headers["Access-Control-Allow-Headers"], "Content-Type")

    def test_errors_carry_the_headers_too_so_the_page_can_read_them(self):
        _, headers, _ = service.handle("POST", SITE, body("x"), Count(30, used=30), Asked())
        self.assertEqual(headers["Access-Control-Allow-Origin"], SITE)


class TestWhatIsWrittenToTheLog(unittest.TestCase):
    def test_a_made_adventure_is_logged_without_the_idea(self):
        lines = []
        service.handle("POST", SITE, body("my secret idea"), Count(30), Asked(),
                       log=lambda **f: lines.append(f))
        self.assertEqual(lines[0]["event"], "adventure")
        self.assertEqual(lines[0]["idea_length"], 14)
        self.assertNotIn("secret", json.dumps(lines))

    def test_a_failure_says_why(self):
        lines = []
        service.handle("POST", SITE, body("x"), Count(30),
                       Asked(fail=ai_sketch.SketchError("failed_checks", "no win")),
                       log=lambda **f: lines.append(f))
        self.assertEqual(lines, [{"event": "no_adventure", "reason": "failed_checks",
                                  "detail": "no win"}])


if __name__ == "__main__":
    unittest.main()
