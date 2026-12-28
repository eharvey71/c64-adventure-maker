// The front page's AI option, end to end in Chromium, with the function
// that asks Claude replaced by this test: what the card shows when the
// option is off, on, used up or failing, and that a made adventure reaches
// the editor without replacing anyone's work unasked.
//
//   node web/test_ai.cjs [screenshot-folder]
//
// Needs web/dist (bash web/build.sh). The adventure it hands the page is
// made by the function's own Python (web/ai_reply.py), so nothing is spent.
const { chromium } = require("playwright");
const { execFileSync } = require("child_process");
const http = require("http");
const fs = require("fs");
const path = require("path");

const WEB = __dirname;
const DIST = path.join(WEB, "dist");
const shots = process.argv[2] ? path.resolve(process.argv[2]) : null;
const AI_URL = "https://us-central1-c64-adventure-maker.cloudfunctions.net/sketch";
const TYPES = { ".html": "text/html", ".js": "text/javascript", ".mjs": "text/javascript",
                ".css": "text/css", ".wasm": "application/wasm", ".json": "application/json",
                ".zip": "application/zip" };
const reply = (...args) => JSON.parse(execFileSync(
  "python3", [path.join(WEB, "ai_reply.py"), ...args], { encoding: "utf8" }));
const MADE = reply();
const NOTED = reply("noted");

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

server.listen(0, "127.0.0.1", async () => {
  const base = `http://127.0.0.1:${server.address().port}`;
  const browser = await chromium.launch();
  try {
    // The function, as this test plays it. status: what a GET answers (null =
    // can't be reached); made: what a POST answers; hold: a POST waits on it.
    const ai = { status: null, made: null, hold: null, posts: [] };
    const answer = { "Access-Control-Allow-Origin": base, "Content-Type": "application/json" };
    const wire = async (context) => {
      await context.route(AI_URL, async (route) => {
        const request = route.request();
        if (request.method() === "GET") {
          if (!ai.status) return route.abort();
          return route.fulfill({ status: 200, headers: answer, body: JSON.stringify(ai.status) });
        }
        if (request.method() === "POST") {
          ai.posts.push({ body: request.postData(), type: request.headers()["content-type"] });
          if (ai.hold) await ai.hold;
          if (!ai.made) return route.abort();
          return route.fulfill({ status: ai.made.status, headers: answer,
                                 body: JSON.stringify(ai.made.body) });
        }
        return route.fulfill({ status: 204, headers: {
          ...answer, "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
          "Access-Control-Allow-Headers": "Content-Type" } });
      });
    };
    const context = await browser.newContext({ viewport: { width: 1200, height: 900 } });
    await wire(context);
    const page = await context.newPage();
    const asked = [];
    let yes = true;
    page.on("dialog", async (d) => { asked.push(d.message()); if (yes) await d.accept(); else await d.dismiss(); });

    const home = async (state) => {
      await page.goto(`${base}/`);
      await page.waitForSelector(`#ai[data-state="${state}"]`);
    };
    const text = (sel) => page.textContent(sel);
    const title = () => page.inputValue("#setting-title");
    const inEditor = () => page.waitForSelector("#room-list li");
    const stored = (key) => page.evaluate((k) => localStorage.getItem(k), key);

    // ---- not published, or unreachable
    await home("off");
    check(/Not available yet/.test(await text("#ai-off")) && await page.isVisible("#ai-off")
          && await page.isHidden("#ai-form") && await page.isHidden("#ai-made"),
          "when the function can't be reached the card says the option isn't available, with nothing to fill in");

    ai.status = { available: false };
    await home("off");
    check(await page.isHidden("#ai-form"), "the same when the function answers that it is off");

    // ---- on
    ai.status = { available: true, left: 27, cap: 30 };
    await home("ready");
    check(await page.isVisible("#ai-form") && await page.isHidden("#ai-off")
          && await page.isEnabled("#ai-go"),
          "when it is on, the card offers a box for the idea and a button");
    check(await text("#ai-left") === "27 of today's 30 left, shared by all visitors",
          "and says how many are left today", await text("#ai-left"));
    check(await page.getAttribute("#ai-idea", "maxlength") === "400", "the idea is limited to 400 characters");
    check(/sent to Anthropic's Claude/.test(await text("#ai-form")), "the form says where the idea is sent");
    if (shots) await page.screenshot({ path: path.join(shots, "ai-ready.png"), fullPage: true });

    // ---- used up
    ai.status = { available: true, left: 0, cap: 30 };
    await home("off");
    check(/all used up/.test(await text("#ai-off")) && await page.isHidden("#ai-form"),
          "when today's are used up the card says so and offers no box");

    // ---- making one
    ai.status = { available: true, left: 27, cap: 30 };
    await home("ready");
    let release;
    ai.hold = new Promise((r) => { release = r; });
    ai.made = { status: 200, body: MADE };
    await page.fill("#ai-idea", "A lighthouse keeper vanished in the storm");
    await page.click("#ai-go");
    await page.waitForSelector('#ai[data-state="working"]');
    check(await page.isVisible("#ai-working") && await page.isDisabled("#ai-go")
          && await page.isDisabled("#ai-idea"),
          "while Claude works the card says so and the button can't be pressed twice");
    release();
    await page.waitForSelector("#ai-made:not([hidden])");
    check(ai.posts.length === 1 && ai.posts[0].type === "application/json"
          && ai.posts[0].body === JSON.stringify({ idea: "A lighthouse keeper vanished in the storm" }),
          "the idea is sent once, as JSON", JSON.stringify(ai.posts));
    check(await text("#ai-made-title") === "THE LIGHTHOUSE"
          && await text("#ai-made-size") === "7 rooms · 8 objects · checked: it can be finished, in 19 commands",
          "the adventure that comes back is shown with its title, size and that it was checked",
          await text("#ai-made-size"));
    check(await page.isHidden("#ai-notes"), "with no list of notes when there is nothing to note");
    check(await text("#ai-solution") === MADE.walkthrough.join(", ") && await page.isHidden("#ai-solution"),
          "the solution is there but folded away");
    check(await text("#ai-left") === "26 left today" && await page.isEnabled("#ai-go"),
          "the count goes down and the form is ready again", await text("#ai-left"));
    check(await page.getAttribute("#ai-open", "href") === "editor.html?sketch=1"
          && await page.evaluate(() => document.activeElement.id) === "ai-open",
          "Open in the editor is offered and has the keyboard focus");
    if (shots) await page.screenshot({ path: path.join(shots, "ai-made.png"), fullPage: true });

    await home("ready");
    check(await page.isVisible("#ai-made") && await text("#ai-made-title") === "THE LIGHTHOUSE",
          "leaving and coming back does not lose an adventure that hasn't been opened yet");

    // ---- into the editor
    await page.click("#ai-open");
    await inEditor();
    await page.waitForFunction(() => document.getElementById("setting-title").value === "THE LIGHTHOUSE");
    check(asked.length === 0, "with nothing kept in the browser it opens without asking");
    check(new URL(page.url()).search === "", "the address is left clean, so a reload doesn't open it again");
    const said = await text("#result");
    check(/Opened the AI adventure THE LIGHTHOUSE/.test(said) && said.includes(`One way to finish it: ${MADE.walkthrough.join(", ")}`),
          "the editor says what it opened and gives the solution", said);
    check(await page.inputValue("#setting-author") === "AI SKETCH" && await page.locator("#room-list li").count() === 7,
          "with its rooms and settings in place");
    check(await stored("c64-adventure-maker:sketch") === null, "once opened, it is no longer waiting on the front page");
    await page.reload();
    await inEditor();
    check(await title() === "THE LIGHTHOUSE", "a reload carries on with it");

    await home("ready");
    check(await page.isHidden("#ai-made"), "the front page no longer shows it as waiting");
    check(await page.isVisible("#continue") && await text("#continue") === "Continue “THE LIGHTHOUSE”",
          "and offers to continue it: unlike a sample, it is kept as the visitor's own work");

    // ---- over work that is already there
    ai.made = { status: 200, body: NOTED };
    await page.fill("#ai-idea", "");
    await page.click("#ai-go");
    await page.waitForSelector("#ai-made:not([hidden])");
    check(ai.posts[1].body === JSON.stringify({ idea: "" }), "an empty idea is allowed (Claude is told to surprise)");
    check(await page.isVisible("#ai-notes") && await text("#ai-notes") === "Room 8 (ISLAND) can never be reached.",
          "things the check found worth a look are listed", await text("#ai-notes"));
    yes = false;
    await page.click("#ai-open");
    await inEditor();
    check(asked.length === 1 && /Replace “THE LIGHTHOUSE”/.test(asked[0]),
          "opening a second one over kept work asks first", asked.join("|"));
    check(/Kept “THE LIGHTHOUSE”/.test(await text("#result")) && await page.locator("#room-list li").count() === 7,
          "answering no keeps the work");
    check(await stored("c64-adventure-maker:sketch") !== null, "and the new adventure is still waiting, not lost");
    await home("ready");
    check(await page.isVisible("#ai-made"), "the front page still offers it");
    yes = true;
    await page.click("#ai-open");
    await inEditor();
    await page.waitForFunction(() => document.querySelectorAll("#room-list li").length === 8);
    check(asked.length === 2 && /Room 8 \(ISLAND\) can never be reached/.test(await text("#result")),
          "answering yes opens it, with its notes shown in the editor");

    // ---- nothing waiting
    await page.goto(`${base}/editor.html?sketch=1`);
    await inEditor();
    await page.waitForSelector('#result[data-kind="error"]');
    check(/no AI adventure waiting/.test(await text("#result")) && await page.locator("#room-list li").count() === 8
          && asked.length === 2,
          "asking for an AI adventure when none is waiting reports that and changes nothing");

    // ---- when it goes wrong
    await home("ready");
    ai.made = { status: 502, body: { error: "failed_checks", left: 24,
                message: "The AI's adventure didn't pass its checks this time. Try again." } };
    await page.fill("#ai-idea", "x");
    await page.click("#ai-go");
    await page.waitForSelector("#ai-error:not([hidden])");
    check(await text("#ai-error") === "The AI's adventure didn't pass its checks this time. Try again."
          && await page.isHidden("#ai-made") && await page.isEnabled("#ai-go")
          && await text("#ai-left") === "24 left today" && await page.inputValue("#ai-idea") === "x",
          "a failure shows the function's message, keeps the idea, and lets the visitor try again");

    ai.made = { status: 200, body: MADE };
    await page.click("#ai-go");
    await page.waitForSelector("#ai-made:not([hidden])");
    check(await page.isHidden("#ai-error"), "a success after a failure clears the message");

    ai.made = { status: 429, body: { error: "used_up", left: 0,
                message: "Today's AI adventures are all used up. Come back tomorrow, or open one of the samples." } };
    await page.click("#ai-go");
    await page.waitForSelector('#ai[data-state="off"]');
    check(/all used up/.test(await text("#ai-off")) && await page.isHidden("#ai-form")
          && await page.isVisible("#ai-made"),
          "when the last one has gone the box is withdrawn, and the adventure already made stays");

    ai.status = { available: true, left: 5, cap: 30 };
    await home("ready");
    ai.made = null;
    await page.click("#ai-go");
    await page.waitForSelector("#ai-error:not([hidden])");
    check(/couldn't be reached/.test(await text("#ai-error")) && await page.isEnabled("#ai-go"),
          "a dropped connection is reported plainly");

    // ---- on a phone
    const phoneContext = await browser.newContext({ viewport: { width: 390, height: 844 } });
    await wire(phoneContext);
    const phone = await phoneContext.newPage();
    await phone.goto(`${base}/`);
    await phone.waitForSelector('#ai[data-state="ready"]');
    await phone.evaluate((made) => localStorage.setItem("c64-adventure-maker:sketch", JSON.stringify(made)), NOTED);
    await phone.reload();
    await phone.waitForSelector("#ai-made:not([hidden])");
    await phone.click("#ai-made summary");
    const over = await phone.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    check(over === 0, "the card fits a phone's width with an adventure and its solution showing", `${over}px too wide`);
    if (shots) await phone.screenshot({ path: path.join(shots, "ai-phone.png"), fullPage: true });
  } catch (err) {
    failed++;
    console.log(`FAIL  the test stopped: ${err.stack || err}`);
  } finally {
    await browser.close();
    server.close();
  }
  console.log(failed ? `${failed} check(s) failed` : "all checks passed");
  process.exit(failed ? 1 : 0);
});
