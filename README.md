# C64 Adventure Maker

[![CI](https://github.com/eharvey71/c64-adventure-maker/actions/workflows/ci.yml/badge.svg)](https://github.com/eharvey71/c64-adventure-maker/actions/workflows/ci.yml)

Make **graphical text adventures for the Commodore 64**. Design your game in
a friendly editor, test it instantly, then build a ready-to-play `.d64`
disk image with one click — playable in the VICE emulator or on real
hardware.

There are two ways to use it, and they open and save the same game files:

- **In your browser, nothing to install:**
  **<https://c64-adventure-maker.web.app>** — works on a computer, tablet
  or phone.
- **As a desktop app** (Python + Tkinter), which can also launch your disk
  in VICE.

![workflow] Design in the editor → build the C64 disk → play.

## Features

- **Full game editor** — rooms, objects, vocabulary, messages, and
  responses, with a visual room map
- **Instant playtesting** — a built-in Player tab runs your game as you
  edit it, showing each room's picture as the disk will, with a debug mode
  that shows exactly how commands are parsed
- **Room graphics** — import C64 Koala images (from Multipaint,
  Retropixels, Dithertron, ...) in the Scenes tab and attach them to rooms;
  they appear on the C64's split screen. The C64 shows a 96-row band of
  each 200-row image, so the Scenes tab has a **visible band** slider and
  dims the rows that won't ship — the preview matches the built disk.
  Rooms without art get a clean colored placeholder automatically
- **One-click C64 build** — converts, compiles, and builds the `.d64`,
  then offers to launch it in VICE
- **No Python dependencies** — the editor uses only the standard library
  (Tkinter)

The C64 side is powered by the excellent
[StoryTllrC64](https://github.com/MGProduction/StoryTllrC64) engine by
Marco Giorgini (MIT license) — see `engine/ATTRIBUTION.md`.

## The web version

Open **<https://c64-adventure-maker.web.app>**. The front page lets you
carry on with your adventure, start a blank one, open one of the sample
adventures, or have AI sketch a starter adventure from an idea (when the
site's owner has switched that on; see [functions/README.md](functions/README.md)).
The editor has every screen the desktop app has — Map, Rooms, Scenes, Objects,
Vocabulary, Messages, Responses and Player — and three buttons:

- **Play on a C64** builds the graphical disk and runs it on a Commodore 64
  emulator in the page, with its pictures. Loading takes a little while;
  press a key at the title screen, then type your commands. The panel's
  **Text disk** button plays the text disk the same way.
- **Build text disk** and **Build graphical disk** each download a
  finished `.d64`. The disks are byte-for-byte the same as the desktop
  app's, because the page runs the desktop's own Python code (and
  StoryTllr's compiler) inside your browser. Nothing is sent to a server.
  (The one exception is the AI option: the idea you type there is sent to
  Anthropic's Claude.)
- **Your work stays in your browser.** It is kept as you type, in that
  browser on that device only. **Save** downloads the game as a `.json`
  file; **Open…** loads one. To move a game between devices, or between
  the web and desktop versions, Save on one and Open on the other.
- What it doesn't do: launch VICE for you (open the downloaded `.d64` in
  VICE yourself), or the desktop's manual exports (`.adv`, StoryTllr
  project).

How it's built, tested and published: [web/README.md](web/README.md).

## What you need (desktop app)

1. **Python 3.8+** with Tkinter (`python3 -m tkinter` should open a window)
2. **[VICE](https://vice-emu.sourceforge.io/)** (optional) — its
   `x64sc` emulator plays the disks. Neither build needs VICE: the editor
   tokenises the BASIC player and writes the `.d64` itself
   (`c64build.py`, checked byte for byte against VICE's own `petcat` and
   `c1541`), so VICE is only for testing what you've built.
   macOS: `brew install vice` · Debian/Ubuntu: `sudo apt install vice`
   The editor finds it on `PATH` or in the usual install locations on
   macOS, Linux, and Windows.
3. **A C compiler** (macOS: `xcode-select --install`) — used once by
   the setup script below to build the StoryTllr `script_compiler`.

## Quick start (desktop app)

One-time setup — builds the game compiler (downloads the StoryTllrC64
source, applies the required patches, compiles):

```bash
sh tools/setup_compiler.sh
```

Then run the editor:

```bash
python3 adventure_editor_v7.py
```

Open `example_castle.json` (File → Open) to explore a complete sample
game, or one of the others in `examples/`, or start fresh. When you're ready:

**File → Export & Build C64 Disk (graphical)...** — or **(text only)...**
for the original BASIC text player.

The first time, you'll be asked where to keep your builds (and to locate
`script_compiler` if it isn't in `tools/`). After that it's fully
automatic: your finished disk lands at
`<builds folder>/<game name>/bin/<game name>.d64` and the editor offers
to launch it in VICE.

See **[docs/QUICKSTART.md](docs/QUICKSTART.md)** for a 5-minute
first-game walkthrough, **[docs/PLAYER_GUIDE.md](docs/PLAYER_GUIDE.md)**
for the game-logic reference (conditions, actions, debugging), and
**[docs/MANUAL-BUILDS.md](docs/MANUAL-BUILDS.md)** for building without
the one-click path (including the text-only `.adv` export for the
original BASIC runtime).

## Repository layout

```
adventure_editor_v7.py    the editor (desktop app; its logic also runs
                          the web version)
c64build.py               BASIC tokeniser and .d64 writer, in Python
example_castle.json       sample game
examples/                 more sample games, and the list of them all
web/                      the web version: pages, build and browser tests
functions/                the AI option's server piece (a Cloud Function)
firebase.json             where the web version is hosted
engine/                   bundled StoryTllrC64 runtime files
                          (player program, standard library, font)
tools/                    compiler setup + patch scripts; the built
                          script_compiler lands here (not committed)
tests/                    tests for the editor, engine and builds
docs/                     guides
legacy/                   the original text-only BASIC runtime
```

## Development

```bash
python3 -m unittest discover -s tests
```

The converter and game-engine layers import without Tkinter, so the tests
run headless. `tests/golden/example_castle.hjt` pins the exact StoryTllr
script produced from `example_castle.json`; if you change the converter
deliberately, regenerate it with `python3 tests/update_golden.py` and
review the diff.

CI byte-compiles the editor and runs the tests (GUI smoke tests
included, under Xvfb) on Python 3.10–3.13 and on macOS,
enforces the 3.8 syntax floor, shellchecks `tools/*.sh`, and builds
`script_compiler` from the pinned StoryTllrC64 commit on Linux and macOS.

It also builds the web version and drives it in a real browser: both
disks must match the desktop's byte for byte, the Player, Map and
Responses screens must match the desktop's output, and a sample game is
played on the emulated C64. When everything passes
on `main`, CI publishes the web version. The AI option's function is
tested with Claude replaced by a stand-in, so CI needs no key. See
[web/README.md](web/README.md) to build and test it yourself.

## Running your game on real hardware

The `.d64` works on a real C64 via an SD2IEC, Ultimate-II cartridge,
Kung Fu Flash, or a real 1541 drive with a transfer cable.

## License

MIT — see [LICENSE](LICENSE).

Bundled engine files in `engine/` are MIT as well: StoryTllrC64
© Marco Giorgini (`engine/ATTRIBUTION.md`).

The hosted web version also serves two things that are not in this
repository and not MIT: the vc64web emulator (GPL-3.0) and Commodore's
C64 and 1541 ROMs, for **Play on a C64**. See
[web/README.md](web/README.md#the-c64-in-the-page).
