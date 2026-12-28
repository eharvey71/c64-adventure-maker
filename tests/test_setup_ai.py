"""tools/setup_ai.sh, the owner's one-time setup for the AI option.

It runs against Google's `gcloud`, which the tests replace with a script
that records what it was asked and answers from a small table. That shows
the order of the steps, that the API key only ever travels on standard
input to Secret Manager, and what happens when a step fails.
"""
import os
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "tools" / "setup_ai.sh"
KEY = "sk-ant-api03-NOT-A-REAL-KEY"

# A stand-in gcloud. Every call is appended to $LOG; anything piped in is
# written to $STDIN_LOG. $FAIL holds the calls that should fail, as
# substrings separated by "|".
GCLOUD = r'''#!/bin/sh
line="$*"
echo "$line" >> "$LOG"
OLD_IFS=$IFS; IFS='|'
for part in $FAIL; do
    case "$line" in *"$part"*) exit 1 ;; esac
done
IFS=$OLD_IFS
case "$line" in
    "projects describe"*"projectNumber"*) echo 512017017633 ;;
    "billing projects describe"*) echo "${BILLING:-True}" ;;
    "iam service-accounts list"*) printf '%s\n' deploy@x.iam.gserviceaccount.com idle@x.iam.gserviceaccount.com ;;
    "iam service-accounts keys list --iam-account=deploy@"*) echo keys/abc ;;
    "secrets versions add"*) cat >> "$STDIN_LOG" ;;
esac
exit 0
'''


@unittest.skipUnless(shutil.which("sh"), "needs a POSIX shell")
class TestSetup(unittest.TestCase):
    def run_it(self, typed=KEY + "\n", fail="", billing="True"):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        gcloud = Path(self.tmp) / "gcloud"
        gcloud.write_text(GCLOUD)
        gcloud.chmod(gcloud.stat().st_mode | stat.S_IEXEC)
        env = dict(os.environ, PATH=self.tmp + os.pathsep + os.environ["PATH"],
                   LOG=str(Path(self.tmp) / "log"), STDIN_LOG=str(Path(self.tmp) / "stdin"),
                   FAIL=fail, BILLING=billing)
        done = subprocess.run(["sh", str(SCRIPT)], input=typed, env=env,
                              capture_output=True, text=True, timeout=60)
        log = Path(self.tmp) / "log"
        self.calls = log.read_text().splitlines() if log.exists() else []
        stdin = Path(self.tmp) / "stdin"
        self.piped = stdin.read_text() if stdin.exists() else ""
        return done

    def called(self, text):
        return [c for c in self.calls if text in c]

    def test_a_clean_run_does_every_step_and_says_so(self):
        # no key stored yet
        done = self.run_it(fail="versions describe")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("All done", done.stdout)
        self.assertNotIn("FAILED", done.stdout)
        for api in ("cloudfunctions", "run", "secretmanager", "firestore", "cloudbuild"):
            self.assertTrue(self.called("services enable %s.googleapis.com" % api), api)
        self.assertTrue(self.called("secrets versions add ANTHROPIC_API_KEY --data-file=-"))

    def test_the_key_goes_only_to_secret_manager_on_standard_input(self):
        done = self.run_it(fail="versions describe")
        self.assertEqual(self.piped, KEY)
        self.assertNotIn(KEY, "\n".join(self.calls))       # never a command-line argument
        self.assertNotIn(KEY, done.stdout + done.stderr)   # never shown

    def test_spaces_and_line_ends_around_a_pasted_key_are_dropped(self):
        self.run_it(typed="  " + KEY + " \r\n", fail="versions describe")
        self.assertEqual(self.piped, KEY)

    def test_something_that_is_not_a_key_is_not_stored(self):
        done = self.run_it(typed="hunter2\n", fail="versions describe")
        self.assertEqual(done.returncode, 1)
        self.assertIn("doesn't look like an Anthropic key", done.stdout)
        self.assertEqual(self.called("versions add"), [])
        self.assertNotIn("hunter2", done.stdout + done.stderr)

    def test_a_key_already_stored_is_kept_unless_told_otherwise(self):
        done = self.run_it(typed="\n")
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertIn("kept the key that was already stored", done.stdout)
        self.assertEqual(self.called("versions add"), [])

    def test_a_stored_key_can_be_replaced(self):
        self.run_it(typed="y\n" + KEY + "\n")
        self.assertEqual(self.piped, KEY)

    def test_without_the_paid_plan_it_stops_before_changing_anything(self):
        done = self.run_it(billing="False")
        self.assertEqual(done.returncode, 1)
        self.assertIn("not on the Blaze plan", done.stdout)
        self.assertEqual(self.called("services enable"), [])
        self.assertEqual(self.called("secrets"), [])

    def test_only_the_account_with_a_downloaded_key_may_publish(self):
        self.run_it(fail="versions describe")
        grants = self.called("projects add-iam-policy-binding")
        deploy = [g for g in grants if "serviceAccount:deploy@" in g]
        self.assertEqual(len(deploy), 9)
        for role in ("cloudfunctions.admin", "run.admin", "iam.serviceAccountUser",
                     "secretmanager.admin"):
            self.assertTrue([g for g in deploy if "roles/" + role in g], role)
        self.assertEqual([g for g in grants if "idle@" in g], [])
        self.assertEqual([g for g in grants if "roles/owner" in g], [])

    def test_the_function_may_read_the_key_and_the_counter(self):
        self.run_it(fail="versions describe")
        runtime = "serviceAccount:512017017633-compute@developer.gserviceaccount.com"
        self.assertTrue([c for c in self.called("secrets add-iam-policy-binding")
                         if runtime in c and "secretAccessor" in c])
        self.assertTrue([c for c in self.called("roles/datastore.user") if runtime in c])

    def test_a_failed_step_is_named_and_the_rest_still_run(self):
        done = self.run_it(fail="versions describe|enable run.googleapis.com")
        self.assertEqual(done.returncode, 1)
        self.assertIn("FAILED  run could not be turned on", done.stdout)
        self.assertIn("Some steps failed", done.stdout)
        self.assertTrue(self.called("versions add"))       # later steps were still tried

    def test_the_database_is_only_created_when_missing(self):
        self.run_it(fail="versions describe")
        self.assertEqual(self.called("firestore databases create"), [])
        self.run_it(fail="versions describe|databases describe")
        self.assertTrue(self.called("firestore databases create --location=nam5"))


if __name__ == "__main__":
    unittest.main()
