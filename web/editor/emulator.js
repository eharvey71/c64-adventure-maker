// The "Play on a C64" panel: runs a disk the editor just built in a C64
// emulator on this page. The emulator is vc64web, a separate program kept in
// emulator/ and shown in a frame; emulator/host.js (ours) takes the disk and
// reports how far the C64 has got.

const $ = (id) => document.getElementById(id);

const STATUS = {
  starting: "Starting the C64…",
  loading: "Loading from the disk. This takes a little while, as it did on the real machine.",
  running: "The game is starting…",
  reading: "The C64 is reading the adventure from the disk. This is its slowest part.",
  unsupported: "This browser can't run the emulator. A current Chrome, Edge, Firefox or Safari can.",
};
const RUNNING = {
  graphical: "Running. Click the screen, press a key at the title, then type your commands.",
  text: "Running. Click the screen, then type your commands.",
};
const KINDS = Object.keys(RUNNING);

let roms = null;
function loadRoms() {
  if (!roms) {
    roms = fetch("emulator/roms.zip").then((reply) => {
      if (!reply.ok) throw new Error(`The C64's ROMs could not be fetched (${reply.status}).`);
      return reply.arrayBuffer();
    }).then((bytes) => new Uint8Array(bytes));
    roms.catch(() => { roms = null; });   // a later try fetches again
  }
  return roms;
}

let stop = null;   // ends the session that is on screen, if any

/**
 * Open the panel and play a disk.
 *   disk      the bytes of a .d64
 *   kind      "graphical" or "text": which of the editor's disks it is
 *   title     the game's title
 *   switchTo  (kind) => builds the other disk and calls playOnC64 with it;
 *             resolves to "" or, if that disk couldn't be built, to why
 */
export function playOnC64({ disk, kind, title, switchTo }) {
  if (stop) stop(true);
  const dialog = $("c64-dialog");
  const status = $("c64-status");
  const say = (text, failed = false) => {
    status.textContent = text;
    status.dataset.kind = failed ? "error" : "info";
  };
  $("c64-title").textContent = `${title} on a C64`;
  say(STATUS.starting);
  dialog.dataset.state = "starting";
  dialog.dataset.kind = kind;
  for (const k of KINDS) $(`c64-${k}`).setAttribute("aria-pressed", String(k === kind));

  const frame = document.createElement("iframe");
  frame.title = "Commodore 64 emulator";
  frame.src = "emulator/index.html";

  const hear = async (event) => {
    if (event.source !== frame.contentWindow || event.origin !== location.origin) return;
    const state = event.data && event.data.c64am;
    if (!state) return;                   // the emulator's own notices
    dialog.dataset.state = state;
    if (state === "ready") {
      try {
        const bytes = await loadRoms();
        frame.contentWindow.postMessage({ c64am: "play", roms: bytes, disk, kind }, location.origin);
      } catch (err) {
        say(String(err.message || err), true);
      }
    } else if (state === "failed") {
      say(`The C64 could not start the game: ${event.data.detail}`, true);
    } else if (state === "unsupported") {
      say(STATUS.unsupported, true);
    } else if (state === "game") {
      say(RUNNING[kind]);
      frame.focus();
    } else if (state in STATUS) {
      say(STATUS[state]);
    }
  };

  // The other disk: built first, and this session carries on if it can't be.
  let switching = false;
  const choose = async (event) => {
    const other = event.currentTarget.dataset.kind;
    if (other === kind || switching) return;
    switching = true;
    say(`Building the ${other} disk…`);
    const problem = await switchTo(other);
    switching = false;
    if (problem && stop === end) say(problem, true);
  };

  // Reached from the Close button, from Esc (the dialog's own close) and,
  // with the panel kept open, from the next session starting.
  const end = (keepOpen) => {
    if (stop !== end) return;
    stop = null;
    window.removeEventListener("message", hear);
    $("c64-close").removeEventListener("click", close);
    dialog.removeEventListener("close", close);
    for (const k of KINDS) $(`c64-${k}`).removeEventListener("click", choose);
    frame.remove();                       // ends the emulator
    if (keepOpen === true) return;
    delete dialog.dataset.state;
    if (dialog.open) dialog.close();
  };
  const close = () => end(false);
  stop = end;
  window.addEventListener("message", hear);
  $("c64-close").addEventListener("click", close);
  dialog.addEventListener("close", close);
  for (const k of KINDS) $(`c64-${k}`).addEventListener("click", choose);

  $("c64-screen").replaceChildren(frame);
  if (!dialog.open) dialog.showModal();
}
