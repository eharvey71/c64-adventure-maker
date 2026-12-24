"""map_layout and map_links: where the Map puts rooms and what it joins."""
import json
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
import adventure_editor_v7 as ed  # noqa: E402

GAP_X = ed.MAP_BOX_W + 90
GAP_Y = ed.MAP_BOX_H + 80


def game(rooms, start=1):
    """rooms: {id: [n, s, e, w]}"""
    return {"settings": {"startroom": start},
            "rooms": {str(k): {"name": f"R{k}", "exits": v} for k, v in rooms.items()}}


class TestMapLayout(unittest.TestCase):
    def test_no_rooms_no_positions(self):
        self.assertEqual(ed.map_layout(game({})), {})

    def test_a_lone_room_sits_at_the_origin(self):
        self.assertEqual(ed.map_layout(game({1: [0, 0, 0, 0]})), {"1": (80, 80)})

    def test_rooms_go_in_the_direction_of_their_exit(self):
        # 2 is north of 1, 3 south, 4 east, 5 west
        pos = ed.map_layout(game({1: [2, 3, 4, 5], 2: [0, 1, 0, 0], 3: [1, 0, 0, 0],
                                  4: [0, 0, 0, 1], 5: [0, 0, 1, 0]}))
        x, y = pos["1"]
        self.assertEqual(pos["2"], (x, y - GAP_Y))
        self.assertEqual(pos["3"], (x, y + GAP_Y))
        self.assertEqual(pos["4"], (x + GAP_X, y))
        self.assertEqual(pos["5"], (x - GAP_X, y))
        self.assertEqual(min(p[0] for p in pos.values()), 80)
        self.assertEqual(min(p[1] for p in pos.values()), 80)

    def test_a_taken_cell_nudges_the_room_right(self):
        # both 1's north and east exits want... 2 north of 1; 3 is "north" of 1 too via 4
        pos = ed.map_layout(game({1: [2, 0, 4, 0], 2: [0, 0, 0, 0],
                                  4: [3, 0, 0, 0], 3: [0, 0, 0, 2]}))
        self.assertEqual(len(set(pos.values())), 4)

    def test_no_two_rooms_ever_share_a_cell(self):
        g = json.loads((REPO / "example_castle.json").read_text())
        pos = ed.map_layout(g)
        self.assertEqual(set(pos), set(g["rooms"]))
        self.assertEqual(len(set(pos.values())), len(pos))

    def test_unreachable_rooms_line_up_on_the_right(self):
        pos = ed.map_layout(game({1: [0, 0, 2, 0], 2: [0, 0, 0, 1],
                                  8: [0, 0, 0, 0], 9: [0, 0, 0, 0]}))
        self.assertEqual(pos["8"], (80 + 2 * GAP_X, 80))
        self.assertEqual(pos["9"], (80 + 3 * GAP_X, 80 + GAP_Y))

    def test_a_start_room_that_doesnt_exist_falls_back_to_the_lowest(self):
        pos = ed.map_layout(game({3: [0, 0, 0, 0], 2: [0, 0, 3, 0]}, start=99))
        self.assertEqual(pos["2"], (80, 80))


class TestMapLinks(unittest.TestCase):
    def test_a_two_way_link_is_listed_once(self):
        links = ed.map_links(game({1: [0, 2, 0, 0], 2: [1, 0, 0, 0]}))
        self.assertEqual(links, [("1", 1, "2", True)])

    def test_a_one_way_link_is_an_arrow(self):
        links = ed.map_links(game({1: [0, 2, 0, 0], 2: [0, 0, 0, 0]}))
        self.assertEqual(links, [("1", 1, "2", False)])

    def test_an_exit_to_a_room_that_doesnt_exist_is_left_out(self):
        self.assertEqual(ed.map_links(game({1: [0, 7, 0, 0]})), [])

    def test_a_bent_link_is_two_arrows(self):
        # south from 1 reaches 2, but 2 comes back by going east
        links = ed.map_links(game({1: [0, 2, 0, 0], 2: [0, 0, 1, 0]}))
        self.assertEqual(links, [("1", 1, "2", False), ("2", 2, "1", False)])


if __name__ == "__main__":
    unittest.main()
