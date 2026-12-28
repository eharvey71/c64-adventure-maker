"""What the AI option's function answers, for the browser test.

Prints the JSON the function returns for a made adventure, produced by the
function's own code with Claude replaced by a stand-in. `noted` adds a
room nobody can reach, which comes back as a note.

  python3 web/ai_reply.py [noted]
"""
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tests"))

from ai_fakes import Count, FakeClaude, good  # noqa: E402
import ai_sketch  # noqa: E402
import service  # noqa: E402

sketch = good()
if sys.argv[1:] == ["noted"]:
    sketch["rooms"].append({"id": 8, "name": "ISLAND", "description": "ALONE.",
                            "north": 0, "south": 0, "east": 0, "west": 0})
status, _, said = service.handle(
    "POST", service.ALLOWED_ORIGINS[0], json.dumps({"idea": "x"}).encode(),
    Count(30, used=3), lambda idea: ai_sketch.make_adventure(FakeClaude(sketch), idea))
assert status == 200, said
print(json.dumps(said))
