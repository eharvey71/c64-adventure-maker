// The front page: what's kept in this browser, and the sample adventures.
// Opening anything is a plain link to the editor, which does the work:
//   editor.html             carry on with the adventure kept in this browser
//   editor.html?new=1       a blank adventure
//   editor.html?game=<id>   the sample games/<id>.json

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

showContinue();
showSamples();
// Coming back with the Back button shows the page as it was; refresh the offer.
window.addEventListener("pageshow", (e) => { if (e.persisted) showContinue(); });
