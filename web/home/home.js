// The front page: what's kept in this browser, and the sample adventures.
// Opening anything is a plain link to the editor, which does the work:
//   editor.html             carry on with the adventure kept in this browser
//   editor.html?new=1       a blank adventure
//   editor.html?game=<id>   the sample games/<id>.json
//   editor.html?sketch=1    the AI-made adventure waiting in this browser

const STORAGE_KEY = "c64-adventure-maker:game";            // as in editor/app.js
const UNTOUCHED_KEY = "c64-adventure-maker:untouched";

/** The adventure kept in this browser, if there is one worth going back to. */
function keptAdventure() {
  try {
    const stored = localStorage.getItem(STORAGE_KEY);
    if (!stored || localStorage.getItem(UNTOUCHED_KEY) === "1") return null;
    const title = JSON.parse(stored)?.settings?.title;
    return { title: typeof title === "string" && title.trim() ? title.trim() : "your adventure" };
  } catch {
    return null;        // storage blocked or damaged: nothing to continue
  }
}

function showContinue() {
  const kept = keptAdventure();
  const link = document.getElementById("continue");
  if (!kept) return;
  link.textContent = `Continue “${kept.title}”`;
  link.hidden = false;
}

function sampleCard(sample) {
  const li = document.createElement("li");
  const title = document.createElement("h4");
  title.textContent = sample.title;
  const size = document.createElement("p");
  size.className = "size";
  size.textContent = `${sample.rooms} rooms · ${sample.objects} objects`;
  const blurb = document.createElement("p");
  blurb.className = "blurb";
  blurb.textContent = sample.blurb;
  const open = document.createElement("a");
  open.className = "button";
  open.href = `editor.html?game=${encodeURIComponent(sample.id)}`;
  open.textContent = "Open in the editor";
  open.setAttribute("aria-label", `Open ${sample.title} in the editor`);
  li.append(title, size, blurb, open);
  return li;
}

async function showSamples() {
  const list = document.getElementById("samples");
  try {
    const response = await fetch("games/index.json");
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const samples = await response.json();
    list.replaceChildren(...samples.map(sampleCard));
    list.dataset.state = "ready";
  } catch {
    list.replaceChildren(Object.assign(document.createElement("li"), {
      className: "quiet",
      textContent: "The samples couldn't be loaded. You can still start a blank adventure.",
    }));
    list.dataset.state = "failed";
  }
}

// ------------------------------------------------------- the AI option --
// A small server piece (functions/ in the repository) asks Claude for an
// adventure, checks it by playing it, and counts each request against a
// daily cap shared by all visitors. Until that piece is published, or when
// it can't be reached, the card just says the option isn't available.

const AI_URL = "https://us-central1-c64-adventure-maker.cloudfunctions.net/sketch";
const SKETCH_KEY = "c64-adventure-maker:sketch";           // as in editor/app.js
const $ = (id) => document.getElementById(id);

function aiState(state) {
  $("ai").dataset.state = state;
  $("ai-off").hidden = state !== "off" && state !== "checking";
  $("ai-form").hidden = state !== "ready" && state !== "working";
  $("ai-working").hidden = state !== "working";
  $("ai-go").disabled = state !== "ready";
  $("ai-idea").disabled = state === "working";
}

function aiLeft(left, cap) {
  if (typeof left !== "number") return;
  $("ai-left").textContent = cap ? `${left} of today's ${cap} left, shared by all visitors`
                                 : `${left} left today`;
  if (left <= 0) {
    $("ai-off").textContent = "Today's AI adventures are all used up. Come back tomorrow, "
                            + "or open one of the samples.";
    aiState("off");
  }
}

function aiTrouble(message) {
  $("ai-error").textContent = message;
  $("ai-error").hidden = !message;
}

/** The AI adventure made here and not yet opened in the editor. */
function waitingSketch() {
  try {
    const made = JSON.parse(localStorage.getItem(SKETCH_KEY));
    return made && made.game && made.game.settings && made.game.rooms ? made : null;
  } catch {
    return null;
  }
}

function showSketch() {
  const made = waitingSketch();
  $("ai-made").hidden = !made;
  if (!made) return;
  const rooms = Object.keys(made.game.rooms).length;
  const objects = Object.keys(made.game.objects || {}).length;
  const moves = (made.walkthrough || []).length;
  $("ai-made-title").textContent = made.game.settings.title;
  $("ai-made-size").textContent = `${rooms} rooms · ${objects} objects`
    + (moves ? ` · checked: it can be finished, in ${moves} commands` : "");
  const notes = $("ai-notes");
  notes.replaceChildren(...(made.notes || []).map(
    (note) => Object.assign(document.createElement("li"), { textContent: note })));
  notes.hidden = !notes.children.length;
  $("ai-solution").textContent = (made.walkthrough || []).join(", ");
}

async function aiCheck() {
  try {
    const response = await fetch(AI_URL, { signal: AbortSignal.timeout(10000) });
    const said = await response.json();
    if (!response.ok || !said.available) throw new Error("off");
    aiState("ready");
    aiLeft(said.left, said.cap);
  } catch {
    aiState("off");
  }
}

async function aiSketch(event) {
  event.preventDefault();
  if ($("ai-go").disabled) return;
  aiTrouble("");
  aiState("working");
  const started = Date.now();
  const clock = setInterval(() => {
    $("ai-clock").textContent = `(${Math.round((Date.now() - started) / 1000)} s)`;
  }, 1000);
  try {
    const response = await fetch(AI_URL, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ idea: $("ai-idea").value }),
    });
    const said = await response.json().catch(() => ({}));
    aiState("ready");
    if (!response.ok) {
      aiTrouble(said.message || "The AI couldn't make an adventure this time. Try again.");
    } else {
      try {
        localStorage.setItem(SKETCH_KEY, JSON.stringify(
          { game: said.game, walkthrough: said.walkthrough, notes: said.notes }));
        showSketch();
        $("ai-open").focus();
      } catch {
        aiTrouble("The adventure was made, but this browser wouldn't keep it. "
                + "Allow site storage and try again.");
      }
    }
    aiLeft(said.left);
  } catch {
    aiState("ready");
    aiTrouble("The AI couldn't be reached. Check your connection and try again.");
  } finally {
    clearInterval(clock);
    $("ai-clock").textContent = "";
  }
}

$("ai-form").addEventListener("submit", aiSketch);
showContinue();
showSamples();
showSketch();
aiCheck();
// Coming back with the Back button shows the page as it was; refresh the offer.
window.addEventListener("pageshow", (e) => { if (e.persisted) { showContinue(); showSketch(); } });
