// Checks the editor's "Play on a C64" panel in a real browser: the lighthouse
// is built, handed to the emulator, and played on the C64 itself, from the
// graphical disk and then the text disk; then that the emulator takes orders
// from nobody but this site's own pages.
//
//   bash web/build.sh && node web/test_emulator.cjs
const fs = require("fs");
const http = require("http");
const path = require("path");
const { chromium } = require("playwright");

const WEB = __dirname;
const DIST = path.join(WEB, "dist");
const GAME = path.join(WEB, "..", "examples", "lighthouse.json");

// Where StoryTllr's player (engine/storytllr64.prg) keeps the number of the
// room the player is in: the label "room" in the player's listing,
// tools/StoryTllrC64-src/bin/storytllr64.asm. Rooms count from 0 in the
// order the game lists them. Before the game starts it holds 250 ("nowhere"),
// then the number after the last room while the title waits for a key.
const ROOM = 0x3cc4;
const ROCKY_BEACH = 0;
const BOATHOUSE = 2;

const TYPES = { ".html": "text/html", ".js": "text/javascript", ".mjs": "text/javascript",
                ".css": "text/css", ".wasm": "application/wasm", ".json": "application/json",
                ".zip": "application/zip", ".txt": "text/plain" };

const server = http.createServer((req, res) => {
  const url = decodeURIComponent(req.url.split("?")[0]);
  const file = path.join(DIST, url === "/" ? "index.html" : url);
  if (!file.startsWith(DIST) || !fs.existsSync(file) || fs.statSync(file).isDirectory()) {
    res.writeHead(404); res.end(); return;
  }
  res.writeHead(200, { "Content-Type": TYPES[path.extname(file)] || "application/octet-stream" });
  fs.createReadStream(file).pipe(res);
});

let failed = 0;
function check(ok, what, detail = "") {
  console.log(`${ok ? "ok  " : "FAIL"}  ${what}${ok || !detail ? "" : `  [${detail}]`}`);
  if (!ok) failed++;
}

const emulatorFrame = (page) => page.frames().find((f) => f.url().includes("/emulator/"));
const emulatorUp = (frame) => frame.waitForFunction(
  () => typeof wasm_peek === "function" && typeof wasm_rom_classify === "function",
  null, { timeout: 60000 });

async function type(page, text) {
  for (const ch of text) {
    // Held a moment: the C64 reads its keyboard sixty times a second.
    await page.keyboard.press(ch === "\n" ? "Enter" : ch, { delay: 120 });
    await page.waitForTimeout(150);
  }
}

async function playTheLighthouse(page, base) {
  const outside = [];
  page.on("request", (r) => {
    if (!/^(data|blob):/.test(r.url()) && !r.url().startsWith(base)) outside.push(r.url());
  });
  await page.goto(`${base}/editor.html`);
  await page.waitForSelector('body[data-python="ready"]', { timeout: 180000 });
  await page.setInputFiles("#file-input", GAME);
  await page.waitForFunction(() => document.querySelectorAll("#room-list li").length === 7);

  await page.click("#play-c64");
  await page.waitForSelector("#c64-dialog[open]", { timeout: 120000 });
  check(true, "Play on a C64 builds the disk and opens the panel");
  check((await page.textContent("#c64-title")) === "THE LIGHTHOUSE on a C64", "the panel names the game");
  check((await page.textContent("#result")).includes("playing on a C64"), "the editor says what it did");

  const reached = await page.waitForSelector('#c64-dialog[data-state="game"]', { timeout: 240000 })
    .then(() => true, () => false);
  check(reached, "the C64 loads the disk and the game takes over the screen",
        await page.textContent("#c64-status"));
  if (!reached) return;
  check((await page.textContent("#c64-status")).startsWith("Running."), "the panel says it is running");

  const frame = emulatorFrame(page);
  const room = () => frame.evaluate((at) => wasm_peek(at), ROOM);
  const inRoom = async (n, what, ms = 90000) => {
    const there = await frame.waitForFunction(([at, want]) => wasm_peek(at) === want,
                                              [ROOM, n], { timeout: ms }).then(() => true, () => false);
    if (what) check(there, what, there ? "" : `in room ${await room()}`);
    return there;
  };

  await page.click("#c64-screen iframe");
  // The title screen waits for a key, once it has drawn itself.
  let begun = false;
  for (let tries = 0; tries < 20 && !begun; tries++) {
    await type(page, " ");
    begun = await inRoom(ROCKY_BEACH, "", 4000);
  }
  check(begun, "a key at the title screen starts the game on the Rocky Beach", `in room ${await room()}`);
  await type(page, "e\n");
  await inRoom(BOATHOUSE, "typing E walks east, to the Boathouse");
  await type(page, "w\n");
  await inRoom(ROCKY_BEACH, "typing W walks back west");

  check(outside.length === 0, "nothing is fetched from other sites", outside.slice(0, 3).join(" "));

  // Scripts as text: the emulator has a message for running one. Even from
  // this site's own page, the content policy refuses it.
  await page.evaluate(() => {
    const frame = document.querySelector("#c64-screen iframe");
    frame.contentWindow.postMessage({ cmd: "script", script: "window.pwned = 1" }, location.origin);
  });
  await page.waitForTimeout(1500);
  check(await frame.evaluate(() => window.pwned) === undefined,
        "the emulator will not run a script sent to it as text");

  await playTheTextDisk(page);

  await page.click("#c64-close");
  check(await page.locator("#c64-dialog[open]").count() === 0
        && await page.locator("#c64-screen iframe").count() === 0,
        "Close ends the C64");
}

// The panel's switch: the text disk is built and takes the graphical one's
// place. Its screen is plain text, so the test reads it from the C64's memory.
async function playTheTextDisk(page) {
  const old = emulatorFrame(page);
  await page.click("#c64-text");
  const reached = await page.waitForSelector('#c64-dialog[data-kind="text"][data-state="game"]',
                                             { timeout: 300000 }).then(() => true, () => false);
  check(reached, "the switch builds the text disk and the C64 loads the adventure from it",
        await page.textContent("#c64-status"));
  if (!reached) return;
  check(await page.getAttribute("#c64-text", "aria-pressed") === "true"
        && await page.getAttribute("#c64-graphical", "aria-pressed") === "false"
        && await page.locator("#c64-dialog[open]").count() === 1
        && await page.locator("#c64-screen iframe").count() === 1
        && old.isDetached(),
        "the panel stays open, with one C64, and shows which disk is playing");
  check((await page.textContent("#result")).includes("text disk was built"), "the editor says what it did");

  const frame = emulatorFrame(page);
  const screen = () => frame.evaluate(() => {
    let text = "";
    for (let at = 0; at < 1000; at++) {
      const code = wasm_peek(0x0400 + at) & 0x7f;
      text += code >= 1 && code <= 26 ? String.fromCharCode(64 + code)
        : code >= 32 && code <= 63 ? String.fromCharCode(code) : " ";
    }
    return text.replace(/ +/g, " ");
  });
  // `after`: text that must come first, so an older line is not taken for the answer.
  const shows = async (want, what, after = "") => {
    const found = (seen) => {
      const from = after ? seen.lastIndexOf(after) : 0;
      return from >= 0 && seen.includes(want, from);
    };
    let seen = "";
    for (let tries = 0; tries < 90 && !found(seen); tries++) {
      if (tries) await page.waitForTimeout(1000);
      seen = await screen();
    }
    check(found(seen), what, seen.slice(-200));
  };
  await shows("ROCKY BEACH WAVES CRASH", "the text game starts on the Rocky Beach");
  await page.click("#c64-screen iframe");
  await type(page, "e\n");
  await shows("BOATHOUSE A DAMP SHED", "typing E walks east there too", ">E");
  // The BASIC player knows objects by ID (GREASE, KEY, DOOR). The words of
  // their names that mean one object only work too: the TIN OF GREASE, the
  // IRON KEY, the OAK DOOR.
  await type(page, "take tin\n");
  await shows("TAKEN.", "TAKE TIN takes the tin of grease", ">TAKE TIN");
  await type(page, "get iron\n");
  await shows("TAKEN.", "GET IRON takes the iron key", ">GET IRON");
  await type(page, "w\n");
  await shows("ROCKY BEACH WAVES CRASH", "and W walks back west", ">W");
  await type(page, "n\n");
  await shows("EXITS:", "north to the lighthouse door", ">N");
  await type(page, "use iron on oak\n");
  await shows("THE KEY TURNS WITH A CLUNK", "USE IRON ON OAK is the response to USE KEY DOOR",
              ">USE IRON ON OAK");
}

async function addressIsIgnored(page, base) {
  const order = { buttons: [{ run: true, script: "window.pwned = 1" }],
                  url: "https://example.com/x.prg" };
  await page.goto(`${base}/emulator/index.html#${encodeURIComponent(JSON.stringify(order))}`);
  await emulatorUp(page.mainFrame());
  await page.waitForTimeout(3000);
  const seen = await page.evaluate(() => ({
    pwned: window.pwned, hash: decodeURIComponent(location.hash) }));
  check(seen.pwned === undefined && !seen.hash.includes("buttons") && !seen.hash.includes("example.com"),
        "orders in the emulator's address are dropped", JSON.stringify(seen));
}

async function otherSitesAreIgnored(page, base, elsewhere) {
  // The same files under another name are another site to the browser.
  await page.goto(`${elsewhere}/proof.html`);
  await page.evaluate((src) => {
    const frame = document.createElement("iframe");
    frame.id = "theirs";
    frame.src = src;
    document.body.append(frame);
  }, `${base}/emulator/index.html`);
  const frame = await page.waitForEvent("frameattached").then(() => emulatorFrame(page),
                                                               () => emulatorFrame(page));
  await emulatorUp(frame);
  await page.evaluate(() => {
    const to = document.getElementById("theirs").contentWindow;
    const bytes = new Uint8Array(174848);
    to.postMessage({ cmd: "script", script: "window.pwned = 1" }, "*");
    to.postMessage({ cmd: "load", file_name: "theirs.d64", file: bytes }, "*");
    to.postMessage({ c64am: "play", roms: bytes, disk: bytes }, "*");
    window.replies = [];
    window.addEventListener("message", (e) => { if (e.data && e.data.c64am) window.replies.push(e.data.c64am); });
  });
  await page.waitForTimeout(3000);
  const seen = await frame.evaluate(() => ({
    pwned: window.pwned, file: typeof file_slot_file_name === "string" ? file_slot_file_name : "" }));
  const replies = await page.evaluate(() => window.replies);
  check(seen.pwned === undefined && seen.file !== "theirs.d64" && seen.file !== "game.d64"
        && replies.length === 0,
        "a page from another site cannot give the emulator orders",
        JSON.stringify({ seen, replies }));
}

function hostingRule() {
  const hosting = JSON.parse(fs.readFileSync(path.join(WEB, "..", "firebase.json"), "utf8")).hosting;
  const rule = hosting.headers.find((h) => h.source === "/emulator/**");
  const policy = rule && rule.headers.find((h) => h.key === "Content-Security-Policy");
  check(Boolean(policy) && policy.value.includes("frame-ancestors 'self'"),
        "the site tells browsers that only its own pages may frame the emulator");
  const page = fs.readFileSync(path.join(DIST, "emulator", "index.html"), "utf8");
  check(!/<script[^>]*\ssrc=["']?(https?:)?\/\//i.test(page) && !page.includes("umami"),
        "the emulator's page loads no script from another site");
  check(["LICENSE.txt", "NOTICE.txt", "roms.zip", "host.js"].every(
          (f) => fs.existsSync(path.join(DIST, "emulator", f)))
        && !fs.existsSync(path.join(DIST, "emulator", "sw.js")),
        "the emulator ships with its licence, its notice and the ROMs");
}

server.listen(0, "127.0.0.1", async () => {
  const port = server.address().port;
  const base = `http://127.0.0.1:${port}`;
  const elsewhere = `http://localhost:${port}`;
  const browser = await chromium.launch();
  try {
    const context = await browser.newContext({ viewport: { width: 1280, height: 900 } });
    await playTheLighthouse(await context.newPage(), base);
    await addressIsIgnored(await context.newPage(), base);
    await otherSitesAreIgnored(await context.newPage(), base, elsewhere);
    hostingRule();
  } catch (err) {
    check(false, "the test ran to the end", String(err.stack || err));
  } finally {
    await browser.close();
    server.close();
  }
  console.log(failed ? `${failed} check(s) failed` : "all checks passed");
  process.exit(failed ? 1 : 0);
});
