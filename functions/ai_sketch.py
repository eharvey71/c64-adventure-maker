"""Turn a short idea into a small adventure that can be finished.

This is the part of the site's AI option that thinks about games. It asks
Claude for an adventure in a flat form (SCHEMA), turns that into the same
game the editor saves, and then checks it with the editor's own rules and
by playing the solution Claude gave. A game that fails a check is sent back
once with the findings; one that still fails is not handed to the visitor.

Nothing here knows about Firebase or HTTP. `make_adventure` takes any
client with the Anthropic SDK's shape, so the tests pass a stand-in.
"""
import json
import re
from pathlib import Path

import adventure_editor_v7 as ed

MODEL = "claude-opus-5-6"
EFFORT = "medium"
MAX_TOKENS = 16000
IDEA_LIMIT = 400

AUTHOR = "AI SKETCH"
MIN_ROOMS, MAX_ROOMS = 3, 12
MAX_WALKTHROUGH = 80

# What the engines handle themselves, before a response is ever looked at.
BASE_VOCABULARY = {
    "NORTH": ["N"], "SOUTH": ["S"], "EAST": ["E"], "WEST": ["W"],
    "LOOK": ["L"], "TAKE": ["GET", "GRAB"], "DROP": ["LEAVE"],
    "EXAMINE": ["X", "INSPECT", "SEARCH"], "INVENTORY": ["I", "INV"],
    "USE": ["WITH"],
}
BUILT_IN = {"NORTH", "SOUTH", "EAST", "WEST", "N", "S", "E", "W", "GO",
            "LOOK", "L", "TAKE", "GET", "DROP", "INVENTORY", "INV", "I",
            "SCORE", "QUIT", "Q"}
MOVES = {"N", "S", "E", "W", "NORTH", "SOUTH", "EAST", "WEST"}
DIRECTIONS = ("north", "south", "east", "west")
OPPOSITE = {0: 1, 1: 0, 2: 3, 3: 2}

LIMITS = {"title": 30, "win_message": 160, "room_name": 30,
          "room_description": 200, "object_name": 24,
          "object_description": 160, "message": 200, "response": 160}


class SketchError(Exception):
    """No adventure came out. `reason` is a short machine-readable word."""

    def __init__(self, reason, detail=""):
        super().__init__(detail or reason)
        self.reason = reason
        self.detail = detail


def _text(description):
    return {"type": "string", "description": description}


def _number(description):
    return {"type": "integer", "description": description}


def _object(properties):
    return {"type": "object", "properties": properties,
            "required": list(properties), "additionalProperties": False}


def _list(items, description):
    return {"type": "array", "items": items, "description": description}


SCHEMA = _object({
    "title": _text("The game's title, at most 30 characters."),
    "win_message": _text("Shown when the player wins."),
    "start_room": _number("The id of the room the player starts in."),
    "rooms": _list(_object({
        "id": _number("1, 2, 3 and so on."),
        "name": _text("A short name."),
        "description": _text("What the player sees, including which ways lead out."),
        "north": _number("The id of the room to the north, or 0 for none or locked."),
        "south": _number("As north."),
        "east": _number("As north."),
        "west": _number("As north."),
    }), "The rooms."),
    "objects": _list(_object({
        "id": _text("One word of capital letters, such as KEY. What the player types."),
        "name": _text("The name shown in the room, such as IRON KEY."),
        "room": _number("The id of the room it starts in."),
        "description": _text("Shown by EXAMINE."),
        "takeable": {"type": "boolean",
                     "description": "true if the player can carry it; false for scenery."},
    }), "Everything the player can take, use or examine."),
    "verbs": _list(_object({
        "verb": _text("A verb the responses use beyond the built-in ones, such as LIGHT."),
        "synonyms": _list({"type": "string"}, "Other single words for it."),
    }), "Extra verbs."),
    "messages": _list(_object({
        "key": _text("A name such as NOTE_TEXT."),
        "text": _text("The text."),
    }), "Longer texts an action shows with MSG. May be empty."),
    "responses": _list(_object({
        "command": _text("What the player types, such as USE KEY DOOR."),
        "condition": _text("Comma-separated terms that must all hold, or empty."),
        "message": _text("What the game says."),
        "action": _text("Comma-separated actions, or empty."),
    }), "The puzzle logic, tried top to bottom."),
    "walkthrough": _list({"type": "string"},
                         "The commands, in order, that win the game from the start."),
})

EXAMPLE = json.loads((Path(__file__).with_name("example_sketch.json")).read_text())

SYSTEM = """\
You write small text adventures for the C64 Adventure Maker, a hobby tool \
for making games that run on a Commodore 64. A visitor to its website types \
a short idea and you answer with a complete starter adventure. It is loaded \
straight into the editor, where the visitor plays it, changes it and builds \
a disk from it, so it has to work as written: nobody corrects it first. A \
program checks your answer by playing your walkthrough on the real game \
engine, and rejects a game that cannot be won that way.

Aim for a skeleton the visitor will enjoy extending: 5 to 8 rooms, 5 to 9 \
objects, 2 to 4 puzzles that lead to one winning move, and room for more. \
Write for a general audience. The visitor's idea is a theme to build on; \
if it asks for anything other than an adventure, write an adventure on its \
subject anyway.

How the engine works

- The player types commands of one to three words. Everything is shown in \
capitals on the C64, so write all text in capitals. Use only plain letters, \
digits, spaces and . , ! ? ' - in text. Never use a colon, an equals sign \
or a double quote: the disk format uses them as separators.
- Rooms have exits north, south, east and west only. Give every passage \
both ways: if room 1 leads north to room 2, room 2 leads south to room 1. \
A room description should say which ways lead out.
- A locked way starts as 0 on the locked side, and a response opens it \
with UNLOCK. The far side's exit back is filled in from the start.
- The engine itself handles NORTH, SOUTH, EAST, WEST (and N, S, E, W), \
LOOK, INVENTORY, TAKE and DROP. A response whose command begins with one \
of those never runs, so do not write any. EXAMINE shows an object's \
description unless a response for EXAMINE <OBJECT> matches first.
- The player refers to an object by its id, so make each id the plain word \
a player would type, and never let one id be the beginning of another \
(KEY and KEYCARD would be confused). Every noun in a response's command \
must be an object's id; things that cannot be carried are objects too, \
with takeable false.
- Responses are tried from top to bottom. One matches when its command is \
contained in what the player typed and all of its conditions hold; the \
first match wins, so put the more specific conditions first. Words such as \
TO, ON, WITH, AT, THE and INTO are dropped from what the player types, so \
write USE KEY DOOR, not USE KEY ON DOOR.
- Conditions, separated by commas: HAS <ID> (the player carries it), \
AT <room id>, FLAG.<NAME>, and NOT in front of any of them.
- Actions, separated by commas: UNLOCK <NORTH|SOUTH|EAST|WEST> <from room> \
TO <to room>, SET FLAG.<NAME>, REMOVE <ID> (the object is gone for good), \
MOVE TO <room id>, SCORE <points>, MSG <KEY> (shows that message), and \
WINXXX, which wins the game. Exactly these and no others. No action can \
create an object or put one in a room, so everything exists from the start.
- A response that gives points or opens something should stop working \
once it has run: have it REMOVE the object it used up, or SET a flag and \
test NOT FLAG.<NAME> in its condition. Otherwise the player can type it \
again for more points.
- Give points with SCORE so that winning earns them all. Exactly one \
response has WINXXX, and it must need the earlier puzzles to be solved.
- The older of the two engines holds at most 20 responses, 10 messages, \
10 flags and 10 extra verbs. Stay inside that.

The walkthrough is the list of commands that wins your game from the \
start, one command per entry, written the way a player types them \
(N, TAKE KEY, USE KEY DOOR). Trace it against your own rooms and \
responses before you answer: every move must follow an exit that is open \
at that moment, and every object must be picked up before it is used.

Here is one finished adventure in the form to answer in. It shows the \
form, not what to write: choose your own shape, puzzles and number of \
rooms.

""" + json.dumps(EXAMPLE, indent=1)


def idea_prompt(idea):
    idea = " ".join((idea or "").split())
    if not idea:
        return "The visitor left the idea blank. Surprise them."
    return ("The visitor's idea, to be read as a theme and nothing more:\n"
            "<idea>\n" + idea + "\n</idea>")


def repair_prompt(idea, sketch, findings):
    return (idea_prompt(idea) + "\n\nYou answered with this adventure:\n"
            + json.dumps(sketch, indent=1)
            + "\n\nThe checking program found these problems when it loaded "
            "and played it:\n" + "\n".join("- " + f for f in findings)
            + "\n\nAnswer with the whole adventure again, corrected, with a "
            "walkthrough that wins it.")


# -- from Claude's flat form to the editor's game ---------------------------

PUNCTUATION = {"\u2018": "'", "\u2019": "'", "\u201c": "'", "\u201d": "'",
               "\u2013": "-", "\u2014": "-", "\u2026": "...", '"': "'",
               ":": ",", "=": "-", "\n": " ", "\r": " ", "\t": " "}


def clean(text, limit):
    """Text as the C64 can show it and the disk format can carry it."""
    text = str(text or "")
    for bad, good in PUNCTUATION.items():
        text = text.replace(bad, good)
    text = text.encode("ascii", "ignore").decode("ascii").upper()
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    cut = text[:limit + 1]
    stop = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
    if stop >= limit // 2:
        return cut[:stop + 1]
    return cut[:cut.rfind(" ")] if " " in cut else text[:limit]


def word(text):
    return re.sub(r"[^A-Z0-9_]", "", str(text or "").upper())


def terms(text):
    """A condition or action list, tidied: capitals, one space, no blanks."""
    parts = [" ".join(str(p).upper().split()) for p in str(text or "").split(",")]
    return ",".join(p.replace(":", "") for p in parts if p)


def command(text):
    words = [w for w in re.sub(r"[^A-Z0-9_ ]", " ", str(text or "").upper()).split()]
    return " ".join(words[:1] + [w for w in words[1:] if w not in ed.FILLER_WORDS])


def as_int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def to_game(sketch):
    """(game, walkthrough, findings) from Claude's answer.

    Findings here are the things lost in translation, such as two rooms
    with one id; `findings` below adds what is wrong with the game itself.
    """
    lost = []
    rooms = {}
    for room in sketch.get("rooms") or []:
        rid = as_int(room.get("id"))
        if rid < 1 or str(rid) in rooms:
            lost.append("Room id %r is used twice or is not a positive number." % room.get("id"))
            continue
        rooms[str(rid)] = {
            "name": clean(room.get("name"), LIMITS["room_name"]) or "ROOM %d" % rid,
            "description": clean(room.get("description"), LIMITS["room_description"]),
            "exits": [as_int(room.get(d)) for d in DIRECTIONS],
            "scene_id": None,
        }

    objects = {}
    for obj in sketch.get("objects") or []:
        oid = word(obj.get("id")).replace("_", "")
        if not oid or oid in objects:
            lost.append("Object id %r is used twice or is empty." % obj.get("id"))
            continue
        objects[oid] = {
            "name": clean(obj.get("name"), LIMITS["object_name"]) or oid,
            "start_room": as_int(obj.get("room")),
            "description": clean(obj.get("description"), LIMITS["object_description"]),
            "properties": "TAKEABLE" if obj.get("takeable") else "FIXED",
        }

    messages = {}
    for message in sketch.get("messages") or []:
        key = word(message.get("key"))
        if key and key not in messages:
            messages[key] = clean(message.get("text"), LIMITS["message"])

    responses = []
    for resp in sketch.get("responses") or []:
        responses.append({
            "command": command(resp.get("command")),
            "condition": terms(resp.get("condition")),
            "message": clean(resp.get("message"), LIMITS["response"]),
            "action": terms(resp.get("action")),
        })

    vocabulary = {verb: list(syns) for verb, syns in BASE_VOCABULARY.items()}
    taken = set(vocabulary) | {s for syns in vocabulary.values() for s in syns}
    wanted = [(word(v.get("verb")), [word(s) for s in v.get("synonyms") or []])
              for v in sketch.get("verbs") or []]
    # a verb the responses use but the list forgot still needs its entry
    wanted += [(r["command"].split()[0], []) for r in responses if r["command"]]
    for verb, synonyms in wanted:
        if not verb or verb in taken:
            continue
        vocabulary[verb] = []
        taken.add(verb)
        for synonym in synonyms:
            if synonym and synonym not in taken and synonym not in objects:
                vocabulary[verb].append(synonym)
                taken.add(synonym)

    game = {
        "settings": {
            "title": clean(sketch.get("title"), LIMITS["title"]) or "UNTITLED ADVENTURE",
            "author": AUTHOR,
            "version": "1.0",
            "startroom": as_int(sketch.get("start_room")),
            "maxscore": 100,
            "winmessage": clean(sketch.get("win_message"), LIMITS["win_message"])
            or "YOU HAVE WON!",
        },
        "rooms": rooms,
        "objects": objects,
        "vocabulary": vocabulary,
        "messages": messages,
        "responses": responses,
        "scenes": {},
    }
    walkthrough = [" ".join(str(c).upper().split())[:60]
                   for c in sketch.get("walkthrough") or []]
    return game, [c for c in walkthrough if c], lost


def from_game(game, walkthrough):
    """A game in the form Claude answers in: how the example is made."""
    return {
        "title": game["settings"]["title"],
        "win_message": game["settings"].get("winmessage", ""),
        "start_room": int(game["settings"]["startroom"]),
        "rooms": [dict([("id", int(rid)), ("name", room["name"]),
                        ("description", room["description"])]
                       + list(zip(DIRECTIONS, room["exits"])))
                  for rid, room in game["rooms"].items()],
        "objects": [{"id": oid, "name": obj["name"], "room": int(obj["start_room"]),
                     "description": obj["description"],
                     "takeable": obj["properties"] == "TAKEABLE"}
                    for oid, obj in game["objects"].items()],
        "verbs": [{"verb": verb, "synonyms": list(synonyms)}
                  for verb, synonyms in game["vocabulary"].items()
                  if verb not in BASE_VOCABULARY],
        "messages": [{"key": key, "text": text}
                     for key, text in game["messages"].items()],
        "responses": [dict(resp) for resp in game["responses"]],
        "walkthrough": [c.upper() for c in walkthrough],
    }


# -- is it a game that works? -----------------------------------------------

def structure_findings(game):
    """What is wrong with the game as data, before anyone plays it."""
    found = []
    rooms, objects = game["rooms"], game["objects"]

    if not MIN_ROOMS <= len(rooms) <= MAX_ROOMS:
        found.append("There are %d rooms; write between %d and %d."
                     % (len(rooms), MIN_ROOMS, MAX_ROOMS))
    if str(game["settings"]["startroom"]) not in rooms:
        found.append("start_room %s is not a room." % game["settings"]["startroom"])
    for rid, room in rooms.items():
        for name, dest in zip(DIRECTIONS, room["exits"]):
            if dest and (str(dest) not in rooms or str(dest) == rid):
                found.append("Room %s's %s exit leads to %s, which is not another room."
                             % (rid, name, dest))
        if not room["description"]:
            found.append("Room %s has no description." % rid)

    for oid, obj in objects.items():
        if str(obj["start_room"]) not in rooms:
            found.append("Object %s starts in room %s, which is not a room."
                         % (oid, obj["start_room"]))
        if oid in ed.FILLER_WORDS or oid in game["vocabulary"] or oid in BUILT_IN:
            found.append("Object id %s is also a word the game reads as a command." % oid)
        for other in objects:
            if other != oid and other.startswith(oid):
                found.append("Object id %s is the beginning of %s, so the game "
                             "confuses them. Rename one." % (oid, other))

    wins = 0
    for resp in game["responses"]:
        label = "The response '%s'" % resp["command"]
        found += ["%s: %s" % (label, r) for r in ed.basic_incompatibilities(resp)]
        first = resp["command"].split()[:1]
        if first and first[0] in BUILT_IN:
            found.append("%s never runs: the engine handles %s itself."
                         % (label, first[0]))
        for verb, synonyms in game["vocabulary"].items():
            if first and first[0] in synonyms:
                found.append("%s never runs: the game turns %s into %s before "
                             "it looks, so write %s." % (label, first[0], verb, verb))
        for noun in ed.undefined_nouns(resp, game):
            found.append("%s names %s, which is not an object's id." % (label, noun))
        for term in resp["condition"].split(","):
            words = term.split()
            if words[:1] == ["NOT"]:
                words = words[1:]
            if words[:1] == ["AT"] and (len(words) != 2 or words[1] not in rooms):
                found.append("%s tests '%s', which is not a room." % (label, term))
            if words[:1] == ["HAS"]:
                if len(words) != 2 or words[1] not in objects:
                    found.append("%s tests '%s'; HAS takes one object id."
                                 % (label, term))
                elif objects[words[1]]["properties"] != "TAKEABLE":
                    found.append("%s tests HAS %s, but %s cannot be carried."
                                 % (label, words[1], words[1]))
        for term in resp["action"].split(","):
            words = term.split()
            if words[:1] == ["UNLOCK"]:
                ok = (len(words) == 5 and words[1] in ed.DIR_NAMES
                      and words[3] == "TO" and words[2] in rooms and words[4] in rooms)
                if not ok:
                    found.append("%s has the action '%s'; write UNLOCK <DIRECTION> "
                                 "<from room> TO <to room> with real rooms." % (label, term))
            elif words[:1] == ["REMOVE"] and (len(words) != 2 or words[1] not in objects):
                found.append("%s removes '%s', which is not an object's id."
                             % (label, " ".join(words[1:])))
            elif words[:1] == ["MSG"] and (len(words) != 2 or words[1] not in game["messages"]):
                found.append("%s shows message '%s', which is not in messages."
                             % (label, " ".join(words[1:])))
            elif words[:2] == ["MOVE", "TO"] and (len(words) != 3 or words[2] not in rooms):
                found.append("%s moves the player to '%s', which is not a room."
                             % (label, " ".join(words[2:])))
            elif words[:1] == ["SCORE"] and (len(words) != 2 or as_int(words[1]) < 1):
                found.append("%s has the action '%s'; SCORE takes a number of points."
                             % (label, term))
            elif term == "WINXXX":
                wins += 1
    if wins != 1:
        found.append("%d responses have the WINXXX action; exactly one must." % wins)

    for key, (count, limit) in ed.basic_capacity(game).items():
        if count > limit and key != "carried":
            found.append("There are %d %s; the older engine holds %d."
                         % (count, key, limit))

    if not found:
        found += build_findings(game)
    return found


def build_findings(game):
    """Would both disk builds accept it?"""
    found = []
    if ed.parse_responses(ed.responses_text(game["responses"])) != game["responses"]:
        found.append("A response holds a character the editor cannot keep.")
    try:
        ed.generate_adv(game)
        conv = ed.Converter(game, crop_offset=ed.STORYTLLR_CROP_OFFSET)
        conv.emit()
        found += ["The graphical build warns: %s" % w for w in conv.warnings]
    except Exception as err:  # the converter raising is itself the finding
        found.append("The disk build stopped on this game: %s" % err)
    return found


def play(game, commands):
    engine = ed.GameEngine(game)
    for cmd in commands:
        if engine.game_over:
            break
        engine.execute_command(cmd)
    return engine


def transcript(game, commands, limit=40):
    """The walkthrough as the engine answered it, for Claude to read."""
    engine = ed.GameEngine(game)
    lines = []
    for cmd in commands[:limit]:
        if engine.game_over:
            break
        reply, _ = engine.execute_command(cmd)
        first = next((l for l in str(reply).split("\n") if l.strip()), "")
        lines.append("> %s  ->  %s (now in room %s)" % (cmd, first[:70], engine.current_room))
    return lines


def play_findings(game, walkthrough):
    """(must fix, worth a look) from playing the walkthrough.

    Also sets the game's maximum score to what the walkthrough earns.
    """
    must, look = [], []
    if not walkthrough:
        return ["There is no walkthrough."], look
    if len(walkthrough) > MAX_WALKTHROUGH:
        return ["The walkthrough has %d commands; keep it under %d."
                % (len(walkthrough), MAX_WALKTHROUGH)], look

    game["settings"]["maxscore"] = 10 ** 6       # measure, then set for real
    engine = ed.GameEngine(game)
    repeats = []
    for cmd in walkthrough:
        if engine.game_over:
            break
        engine.execute_command(cmd)
        if cmd.split()[0] not in MOVES and not engine.game_over:
            before = engine.score
            # a copy, so trying the command twice doesn't change the real run
            twice = ed.GameEngine(engine.game)
            twice.current_room, twice.flags = engine.current_room, list(engine.flags)
            twice.score, twice.max_score = engine.score, engine.max_score
            twice.execute_command(cmd)
            if twice.score > before or twice.win:
                repeats.append(cmd)
    earned = engine.score
    game["settings"]["maxscore"] = earned or 100

    if not engine.win:
        must.append("The walkthrough does not win the game. This is what the "
                    "engine answered:\n  " + "\n  ".join(transcript(game, walkthrough)))
        return must, look

    if play(game, walkthrough[-1:]).win:
        look.append("The last command wins on its own, so the puzzles can be skipped.")
    for cmd in repeats:
        look.append("Typing %s a second time scores or wins again." % cmd)
    if not earned:
        look.append("Nothing gives points, so the score stays at 0.")

    exits = {rid: room["exits"] for rid, room in engine.game["rooms"].items()}
    seen, todo = set(), [str(game["settings"]["startroom"])]
    while todo:
        rid = todo.pop()
        if rid not in seen:
            seen.add(rid)
            todo += [str(d) for d in exits[rid] if d]
    for rid in sorted(set(exits) - seen, key=int):
        look.append("Room %s (%s) can never be reached." % (rid, game["rooms"][rid]["name"]))
    for rid in sorted(seen, key=int):
        for index, dest in enumerate(exits[rid]):
            if dest and exits[str(dest)][OPPOSITE[index]] != int(rid):
                look.append("You can go %s from room %s to room %s, but not back the same way."
                            % (ed.DIR_NAMES[index].lower(), rid, dest))
    return must, look


def check(sketch):
    """(game, walkthrough, must fix, worth a look) for one answer."""
    game, walkthrough, must = to_game(sketch)
    must = must + structure_findings(game)
    look = []
    if not must:
        must, look = play_findings(game, walkthrough)
    return game, walkthrough, must, look


# -- asking Claude ----------------------------------------------------------

def ask(client, prompt):
    """One request; the adventure as Claude wrote it, as a dict."""
    with client.beta.messages.stream(
        model=MODEL,
        max_tokens=MAX_TOKENS,
        system=SYSTEM,
        messages=[{"role": "user", "content": prompt}],
        output_config={"effort": EFFORT,
                       "format": {"type": "json_schema", "schema": SCHEMA}},
        # a request the safety checks decline is retried on another model
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
    ) as stream:
        message = stream.get_final_message()

    if message.stop_reason == "refusal":
        raise SketchError("declined")
    if message.stop_reason != "end_turn":
        raise SketchError("no_answer", "stopped with %s" % message.stop_reason)
    text = next((b.text for b in reversed(message.content) if b.type == "text"), "")
    try:
        sketch = json.loads(text)
    except ValueError:
        raise SketchError("no_answer", "the answer was not JSON")
    if not isinstance(sketch, dict):
        raise SketchError("no_answer", "the answer was not an object")
    return sketch


def make_adventure(client, idea):
    """A checked adventure for `idea`.

    Returns {"game", "walkthrough", "notes", "attempts"}. Raises SketchError
    when Claude declines, gives no usable answer, or the second attempt
    still fails a check.
    """
    idea = (idea or "")[:IDEA_LIMIT]
    sketch = ask(client, idea_prompt(idea))
    game, walkthrough, must, look = check(sketch)
    attempts = 1
    if must:
        sketch = ask(client, repair_prompt(idea, sketch, must + look))
        game, walkthrough, must, look = check(sketch)
        attempts = 2
    if must:
        raise SketchError("failed_checks", "; ".join(must)[:500])
    return {"game": game, "walkthrough": walkthrough, "notes": look,
            "attempts": attempts}
