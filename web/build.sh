#!/bin/bash
# Builds the web version into web/dist/ (the front page, the editor, the
# build proof):
#   - StoryTllr's compiler as WebAssembly (needs Emscripten's emcc)
#   - Pyodide (from npm), the editor's Python files, engine files, the sample
# Run tools/setup_compiler.sh first: it fetches and patches the compiler source.
set -e
WEB="$(cd "$(dirname "$0")" && pwd)"
REPO="$(dirname "$WEB")"
SRC="$REPO/tools/StoryTllrC64-src"
OBJ="$WEB/build"
DIST="$WEB/dist"

if [ ! -f "$SRC/compiler/main.c" ]; then
  echo "Compiler source not found. Run: sh tools/setup_compiler.sh" >&2
  exit 1
fi
command -v emcc >/dev/null || { echo "emcc (Emscripten) not found" >&2; exit 1; }

mkdir -p "$OBJ" "$DIST/compiler" "$DIST/repo/engine" "$DIST/repo/legacy"

# Same flags as tools/build_compiler.sh. main() is renamed so the page can
# call compile_game() by name (see wasm_entry.c).
FLAGS=(-O2 -w -Wno-error=incompatible-pointer-types -I"$REPO/tools"
       -include "$REPO/tools/windows.h")
emcc "${FLAGS[@]}" -Dmain=storytllr_main -c "$SRC/compiler/main.c" -o "$OBJ/main.o"
emcc "${FLAGS[@]}" -c "$SRC/compiler/image_en.c" -o "$OBJ/image_en.o"
emcc -O2 -w -c "$REPO/tools/imageshow_stub.c" -o "$OBJ/stub.o"
emcc -O2 -c "$WEB/wasm_entry.c" -o "$OBJ/entry.o"
# StoryTllr's compiler keeps large buffers on the stack. Emscripten's
# default stack is 64 KB in current versions (it was 5 MB in old ones), and
# overflowing it corrupts memory: the compiler hung. 8 MB is ample.
# TOTAL_STACK is the older spelling of STACK_SIZE, and both versions accept it.
emcc -O2 -sALLOW_MEMORY_GROWTH=1 -sTOTAL_STACK=8MB -sMODULARIZE=1 -sEXPORT_NAME=createCompiler \
     -sENVIRONMENT=web -sFORCE_FILESYSTEM=1 \
     "-sINCOMING_MODULE_JS_API=['print','printErr']" \
     -sEXPORTED_FUNCTIONS=_compile_game -sEXPORTED_RUNTIME_METHODS=ccall,FS \
     -o "$DIST/compiler/compiler.js" \
     "$OBJ/main.o" "$OBJ/image_en.o" "$OBJ/stub.o" "$OBJ/entry.o" -lm

# Pyodide, pinned in package.json.
if [ ! -d "$WEB/node_modules/pyodide" ]; then
  (cd "$WEB" && npm install --no-audit --no-fund)
fi
mkdir -p "$DIST/pyodide"
cp -R "$WEB/node_modules/pyodide/." "$DIST/pyodide/"

# The editor's own code and the files a build needs.
cp "$REPO/adventure_editor_v7.py" "$REPO/c64build.py" "$DIST/repo/"
cp "$REPO/engine/font.png" "$REPO/engine/stdlib.hjt" \
   "$REPO/engine/storytllr64.prg" "$DIST/repo/engine/"
cp "$REPO/legacy/advplay-c64-current.bas" "$DIST/repo/legacy/"
cp "$REPO/example_castle.json" "$DIST/"
cp "$WEB/index.html" "$WEB/editor.html" "$WEB/proof.html" "$DIST/"
mkdir -p "$DIST/editor" "$DIST/home"
cp "$WEB/editor/"*.js "$WEB/editor/"*.css "$DIST/editor/"
cp "$WEB/home/"*.js "$WEB/home/"*.css "$DIST/home/"

# The C64 for the editor's "Play on a C64" panel: vc64web with its page
# prepared for the job (see web/emulator/), and the ROMs it runs.
# tools/setup_emulator.sh downloads both.
EMU="$WEB/emulator-src"
if [ ! -f "$EMU/vc64web/index.html" ] || [ ! -f "$EMU/roms/kernal-901227-03.bin" ]; then
  echo "Emulator not found. Run: sh tools/setup_emulator.sh" >&2
  exit 1
fi
rm -rf "$DIST/emulator"
mkdir -p "$DIST/emulator"
cp -R "$EMU/vc64web/css" "$EMU/vc64web/img" "$EMU/vc64web/js" "$EMU/vc64web/sounds" \
      "$EMU/vc64web/manifest.json" "$EMU/vc64web/vc64.js" "$EMU/vc64web/vc64.wasm" \
      "$DIST/emulator/"
python3 -I "$WEB/emulator/patch_page.py" "$EMU/vc64web/index.html" "$DIST/emulator/index.html"
cp "$WEB/emulator/host.js" "$WEB/emulator/NOTICE.txt" "$EMU/LICENSE.txt" "$DIST/emulator/"
(cd "$EMU/roms" && rm -f "$DIST/emulator/roms.zip" && zip -q -X "$DIST/emulator/roms.zip" ./*.bin)

# The sample adventures the front page offers: games/<id>.json and a list.
python3 "$WEB/samples.py" "$REPO/examples/index.json" "$DIST/games"

echo "Built $DIST"
