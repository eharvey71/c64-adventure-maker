"""The Cloud Function itself, with Firebase's and Anthropic's real packages.

Skipped where those aren't installed (pip install -r functions/requirements.txt);
CI has a job that installs them. Claude and the database are still stand-ins:
no key, no network, nothing spent.
"""
import importlib.util
import json
import os
import shutil
import sys
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tests"))

from ai_fakes import Count, FakeClaude, good  # noqa: E402

HAVE = all(importlib.util.find_spec(m) for m in
           ("firebase_functions", "firebase_admin", "anthropic", "flask"))
SITE = "https://c64-adventure-maker.web.app"


@unittest.skipUnless(HAVE, "the function's packages are not installed")
class TestTheFunction(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import flask
        import main
        cls.main, cls.app = main, flask.Flask(__name__)

    def call(self, method="GET", data=None, origin=SITE, count=None, claude=None,
             key="sk-test"):
        import flask
        count = count if count is not None else Count(30)
        made = []

        def client(**settings):
            made.append(settings)
            return claude or FakeClaude(good())

        env = {"ANTHROPIC_API_KEY": key} if key is not None else {}
        with mock.patch.object(self.main, "DailyCount", lambda cap: count), \
                mock.patch.object(self.main.anthropic, "Anthropic", client), \
                mock.patch.dict(os.environ, env), \
                mock.patch.object(self.main, "log", lambda **f: None), \
                self.app.test_request_context(
                    "/", method=method, data=data, headers={"Origin": origin},
                    content_type="application/json"):
            if key is None:
                os.environ.pop("ANTHROPIC_API_KEY", None)
            reply = self.main.sketch(flask.request)
        self.clients = made
        said = json.loads(reply.get_data()) if reply.get_data() else None
        return reply, said

    def test_asking_if_it_is_on(self):
        reply, said = self.call(count=Count(30, used=3))
        self.assertEqual(reply.status_code, 200)
        self.assertEqual(reply.mimetype, "application/json")
        self.assertEqual(said, {"available": True, "left": 27, "cap": 30})
        self.assertEqual(reply.headers["Access-Control-Allow-Origin"], SITE)

    def test_an_adventure_comes_back(self):
        count = Count(30)
        reply, said = self.call("POST", json.dumps({"idea": "a lighthouse"}), count=count)
        self.assertEqual(reply.status_code, 200)
        self.assertEqual(said["game"]["settings"]["title"], "THE LIGHTHOUSE")
        self.assertEqual((said["left"], count.used), (29, 1))

    def test_the_key_comes_from_the_secret_with_stray_spaces_removed(self):
        self.call("POST", json.dumps({"idea": "x"}), key="  sk-from-secret\n")
        self.assertEqual(self.clients[0]["api_key"], "sk-from-secret")
        self.assertEqual(self.clients[0]["max_retries"], 1)

    def test_with_no_key_nothing_is_asked_and_nothing_is_counted(self):
        count = Count(30)
        reply, said = self.call("POST", json.dumps({"idea": "x"}), count=count, key=None)
        self.assertEqual((reply.status_code, said["error"]), (503, "unavailable"))
        self.assertEqual((count.used, self.clients), (0, []))

    def test_an_api_failure_is_a_plain_message_and_gives_the_count_back(self):
        import anthropic
        import httpx2

        request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")

        def status(code):
            return httpx2.Response(code, request=request)

        failures = [
            anthropic.AuthenticationError("bad key", response=status(401), body=None),
            anthropic.PermissionDeniedError("no", response=status(403), body=None),
            anthropic.RateLimitError("slow down", response=status(429), body=None),
            anthropic.BadRequestError("bad", response=status(400), body=None),
            anthropic.InternalServerError("oops", response=status(500), body=None),
            anthropic.APIConnectionError(request=request),
            anthropic.APITimeoutError(request=request),
        ]
        for failure in failures:
            count = Count(30)
            reply, said = self.call("POST", json.dumps({"idea": "x"}), count=count,
                                    claude=FakeClaude(failure))
            self.assertEqual((reply.status_code, said["error"]), (503, "unavailable"),
                             type(failure).__name__)
            self.assertEqual(count.used, 0, type(failure).__name__)
            self.assertNotIn("key", said["message"].lower())

    def test_the_browsers_question_before_a_post(self):
        reply, said = self.call("OPTIONS")
        self.assertEqual((reply.status_code, said), (204, None))

    def test_a_huge_body_is_turned_away_unread(self):
        reply, said = self.call("POST", "x" * 50000)
        self.assertEqual((reply.status_code, said["error"]), (400, "too_long"))

    def test_another_site_is_turned_away(self):
        reply, said = self.call("POST", json.dumps({"idea": "x"}), origin="https://x.example")
        self.assertEqual(reply.status_code, 403)
        self.assertNotIn("Access-Control-Allow-Origin", reply.headers)


@unittest.skipUnless(HAVE, "the function's packages are not installed")
class TestWhatFirebaseIsToldToRun(unittest.TestCase):
    def test_one_function_with_the_key_as_a_secret(self):
        # in a fresh Python, as Firebase reads it when publishing
        import subprocess
        import yaml
        out = subprocess.run(
            [sys.executable, "-c",
             "from firebase_functions.private import serving as s;"
             "print(s.functions_as_yaml(s.get_functions()))"],
            cwd=REPO / "functions", capture_output=True, text=True, timeout=120)
        self.assertEqual(out.returncode, 0, out.stderr)
        spec = yaml.safe_load(out.stdout)
        self.assertEqual(list(spec["endpoints"]), ["sketch"])
        sketch = spec["endpoints"]["sketch"]
        self.assertEqual(sketch["secretEnvironmentVariables"], [{"key": "ANTHROPIC_API_KEY"}])
        self.assertEqual(sketch["region"], ["us-central1"])
        self.assertEqual(sketch["platform"], "gcfv2")
        self.assertEqual(sketch["maxInstances"], 2)
        # several visitors at once: one's two-minute wait must not shut the rest out
        self.assertEqual((sketch["cpu"], sketch["concurrency"]), (1, 10))
        self.assertEqual(sketch["timeoutSeconds"], 540)
        self.assertIn("httpsTrigger", sketch)

    def test_no_key_is_written_anywhere_in_the_function(self):
        for path in (REPO / "functions").glob("*.py"):
            if path.name != "adventure_editor_v7.py":
                self.assertNotRegex(path.read_text(), r"sk-ant-[A-Za-z0-9]")


def setUpModule():
    # Firebase packages only the functions folder, so the editor's Python is
    # copied in beside it when it is published; do the same here.
    if HAVE:
        shutil.copy(REPO / "adventure_editor_v7.py", REPO / "functions")
        os.chdir(REPO / "functions")


def tearDownModule():
    os.chdir(REPO)


if __name__ == "__main__":
    unittest.main()
