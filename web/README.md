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
  reload, save.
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
  cache it after that.
- **Browsers.** Tested in Chromium only, not Safari or Firefox.
- **One build per compiler instance.** The page creates a fresh compiler for
  each build. Several builds in one instance haven't been tested; the
  compiler keeps global state.
