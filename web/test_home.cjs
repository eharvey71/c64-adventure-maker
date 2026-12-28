// The front page, end to end in Chromium: the samples it offers, opening the
// editor blank or on a sample, and never replacing edited work unasked.
//
//   node web/test_home.cjs [screenshot-folder]
//
// Needs web/dist (bash web/build.sh).
const { chromium } = require("playwright");
const http = require("http");
const fs = require("fs");
const path = require("path");

const WEB = __dirname;
const DIST = path.join(WEB, "dist");
const shots = process.argv[2] ? path.resolve(process.argv[2]) : null;
const TYPES = { ".html": "text/html", ".js": "text/javascript", ".mjs": "text/javascript",
                ".css": "text/css", ".wasm": "application/wasm", ".json": "application/json",
                ".zip": "application/zip" };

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
    const context = await browser.newContext({ viewport: { width: 1200, height: 900 } });
    // The AI option's function is not part of this test (web/test_ai.cjs
    // covers it); unreachable, as it is before it has been published.
    await context.route("https://us-central1-c64-adventure-maker.cloudfunctions.net/**", (r) => r.abort());
    const page = await context.newPage();
    // What the page asks, and how this test answers the next question.
    const asked = [];
    let answer = true;
    page.on("dialog", async (d) => { asked.push(d.message()); if (answer) await d.accept(); else await d.dismiss(); });
    const missing = [];
    page.on("response", (r) => { if (r.status() >= 400) missing.push(r.url()); });

    const home = async () => {
      await page.goto(`${base}/`);
      await page.waitForSelector('#samples[data-state="ready"]');
    };
    const inEditor = () => page.waitForSelector("#room-list li");
    const title = () => page.inputValue("#setting-title");
    const result = () => page.textContent("#result");
    const index = JSON.parse(fs.readFileSync(path.join(DIST, "games", "index.json"), "utf8"));

    // ---- the page itself
    await home();
    check(await page.title() === "C64 Adventure Maker", "the front page opens at the site's root");
    const cards = page.locator("#samples li");
    check(index.length >= 4 && await cards.count() === index.length,
          `it offers all ${index.length} sample adventures`, String(await cards.count()));
    const shown = await cards.evaluateAll((els) => els.map((li) => ({
      title: li.querySelector("h4").textContent,
      size: li.querySelector(".size").textContent,
      href: li.querySelector("a").getAttribute("href"),
    })));
    const wrong = index.filter((s, i) => {
      const game = JSON.parse(fs.readFileSync(path.join(DIST, "games", `${s.id}.json`), "utf8"));
      return shown[i].title !== s.title || shown[i].href !== `editor.html?game=${s.id}`
        || shown[i].size !== `${Object.keys(game.rooms).length} rooms · ${Object.keys(game.objects).length} objects`;
    });
    check(wrong.length === 0, "each with its title, its real size and a link to open it",
          wrong.map((s) => s.id).join(","));
    check(await page.isHidden("#continue"), "a first visit is not offered anything to continue");
    check(await page.getAttribute(".desktop a.button", "href")
          === "https://github.com/eharvey71/c64-adventure-maker/archive/refs/heads/main.zip",
          "the desktop app's download points at the repository's zip");
    check(await page.locator(".desktop .steps li").count() === 5
          && /sh tools\/setup_compiler\.sh/.test(await page.textContent(".desktop .steps"))
          && /python3 adventure_editor_v7\.py/.test(await page.textContent(".desktop .steps")),
          "with the setup steps beside it");
    await page.waitForSelector('#ai[data-state="off"]');
    check(/Not available yet/.test(await page.textContent("#ai-off"))
          && await page.locator(".ai a:visible, .ai button:visible, .ai textarea:visible").count() === 0,
          "the AI option says it isn't available yet, and offers nothing to click");
    if (shots) await page.screenshot({ path: path.join(shots, "home.png"), fullPage: true });

    // ---- a blank adventure
    await page.click("#blank");
    await inEditor();
    check(await title() === "New Adventure" && asked.length === 0,
          "Start a blank adventure opens the editor on a new game, without asking anything");
    check(new URL(page.url()).search === "", "and the address is left clean, so a reload doesn't start over",
          page.url());
    await page.click("h1 a");
    await page.waitForSelector('#samples[data-state="ready"]');
    check(await page.isHidden("#continue"),
          "the editor's title leads back to the front page; an untouched game is not offered to continue");

    // ---- every sample opens
    const notOpened = [];
    for (const s of index) {
      await home();
      await page.click(`#samples a[href="editor.html?game=${s.id}"]`);
      await inEditor();
      await page.waitForFunction((t) => document.getElementById("setting-title").value === t, s.title.toUpperCase())
        .catch(() => {});
      const rooms = await page.locator("#room-list li").count();
      if (await title() !== s.title.toUpperCase() || rooms !== s.rooms
          || await result() !== `Opened the sample ${s.title.toUpperCase()}.`) {
        notOpened.push(`${s.id}: ${await title()}, ${rooms} rooms, ${await result()}`);
      }
    }
    check(notOpened.length === 0 && asked.length === 0,
          "every sample opens in the editor with its title and all its rooms, without asking",
          notOpened.join(" | ") || asked.join(" | "));
    if (shots) await page.screenshot({ path: path.join(shots, "home-sample-open.png") });

    // ---- edited work is protected
    await page.fill("#setting-title", "MY GAME");
    await page.waitForFunction(() => document.getElementById("saved-note").textContent === "Saved in this browser");
    await home();
    check(await page.isVisible("#continue") && await page.textContent("#continue") === "Continue “MY GAME”",
          "after an edit, the front page offers to continue that adventure by name",
          await page.textContent("#continue"));
    if (shots) await page.screenshot({ path: path.join(shots, "home-continue.png"), fullPage: true });
    await page.click("#continue");
    await inEditor();
    check(await title() === "MY GAME" && asked.length === 0, "Continue opens it as it was left");

    answer = false;                                   // say no to replacing it
    await home();
    await page.click('#samples a[href="editor.html?game=station_zero"]');
    await inEditor();
    await page.waitForSelector("#result:not([hidden])");
    check(asked.length === 1 && /Replace “MY GAME”/.test(asked[0]),
          "opening a sample over edited work asks first", asked.join(" | "));
    check(await title() === "MY GAME" && /Kept “MY GAME”/.test(await result()),
          "answering no keeps the work and says so", `${await title()} | ${await result()}`);
    await page.reload();
    await inEditor();
    check(await title() === "MY GAME" && asked.length === 1, "a reload after that neither asks again nor replaces it");

    await home();
    await page.click("#blank");
    await inEditor();
    await page.waitForSelector("#result:not([hidden])");
    check(asked.length === 2 && await title() === "MY GAME", "a blank adventure over edited work asks too");

    answer = true;                                    // now agree
    await home();
    await page.click('#samples a[href="editor.html?game=station_zero"]');
    await inEditor();
    await page.waitForFunction(() => document.getElementById("setting-title").value === "STATION ZERO");
    check(asked.length === 3 && await title() === "STATION ZERO", "answering yes opens the sample");
    await home();
    check(await page.isHidden("#continue"), "a freshly opened sample is not offered to continue");

    // ---- a sample that doesn't exist
    for (const bad of ["nope", "../example_castle", ""]) {
      await page.goto(`${base}/editor.html?game=${encodeURIComponent(bad)}`);
      await inEditor();
      await page.waitForSelector('#result[data-kind="error"]');
      check(await title() === "STATION ZERO" && /Couldn't open that sample/.test(await result()),
            `asking for the sample "${bad}" reports an error and changes nothing`, await result());
    }

    // ---- on a phone
    const phoneContext = await browser.newContext({ viewport: { width: 390, height: 844 } });
    await phoneContext.route("https://us-central1-c64-adventure-maker.cloudfunctions.net/**", (r) => r.abort());
    const phone = await phoneContext.newPage();
    await phone.goto(`${base}/`);
    await phone.waitForSelector('#samples[data-state="ready"]');
    const over = await phone.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    check(over === 0, "the front page fits a phone's width", `${over}px too wide`);
    if (shots) await phone.screenshot({ path: path.join(shots, "home-phone.png"), fullPage: true });

    const gone = missing.filter((u) => !/games\/(nope|\.\.)|games\/\.json|example_castle\.json$/.test(u));
    check(gone.length === 0, "nothing the pages ask for is missing", gone.join(" "));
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
