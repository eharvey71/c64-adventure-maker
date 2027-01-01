// Part of C64 Adventure Maker, not of vc64web. web/build.sh adds this file to
// the emulator's page as its first script. It does two jobs:
//
// 1. It keeps the emulator to one task. vc64web normally takes settings, files
//    and scripts to run from its page address and from any page that sends it
//    a message. Here it takes nothing from the address, and hears only pages
//    of this site. (The page's content policy also stops it running scripts
//    handed to it as text: see web/emulator/patch_page.py.)
// 2. It plays a disk the editor hands over: installs the ROMs, inserts the
//    disk, types LOAD and RUN, and tells the editor how far it got.
(() => {
  "use strict";

  const SETTINGS = {
    dialog_on_missing_roms: false,   // the editor supplies the ROMs
    dialog_on_disk: false,           // insert the disk without asking
    navbar: false,
    wide: false,
    border: 0.3,
  };
  const BLACK = 0;
  const BORDER = 0xD020;
  const WARP_WHILE_THE_DRIVE_WORKS = 0;

  // Whatever followed # in the address is dropped: the emulator reads this.
  history.replaceState(null, "",
    location.pathname + "#" + encodeURIComponent(JSON.stringify(SETTINGS)));

  const tell = (state, detail = "") => {
    if (window.parent !== window) {
      window.parent.postMessage({ c64am: state, detail }, location.origin);
    }
  };
  const pause = (ms) => new Promise((done) => setTimeout(done, ms));
  const until = async (test, ms = 100) => { while (!test()) await pause(ms); };

  // This listener is added before the emulator's own, so it decides what the
  // emulator gets to hear.
  let playing = false;
  window.addEventListener("message", (event) => {
    if (event.origin !== location.origin) {
      event.stopImmediatePropagation();
      return;
    }
    const data = event.data;
    if (data && data.c64am === "play") {
      event.stopImmediatePropagation();
      if (playing) return;
      playing = true;
      play(data.roms, data.disk).catch((err) => {
        console.error(err);
        tell("failed", String(err && err.message ? err.message : err));
      });
    }
  });

  async function play(roms, disk) {
    if (!(roms instanceof Uint8Array) || !(disk instanceof Uint8Array)) {
      throw new Error("The ROMs and the disk must be bytes.");
    }
    // These names are vc64web's own functions and variables (js/vc64_ui.js).
    await install_roms_from_zip("roms.zip", roms);
    await until(() => required_roms_loaded);
    if (typeof wasm_configure === "function") {
      wasm_configure("OPT_C64_WARP_MODE", WARP_WHILE_THE_DRIVE_WORKS);
    }
    file_slot_file_name = "game.d64";
    file_slot_file = disk;
    await configure_file_dialog(false);
    await wasm_ready_after_reset();
    tell("loading");
    window.focus();
    await action(`'load"*",8,1'=>Enter`);
    await disk_loading_finished();
    await action(`'run'=>Enter`);
    tell("running");
    // StoryTllr's player turns the border black when it takes the screen over.
    await until(() => (wasm_peek(BORDER) & 15) === BLACK, 500);
    tell("game");
  }

  // The emulator needs a WebAssembly feature that older browsers lack. Its own
  // page would send those browsers to another site; this says so instead.
  const exnref = new Uint8Array([0, 97, 115, 109, 1, 0, 0, 0, 1, 5, 1, 96, 1, 105, 0]);
  if (typeof WebAssembly !== "object" || !WebAssembly.validate(exnref)) {
    tell("unsupported");
    return;
  }
  until(() => typeof wasm_rom_classify === "function" && typeof wasm_peek === "function")
    .then(() => tell("ready"));
})();
