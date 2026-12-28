"""The Player's room picture: the very picture the graphical disk gets."""
import base64
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import adventure_editor_v7 as ed  # noqa: E402

KOALA = bytes(range(256)) * 39 + bytes(17)          # 10001 bytes, varied rows


def game(scenes=None, scene_for_room_2=None):
    rooms = {"1": {"name": "HALL", "description": "A HALL.", "exits": [0, 2, 0, 0]},
             "2": {"name": "YARD", "description": "A YARD.", "exits": [1, 0, 0, 0]}}
    if scene_for_room_2:
        rooms["2"]["scene_id"] = scene_for_room_2
    return {"settings": {"title": "TINY", "startroom": 1, "maxscore": 50},
            "rooms": rooms, "objects": {}, "vocabulary": {}, "messages": {},
            "responses": [], "scenes": scenes or {}}


def scene(crop=None, koala=KOALA, name="Tower"):
    s = {"name": name, "koala_b64": base64.b64encode(koala).decode()}
    if crop is not None:
        s["crop_offset"] = crop
    return s


def png_rows(path):
    """The pixel rows of a PNG that write_png wrote (8-bit RGB, no filter)."""
    data = Path(path).read_bytes()
    pos, idat, width = 8, b"", None
    while pos < len(data):
        length, tag = struct.unpack(">I4s", data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + length]
        if tag == b"IHDR":
            width = struct.unpack(">I", body[:4])[0]
        elif tag == b"IDAT":
            idat += body
        pos += 12 + length
    raw, stride = zlib.decompress(idat), width * 3 + 1
    assert all(raw[i] == 0 for i in range(0, len(raw), stride))
    return [raw[i + 1:i + stride] for i in range(0, len(raw), stride)]


class TestPlayerPicture(unittest.TestCase):
    def test_a_room_with_no_scene_shows_its_placeholder(self):
        caption, rows = ed.player_picture(ed.GameEngine(game()))
        self.assertEqual(rows, ed.placeholder_room_rows(1))
        self.assertEqual(caption, "Room 1: placeholder (no scene attached)")

    def test_the_picture_is_320_by_96(self):
        _, rows = ed.player_picture(ed.GameEngine(game()))
        self.assertEqual(len(rows), 96)
        self.assertEqual({len(r) for r in rows}, {320 * 3})

    def test_the_picture_follows_the_player(self):
        e = ed.GameEngine(game({"T": scene()}, scene_for_room_2="T"))
        self.assertEqual(ed.player_picture(e)[1], ed.placeholder_room_rows(1))
        ed.player_turn(e, "S")
        caption, rows = ed.player_picture(e)
        self.assertEqual(caption, "Room 2: scene Tower")
        self.assertEqual(rows, ed.koala_room_rows(scene()["koala_b64"], 0))

    def test_a_scene_shows_its_own_visible_band(self):
        b64 = scene()["koala_b64"]
        seen = {}
        for crop in (0, 48, 104):
            e = ed.GameEngine(game({"T": scene(crop)}, scene_for_room_2="T"))
            ed.player_turn(e, "S")
            seen[crop] = ed.player_picture(e)[1]
            self.assertEqual(seen[crop], ed.koala_room_rows(b64, crop))
        self.assertNotEqual(seen[0], seen[104])

    def test_the_band_is_the_scenes_rows_doubled_sideways(self):
        rgb, w, _ = ed.decode_koala_to_rgb(KOALA)
        rows = ed.koala_room_rows(scene()["koala_b64"], 48)
        for y in (0, 40, 95):
            src = rgb[(48 + y) * w * 3:(48 + y + 1) * w * 3]
            doubled = b"".join(bytes(src[i:i + 3]) * 2 for i in range(0, len(src), 3))
            self.assertEqual(rows[y], doubled)

    def test_a_scene_that_wont_convert_shows_the_placeholder_and_says_why(self):
        e = ed.GameEngine(game({"T": scene(koala=b"too short")}, scene_for_room_2="T"))
        ed.player_turn(e, "S")
        caption, rows = ed.player_picture(e)
        self.assertEqual(rows, ed.placeholder_room_rows(2))
        self.assertTrue(caption.startswith(
            "Room 2: placeholder (its scene couldn't be converted: "), caption)

    def test_a_room_whose_scene_was_deleted_shows_the_placeholder(self):
        e = ed.GameEngine(game({}, scene_for_room_2="GONE"))
        ed.player_turn(e, "S")
        caption, rows = ed.player_picture(e)
        self.assertEqual(rows, ed.placeholder_room_rows(2))
        self.assertEqual(caption, "Room 2: placeholder (no scene attached)")

    def test_a_scene_with_no_name_is_called_by_its_id(self):
        e = ed.GameEngine(game({"T": scene(name="")}, scene_for_room_2="T"))
        ed.player_turn(e, "S")
        self.assertEqual(ed.player_picture(e)[0], "Room 2: scene T")

    def test_ppm_is_what_tk_reads(self):
        rows = ed.placeholder_room_rows(3)
        ppm = ed.rows_to_ppm(rows)
        self.assertTrue(ppm.startswith(b"P6\n320 96\n255\n"))
        self.assertEqual(ppm[len(b"P6\n320 96\n255\n"):], b"".join(rows))


class TestThePlayerShowsWhatShips(unittest.TestCase):
    """Each room's picture file in a graphical build is the Player's picture."""

    def check(self, g):
        conv = ed.Converter(g, crop_offset=ed.STORYTLLR_CROP_OFFSET)
        with tempfile.TemporaryDirectory() as tmp:
            made = conv.write_room_images(Path(tmp))
            self.assertEqual(len(made), len(g["rooms"]))
            for rid in g["rooms"]:
                e = ed.GameEngine(g)
                e.current_room = int(rid)
                self.assertEqual(
                    png_rows(Path(tmp) / f"room{int(rid):02d}_C64.png"),
                    ed.player_picture(e)[1], f"room {rid}")
        return conv, made

    def test_placeholders(self):
        _, made = self.check(game())
        self.assertEqual([how for _, how in made], ["placeholder"] * 2)

    def test_a_scene_and_its_band(self):
        _, made = self.check(game({"T": scene(104)}, scene_for_room_2="T"))
        self.assertEqual(made[1][1], "from scene T (rows 104-199)")

    def test_a_scene_that_wont_convert(self):
        conv, made = self.check(
            game({"T": scene(koala=b"too short")}, scene_for_room_2="T"))
        self.assertEqual(made[1][1], "placeholder")
        self.assertEqual(len(conv.warnings), 1)
        self.assertIn("The scene 'T' on room 2 couldn't be converted",
                      conv.warnings[0])
        self.assertIn("a placeholder image is used instead", conv.warnings[0])


if __name__ == "__main__":
    unittest.main()
