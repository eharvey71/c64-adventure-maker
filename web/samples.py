"""Lay the sample adventures out for the web version.

    python3 web/samples.py examples/index.json web/dist/games

Copies each sample to <out>/<id>.json and writes <out>/index.json: the list
the front page shows, with each game's size counted from the game itself.
"""
import json
import re
import sys
from pathlib import Path


def lay_out(index_path, out_dir):
    index_path, out_dir = Path(index_path), Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    listing = []
    for entry in json.loads(index_path.read_text()):
        if not re.fullmatch(r"[a-z0-9_]+", entry["id"]):
            raise ValueError(f"sample id {entry['id']!r}: use a-z, 0-9 and _")
        game = json.loads((index_path.parent / entry["file"]).read_text())
        (out_dir / f"{entry['id']}.json").write_text(json.dumps(game))
        listing.append({
            "id": entry["id"],
            "title": entry["title"],
            "blurb": entry["blurb"],
            "rooms": len(game.get("rooms", {})),
            "objects": len(game.get("objects", {})),
        })
    (out_dir / "index.json").write_text(json.dumps(listing, indent=1))
    return listing


if __name__ == "__main__":
    for item in lay_out(sys.argv[1], sys.argv[2]):
        print(f"  sample {item['id']}: {item['rooms']} rooms, {item['objects']} objects")
