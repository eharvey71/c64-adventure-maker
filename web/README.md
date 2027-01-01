# The web version

Three pages, built into `web/dist/` by `build.sh`:

- **`index.html`, the front page.** Where a visitor lands: open the editor
  (carry on with the adventure kept in this browser, start a blank one, or
  open a sample), and how to get the desktop app. The samples are
  `examples/index.json`, laid out as `games/` by `samples.py`. Opening is
  a plain link, `editor.html?new=1` or `editor.html?game=<id>`; the editor
  asks before replacing an adventure that has been edited.
  `test_home.cjs` drives it in Chromium. The card "Let AI sketch one for
  you" talks to a Cloud Function ([functions/](../functions/README.md));
  the adventure it gets is kept in the browser and opened with
  `editor.html?sketch=1`. Until that function is published the card says
  the option is not available. `test_ai.cjs` drives the card with the
  function played by the test.
- **`editor.html`, the web editor.** It opens and saves the same `.json`
  files as the desktop editor and builds both disks with the same Python,
  so the disks are byte-identical. Work is kept in the browser as you go;
  Save downloads the `.json`. It has every screen the desktop has: the game
  settings, Map, Rooms, Scenes, Objects, Vocabulary, Messages, Responses
  and Player, with the desktop's text-engine limit counters. Each screen's
  logic is the desktop's own code, run in the page. `test_editor.cjs`
  drives it in Chromium: open a game, build both disks and compare them
  with the desktop's, play it (text and room pictures), use the map, edit,
  reload, save. **Play on a C64** runs the graphical disk on an emulated
  C64 in the page: see "The C64 in the page" below.
- **`proof.html`, the build proof** described below.

**Online:** <https://c64-adventure-maker.web.app>. CI publishes the tested
build from `main` to Firebase Hosting (project `c64-adventure-maker`,
configured in `firebase.json`): `web/dist` as it stands, with the front
page at the site's root. The page is public,
but it holds no game data: each person's game stays in their own browser.
The AI option is the only part that runs on a server.
Files are served with `no-cache`, so a new version shows up on the next
load. Publishing needs the repository secret
`FIREBASE_SERVICE_ACCOUNT_C64_ADVENTURE_MAKER` (a service-account key with
the Firebase Hosting Admin role).

To try the editor locally after `bash web/build.sh`:

```bash
python3 -m http.server -d web/dist 8000   # then open http://localhost:8000/
```

## The C64 in the page

**Play on a C64** builds the graphical disk and hands it to a Commodore 64
emulator shown in a panel; the panel's **Text disk** button builds and
plays the text disk instead. The emulator is
[vc64web](https://github.com/vc64web/virtualc64web) (VirtualC64 built for
browsers, GPL-3.0). It is a separate program: it lives in `emulator/` on
the site, runs in a frame, and gets the disk as a message. None of it is
kept in this repository. `tools/setup_emulator.sh` downloads it at a pinned
revision, with the C64's BASIC, KERNAL and character ROMs and the 1541
drive ROM (as VICE ships them, checked against known checksums), and
`build.sh` puts them on the site with the emulator's licence and a notice
(`emulator/NOTICE.txt`).

- **Why the original ROMs.** StoryTllr's player jumps to fixed addresses
  inside Commodore's KERNAL. With the free replacement ROMs vc64web ships,
  the game stops at its loading screen. The ROMs are Commodore's, and
  whoever hosts the site distributes them.
- **What is changed in the emulator.** Only its page, by
  `emulator/patch_page.py`: a content policy is added, our `host.js` is
  added as the first script, and two scripts are removed (a redirect to
  vc64web's own site for old browsers, and third-party visitor
  statistics). Its offline cache (`sw.js`) is left out, so a new version
  is never held back by an old cached one.
- **It takes orders from this site only.** As shipped, vc64web accepts
  settings, files and scripts to run from its page address and from any
  page that sends it a message. `host.js` replaces the address with fixed
  settings and drops messages from other sites; the content policy stops
  the page running text as script and reaching other sites; and
  `firebase.json` tells browsers that only this site's pages may frame it.
- **How a disk is played.** `editor/emulator.js` opens the panel and sends
  the ROMs and the disk. `host.js` installs the ROMs, inserts the disk,
  types `LOAD"*",8,1` and `RUN`, and reports each stage. For the text disk
  it also answers the BASIC player's "adventure file to load" with `game`.
  The C64 runs as fast as the computer allows until the game is up, then
  at its real speed.
- `test_emulator.cjs` plays the lighthouse in Chromium from both disks,
  walking east and back: it reads the room number (graphical) and the
  screen (text) from the C64's memory. It also checks that scripts in the
  address, scripts sent as messages and messages from another site all do
  nothing.

# Browser build proof

Evidence that the editor's builds can run entirely in a web browser, with no
server. This is a proof, not the web version: there is no editing UI yet.

## What it shows

In headless Chromium, `proof.html`:

1. loads **Pyodide** (Python compiled to WebAssembly) and the editor's own
   `adventure_editor_v7.py` and `c64build.py`, unchanged;
2. calls the same build functions the desktop editor uses,
   `build_graphical_disk` and `build_text_disk`;
3. hands `build_graphical_disk` a JavaScript function as its compiler,
   which runs **StoryTllr's compiler built as WebAssembly**.

`test_browser.cjs` then compares both disks with the ones the desktop
editor builds (`reference.py`, which runs the editor's real build
functions). Results when this was saved:

| Game | Text disk | Graphical disk | Time in browser |
|---|---|---|---|
| `example_castle.json` | identical | identical | 2.7 s |
| the castle with full-size Koala art on every room | identical | identical | 2.9 s |

The compiler was also checked on its own: run as WebAssembly under Node, it
wrote exactly the same files as the native `tools/script_compiler` (the
compiled game, font, every room image and the generated headers).

## Running it

Needs Emscripten (`emcc`), Node, and the patched compiler source:

```bash
sh tools/setup_compiler.sh        # once: fetches and patches the compiler
sh tools/setup_emulator.sh        # once: fetches the C64 emulator and ROMs
bash web/build.sh                 # builds web/dist/
npm install --no-save playwright && npx playwright install chromium
node web/test_browser.cjs                    # the sample castle
node web/test_browser.cjs path/to/game.json  # any game
```

To look at it yourself, serve `web/dist/` with any static file server (for
example `python3 -m http.server -d web/dist`) and open `proof.html`; the
page prints both disk hashes when it finishes.

To check just the compiler, without a browser (it builds a Node version
and compares every file it writes with the native compiler's):

```bash
bash web/check_compiler.sh [game.json]
```

## How the compiler is built

`build.sh` uses the same flags as `tools/build_compiler.sh`, plus:

- `-Dmain=storytllr_main` and `wasm_entry.c`: the compiler's command-line
  `main` becomes an ordinary function, and the page calls
  `compile_game(script, header, cartridge)` by name.
- `MODULARIZE` with `FORCE_FILESYSTEM`: each build creates a fresh compiler
  instance with an in-memory file system the page fills and reads back.

## Caveats

- **Toolchain.** CI builds with Emscripten 7.0.1 (pinned in
  `.github/workflows/ci.yml`); the first proof used Ubuntu's 3.1.6. Two
  things matter with any version: the named entry point above (3.1.6's
  linker otherwise dropped the whole compiler), and an 8 MB stack. Current
  Emscripten gives programs a 64 KB stack, StoryTllr's compiler overflows
  it, and the result was a silent hang.
- **Download size.** Pyodide is about 14 MB on the first visit; browsers
  cache it after that. The emulator is about 7 MB more, fetched only when
  Play on a C64 is used.
- **Browsers.** Tested in Chromium only, not Safari or Firefox.
- **One build per compiler instance.** The page creates a fresh compiler for
  each build. Several builds in one instance haven't been tested; the
  compiler keeps global state.
