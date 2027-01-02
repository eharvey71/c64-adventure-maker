# Player Guide — game logic reference and testing

The Player tab runs your game inside the editor, using an engine that
faithfully mirrors the C64 behavior. Design, test, and iterate without
any export/compile cycle; build the disk when it plays right.

Everything here applies to both the desktop app and the
[web version](https://c64-adventure-maker.web.app): the web Player runs
the very same engine, so a game plays identically in both.

## Rooms, objects, movement

- Every room has an ID (1–20), name, description, and four exits
  (North/South/East/West). Exit `0` = no exit.
- Objects live in a start room. `TAKEABLE` objects can be picked up;
  `FIXED` objects (scenery, creatures, gates) cannot.
- What a player can call an object depends on where the game runs.
  Take an object with the ID `GREASE` and the name `TIN OF GREASE`:
  - **Player tab:** the ID or any word of the name (`GREASE`, `TIN`).
  - **Graphical disk:** the ID, the last word of the name, and every
    other word of the name that means only this object (`GREASE`, `TIN`).
    A word two objects share is left out (with a `GREAT LAMP` and a
    `CAN OF LAMP OIL`, `LAMP` means the lamp), as are joining words
    (`OF`, `THE`, `AND`) and words with anything but letters in them
    (`KEEPER'S`).
  - **Text disk:** the ID or its first letters (`GREASE`, `GRE`), and
    the other words of the name that mean only this object (`TIN`), by
    the same rule as the graphical disk. A word is also left out when a
    response's command or the vocabulary uses it, so those keep working
    as written. At most 60 such words fit in one game.

  So make the ID the word players are most likely to type.
- Players move with `N`/`S`/`E`/`W` (or synonyms you define), pick
  things up with `TAKE`, check `INVENTORY` (`I`), and `EXAMINE` things.

## Responses — the heart of your game

Each response is: **COMMAND : CONDITION : MESSAGE : ACTION**

```
EXAMINE GATE::THE GATE HAS A LARGE KEYHOLE.:
USE KEY GATE:HAS KEY:THE GATE CREAKS OPEN!:UNLOCK WEST 2 TO 6
HIT BEAST:HAS SWORD,AT 7:THE BEAST FALLS!:SET FLAG.BEAST_DEAD,REMOVE BEAST,SCORE 50
TALK WIZARD:AT 4::MSG WIZARD_GREETING
GIVE CHALICE WIZARD:HAS TREASURE,AT 4:HE THANKS YOU!:SCORE 150,WINXXX
```

Responses are checked top to bottom; the first match wins. Multiple
conditions (comma-separated) must ALL be true.

### Conditions

| Condition        | True when...                                  |
|------------------|-----------------------------------------------|
| `HAS OBJ`        | the player is carrying OBJ                    |
| `AT n`           | the player is in room n                       |
| `FLAG.NAME`      | the flag NAME has been set                    |
| `NOT FLAG.NAME`  | the flag NAME has not been set                |

### Actions (comma-separated, run in order)

| Action                       | Effect                                        |
|------------------------------|-----------------------------------------------|
| `SET FLAG.NAME`              | set a flag (remembered game state)            |
| `REMOVE OBJ`                 | remove an object from the game (e.g. a slain beast) |
| `SCORE n`                    | add n points                                  |
| `MSG KEY`                    | show a message from the Messages tab          |
| `UNLOCK <DIR> <FROM> TO <TO>`| open a new exit (e.g. `UNLOCK WEST 2 TO 6`)   |
| `MOVE TO n`                  | teleport the player to room n                 |
| `WINXXX`                     | win the game (with play-again prompt)         |

## Debug mode

Player tab → **Debug** shows, for every command you type:

- `PARSED:` how your input was split into verb and object
- `MATCHED:` which response rule fired (or none)
- `[ACTION]` each state change (score, flags, unlocks)
- `MOVED to room n` for navigation

If a command misbehaves: turn on Debug, type it again, and check —
did it parse the way you expected? Did the right rule match? Which
condition failed?

Common cases:
- **"I DON'T UNDERSTAND THAT."** — no response matches; check spelling
  and that the object is defined
- **"YOU CAN'T GO THAT WAY."** — that exit is 0 (or not yet UNLOCKed)
- **Right rule, wrong branch** — check condition order; the first
  matching response wins

## Testing vs. the real C64

The Player tab and the built `.d64` play the same game, with small
differences to know about:

- The Player tab shows the current room's picture above the text, as
  the C64 does. It is the exact picture the graphical disk gets: the
  scene's visible band, or the placeholder for a room with no scene. The
  text below it is in the editor's own font and layout, not the C64's.
- On the C64 (StoryTllr engine), score points always add up; the
  "Max Score" setting is ignored there.
- Commands with two objects (like `USE KEY GATE`) additionally require
  the second object to be present in the room on the C64 — usually
  exactly what you want.

The export step lists anything in your game that needs attention, in
plain language, before building.
