"""Stand-ins for Claude and for the daily count, for the AI option's tests."""
import copy
import json
import sys
from pathlib import Path
from types import SimpleNamespace

REPO = Path(__file__).resolve().parent.parent
# The repository root goes first: when the function is published a copy of
# the editor's Python sits in functions/, and the tests must use the real one.
for folder in (REPO / "functions", REPO):
    if str(folder) in sys.path:
        sys.path.remove(str(folder))
    sys.path.insert(0, str(folder))

import ai_sketch  # noqa: E402


def good():
    """A fresh copy of an answer that passes every check."""
    return copy.deepcopy(ai_sketch.EXAMPLE)


def answer(sketch, stop_reason="end_turn"):
    text = sketch if isinstance(sketch, str) else json.dumps(sketch)
    return SimpleNamespace(stop_reason=stop_reason, content=[
        SimpleNamespace(type="thinking", thinking=""),
        SimpleNamespace(type="text", text=text),
    ])


class FakeClaude:
    """Has the SDK's client.beta.messages.stream(...) and nothing else.

    Give it the answers to hand out in order; an exception in the list is
    raised instead. `requests` keeps what it was sent.
    """

    def __init__(self, *answers):
        self.answers = list(answers)
        self.requests = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(stream=self._stream))

    def _stream(self, **request):
        self.requests.append(request)
        reply = self.answers.pop(0)
        if isinstance(reply, Exception):
            raise reply
        if not hasattr(reply, "stop_reason"):
            reply = answer(reply)

        class Stream:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def get_final_message(self):
                return reply

        return Stream()


class Count:
    """Today's count, in memory."""

    def __init__(self, cap, used=0, broken=False):
        self.cap, self.used, self.broken = cap, used, broken

    def left(self):
        if self.broken:
            raise RuntimeError("no database")
        return max(self.cap - self.used, 0)

    def reserve(self):
        if self.broken:
            raise RuntimeError("no database")
        if self.used >= self.cap:
            return None
        self.used += 1
        return self.cap - self.used

    def release(self):
        self.used -= 1
