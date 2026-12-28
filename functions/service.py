"""The AI option's web address: who may ask, how often, and what comes back.

Plain Python, so it can be tested without Firebase. `handle` is given the
request's parts, something that counts today's use (`usage`), and the
function that makes an adventure (`generate`); main.py supplies the real
ones.

The site's visitors spend the owner's money here, so every request for an
adventure is counted against DAILY_CAP before Claude is asked, and the
count is what stops a runaway bill.
"""
import json

from ai_sketch import IDEA_LIMIT, SketchError

DAILY_CAP = 30
BODY_LIMIT = 4000

# Browsers only. This keeps other sites from using the page's visitors to
# spend the cap; it does not stop a script, which the cap itself does.
ALLOWED_ORIGINS = (
    "https://c64-adventure-maker.web.app",
    "https://c64-adventure-maker.firebaseapp.com",
)

SAID = {
    "used_up": "Today's AI adventures are all used up. Come back tomorrow, "
               "or open one of the samples.",
    "too_long": "Keep your idea under %d characters." % IDEA_LIMIT,
    "bad_request": "That request wasn't understood.",
    "not_allowed": "This only works from the C64 Adventure Maker site.",
    "declined": "The AI declined that idea. Try a different one.",
    "failed_checks": "The AI's adventure didn't pass its checks this time. "
                     "Try again.",
    "no_answer": "The AI didn't finish its answer this time. Try again.",
    "unavailable": "The AI can't be reached right now. Try again in a few "
                   "minutes.",
}
STATUS = {"used_up": 429, "too_long": 400, "bad_request": 400,
          "not_allowed": 403, "declined": 422, "failed_checks": 502,
          "no_answer": 502, "unavailable": 503}


class Unavailable(Exception):
    """Claude could not be asked at all, so nothing was spent."""


def cors(origin):
    if origin not in ALLOWED_ORIGINS:
        return {"Vary": "Origin"}
    return {
        "Access-Control-Allow-Origin": origin,
        "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
        "Access-Control-Allow-Headers": "Content-Type",
        "Access-Control-Max-Age": "3600",
        "Vary": "Origin",
    }


def sorry(reason, headers, **more):
    payload = {"error": reason, "message": SAID[reason]}
    payload.update(more)
    return STATUS[reason], headers, payload


def handle(method, origin, body, usage, generate, log=lambda **_: None):
    """(status, headers, payload) for one request. payload None means no body."""
    headers = cors(origin)

    if method == "OPTIONS":
        return 204, headers, None

    if method == "GET":
        # what the front page asks first: is it on, and is any left today?
        try:
            return 200, headers, {"available": True, "left": usage.left(),
                                  "cap": DAILY_CAP}
        except Exception as err:
            log(event="status_failed", error=type(err).__name__)
            return 200, headers, {"available": False}

    if method != "POST":
        return 405, headers, {"error": "bad_request", "message": SAID["bad_request"]}
    if origin not in ALLOWED_ORIGINS:
        return sorry("not_allowed", headers)
    if len(body or b"") > BODY_LIMIT:
        return sorry("too_long", headers)
    try:
        idea = json.loads((body or b"{}").decode("utf-8")).get("idea", "")
    except (ValueError, AttributeError):
        return sorry("bad_request", headers)
    if not isinstance(idea, str):
        return sorry("bad_request", headers)
    idea = " ".join(idea.split())
    if len(idea) > IDEA_LIMIT:
        return sorry("too_long", headers)

    try:
        left = usage.reserve()
    except Exception as err:
        log(event="count_failed", error=type(err).__name__)
        return sorry("unavailable", headers)
    if left is None:
        log(event="used_up")
        return sorry("used_up", headers, left=0)

    try:
        made = generate(idea)
    except SketchError as err:
        # Claude was asked and answered, so it was paid for: the count stays
        log(event="no_adventure", reason=err.reason, detail=err.detail)
        return sorry(err.reason, headers, left=left)
    except Unavailable as err:
        log(event="unavailable", detail=str(err))
        try:
            usage.release()
            left += 1
        except Exception:
            pass
        return sorry("unavailable", headers, left=left)

    game = made["game"]
    log(event="adventure", attempts=made["attempts"], rooms=len(game["rooms"]),
        objects=len(game["objects"]), responses=len(game["responses"]),
        notes=len(made["notes"]), idea_length=len(idea), left=left)
    return 200, headers, {"game": game, "walkthrough": made["walkthrough"],
                          "notes": made["notes"], "left": left}
