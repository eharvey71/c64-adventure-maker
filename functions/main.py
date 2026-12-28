"""The AI option's Cloud Function: the Firebase side of service.py.

One web address, `sketch`:
  GET  -> is the option on, and how many adventures are left today
  POST -> {"idea": "..."} in, a checked adventure out

The Anthropic API key is read from the secret ANTHROPIC_API_KEY (Google
Secret Manager), never from the code or the repository. Today's count
lives in Firestore, in ai_usage/<date>.
"""
import datetime
import json
import os

import anthropic
from firebase_admin import firestore, initialize_app
from firebase_functions import https_fn, options
from firebase_functions.params import SecretParam
from google.cloud import firestore as gcf

import ai_sketch
import service

initialize_app()

ANTHROPIC_API_KEY = SecretParam("ANTHROPIC_API_KEY")


class DailyCount:
    """How many adventures were asked for today (UTC), kept in Firestore."""

    def __init__(self, cap):
        self.cap = cap

    def _today(self):
        day = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
        db = firestore.client()
        return db, db.collection("ai_usage").document(day)

    @staticmethod
    def _used(snapshot):
        return int((snapshot.to_dict() or {}).get("count", 0)) if snapshot.exists else 0

    def left(self):
        _, ref = self._today()
        return max(self.cap - self._used(ref.get()), 0)

    def reserve(self):
        """Count one more; how many are left after it, or None if none were."""
        db, ref = self._today()

        @gcf.transactional
        def count_one(transaction):
            used = self._used(ref.get(transaction=transaction))
            if used >= self.cap:
                return None
            transaction.set(ref, {"count": used + 1})
            return self.cap - used - 1

        return count_one(db.transaction())

    def release(self):
        _, ref = self._today()
        ref.update({"count": gcf.Increment(-1)})


def log(**fields):
    print(json.dumps(fields, sort_keys=True), flush=True)


def generate(idea):
    key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if not key:
        raise service.Unavailable("the ANTHROPIC_API_KEY secret is empty")
    client = anthropic.Anthropic(api_key=key, timeout=240.0, max_retries=1)
    try:
        return ai_sketch.make_adventure(client, idea)
    except anthropic.AuthenticationError:
        raise service.Unavailable("the API key was refused")
    except anthropic.PermissionDeniedError:
        raise service.Unavailable("the API key may not use this model")
    except anthropic.RateLimitError:
        raise service.Unavailable("rate limited")
    except anthropic.BadRequestError as err:
        raise service.Unavailable("request refused: %s" % err.message)
    except anthropic.APIStatusError as err:
        raise service.Unavailable("API error %s" % err.status_code)
    except anthropic.APIConnectionError:
        raise service.Unavailable("could not connect")


@https_fn.on_request(
    region="us-central1",
    memory=options.MemoryOption.MB_512,
    cpu=1,
    # One visitor's adventure takes a minute or two; others must still be
    # able to ask whether the option is on meanwhile.
    concurrency=10,
    max_instances=2,
    timeout_sec=540,          # two requests to Claude at most, each up to 4 minutes
    secrets=[ANTHROPIC_API_KEY],
)
def sketch(req: https_fn.Request) -> https_fn.Response:
    status, headers, payload = service.handle(
        req.method,
        req.headers.get("Origin", ""),
        req.get_data(cache=False) if (req.content_length or 0) <= service.BODY_LIMIT
        else b"x" * (service.BODY_LIMIT + 1),
        DailyCount(service.DAILY_CAP),
        generate,
        log,
    )
    if payload is None:
        return https_fn.Response("", status=status, headers=headers)
    return https_fn.Response(json.dumps(payload), status=status, headers=headers,
                             mimetype="application/json")
