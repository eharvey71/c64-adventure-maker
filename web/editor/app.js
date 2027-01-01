// The web editor's screens. The game is the same JSON the desktop editor
// opens and saves; every build goes through the desktop's Python (python.js).

import {
  startPython, buildText, buildGraphical, capacity, responsesReport, importScene, scenePreview,
  playerStart, playerCommand, playerPicture, mapData,
} from "./python.js";
import { playOnC64 } from "./emulator.js";

const STORAGE_KEY = "c64-adventure-maker:game";
// Set while the kept adventure is exactly as it was opened (a sample, a file,
// a blank one): replacing it then loses nothing. Any edit clears it. The
// front page (home/home.js) reads both keys.
const UNTOUCHED_KEY = "c64-adventure-maker:untouched";
const SKETCH_KEY = "c64-adventure-maker:sketch";   // an AI-made adventure from the front page
const DIRECTIONS = ["N", "S", "E", "W"];

const newGame = () => ({
  settings: { title: "New Adventure", author: "", version: "1.0", startroom: 1, maxscore: 100 },
  rooms: { "1": { name: "Start", description: "You are here.", exits: [0, 0, 0, 0], scene_id: null } },
  objects: {},
  vocabulary: { NORTH: ["N"], SOUTH: ["S"], EAST: ["E"], WEST: ["W"] },
  messages: {},
  responses: [],
  scenes: {},
});

let game = newGame();
let selectedRoom = null;
let selectedObject = null;
let selectedScene = null;
const $ = (id) => document.getElementById(id);

// ------------------------------------------------------------------ data --

/** Fill in anything an older or hand-edited file leaves out, as the desktop does. */
function normalise(data) {
  if (!data || typeof data !== "object" || Array.isArray(data)) {
    throw new Error("that file isn't an adventure (expected a JSON object)");
  }
  const g = data;
  g.settings = g.settings && typeof g.settings === "object" ? g.settings : {};
  for (const key of ["rooms", "objects", "vocabulary", "messages", "scenes"]) {
    if (!g[key] || typeof g[key] !== "object" || Array.isArray(g[key])) g[key] = {};
  }
  if (!Array.isArray(g.responses)) g.responses = [];
  for (const [word, syns] of Object.entries(g.vocabulary)) {
    if (!Array.isArray(syns)) g.vocabulary[word] = [String(syns)];
  }
  for (const room of Object.values(g.rooms)) {
    const exits = Array.isArray(room.exits) ? room.exits : [];
    room.exits = [0, 1, 2, 3].map((i) => Number.parseInt(exits[i], 10) || 0);
    if (room.name === undefined) room.name = "";
    if (room.description === undefined) room.description = "";
    if (room.scene_id === undefined) room.scene_id = null;
  }
  for (const [id, obj] of Object.entries(g.objects)) {
    if (!obj || typeof obj !== "object") g.objects[id] = {};
    const o = g.objects[id];
    if (o.name === undefined) o.name = id;
    if (o.start_room === undefined) o.start_room = 1;
    if (o.description === undefined) o.description = "";
    if (o.properties === undefined) o.properties = "";
  }
  return g;
}

/** Room IDs in the desktop's order: numeric ones by value, others after. */
function roomIds() {
  return Object.keys(game.rooms).sort((a, b) => {
    const na = Number.isInteger(+a) ? +a : 999, nb = Number.isInteger(+b) ? +b : 999;
    return na - nb || a.localeCompare(b);
  });
}

/** Scene IDs in the desktop's order: alphabetical. */
function sceneIds() {
  return Object.keys(game.scenes).sort();
}

/** Object IDs in the desktop's order: alphabetical. */
function objectIds() {
  return Object.keys(game.objects).sort();
}

/** A whole number from a text field, or `fallback` while it's mid-edit. */
function intField(text, fallback) {
  const t = String(text).trim();
  return /^-?\d+$/.test(t) ? Number.parseInt(t, 10) : fallback;
}

function slugify(title) {
  return String(title || "game").toLowerCase().replace(/[^a-z0-9]+/g, "_")
    .replace(/^_+|_+$/g, "") || "game";
}

// --------------------------------------------------------------- storage --

function saveLocally() {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(game));
    $("saved-note").textContent = "Saved in this browser";
  } catch {
    $("saved-note").textContent = "Couldn't save in this browser — use Save to keep your work";
  }
}

function markUntouched(untouched) {
  try {
    if (untouched) localStorage.setItem(UNTOUCHED_KEY, "1");
    else localStorage.removeItem(UNTOUCHED_KEY);
  } catch { /* storage blocked: there is nothing kept to protect */ }
}

/** Is there an adventure kept in this browser that has been edited? */
function keptWorkWouldBeLost() {
  try {
    return localStorage.getItem(STORAGE_KEY) !== null
        && localStorage.getItem(UNTOUCHED_KEY) !== "1";
  } catch {
    return false;
  }
}

let saveTimer = null;
function changed() {
  markUntouched(false);
  refreshCapacity();
  $("saved-note").textContent = "Saving…";
  clearTimeout(saveTimer);
  saveTimer = setTimeout(saveLocally, 300);
}

function restore() {
  try {
    const stored = localStorage.getItem(STORAGE_KEY);
    if (stored) return normalise(JSON.parse(stored));
  } catch { /* a damaged or blocked store just means a fresh game */ }
  return null;
}

function download(name, bytes, type) {
  const url = URL.createObjectURL(new Blob([bytes], { type }));
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** The desktop's counters against the text engine's limits. */
function refreshCapacity() {
  const counts = capacity(game);
  for (const el of document.querySelectorAll("[data-capacity]")) {
    const c = counts && counts[el.dataset.capacity];
    el.textContent = c ? c.text : "";
    el.dataset.over = String(Boolean(c && c.over));
  }
}

/** Up and down move through a list, as in a desktop list box. */
function wireListKeys(listId, ids, current, select) {
  $(listId).addEventListener("keydown", (e) => {
    if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
    e.preventDefault();
    const all = ids();
    const at = all.indexOf(current());
    const next = all[Math.min(all.length - 1, Math.max(0, at + (e.key === "ArrowDown" ? 1 : -1)))];
    if (next) select(next);
  });
}

// -------------------------------------------------------------- settings --

const SETTINGS = [
  ["title", "text"], ["author", "text"], ["startroom", "int"],
  ["maxscore", "int"], ["winmessage", "text"],
];

function renderSettings() {
  for (const [key] of SETTINGS) {
    const input = $(`setting-${key}`);
    const value = game.settings[key];
    input.value = value === undefined || value === null ? "" : value;
  }
}

function wireSettings() {
  for (const [key, kind] of SETTINGS) {
    $(`setting-${key}`).addEventListener("input", (e) => {
      game.settings[key] = kind === "int"
        ? intField(e.target.value, game.settings[key] ?? 0)
        : e.target.value;
      changed();
    });
  }
}

// ----------------------------------------------------------------- rooms --

function renderRoomList() {
  const list = $("room-list");
  list.replaceChildren();
  for (const id of roomIds()) {
    const li = document.createElement("li");
    li.setAttribute("role", "option");
    li.dataset.id = id;
    li.tabIndex = -1;
    li.textContent = `${id}: ${game.rooms[id].name}`;
    li.setAttribute("aria-selected", String(id === selectedRoom));
    li.addEventListener("click", () => selectRoom(id));
    list.append(li);
  }
}

function selectRoom(id) {
  selectedRoom = id in game.rooms ? id : null;
  renderRoomList();
  renderRoomDetails();
}

function renderRoomDetails() {
  const room = selectedRoom && game.rooms[selectedRoom];
  $("room-details").hidden = !room;
  $("room-empty").hidden = Boolean(room);
  if (!room) return;
  $("room-id").textContent = selectedRoom;
  $("room-name").value = room.name;
  $("room-description").value = room.description;
  DIRECTIONS.forEach((d, i) => { $(`room-exit-${d}`).value = room.exits[i]; });
  renderRoomScenePicker(room);
}

function renderRoomScenePicker(room) {
  const select = $("room-scene");
  const option = (value, label) => {
    const o = document.createElement("option");
    o.value = value;
    o.textContent = label;
    return o;
  };
  select.replaceChildren(option("", "(none)"));
  for (const sid of sceneIds()) {
    const name = game.scenes[sid].name;
    select.append(option(sid, name ? `${sid}   ${name}` : sid));
  }
  // Keep a link to a scene that's gone, rather than silently dropping it.
  if (room.scene_id && !(room.scene_id in game.scenes)) {
    select.append(option(room.scene_id, `${room.scene_id} (missing)`));
  }
  select.value = room.scene_id ?? "";
}

function wireRooms() {
  $("room-name").addEventListener("input", (e) => {
    game.rooms[selectedRoom].name = e.target.value;
    const li = $("room-list").querySelector(`[data-id="${CSS.escape(selectedRoom)}"]`);
    if (li) li.textContent = `${selectedRoom}: ${e.target.value}`;
    changed();
  });
  $("room-description").addEventListener("input", (e) => {
    game.rooms[selectedRoom].description = e.target.value;
    changed();
  });
  DIRECTIONS.forEach((d, i) => {
    $(`room-exit-${d}`).addEventListener("input", (e) => {
      const exits = game.rooms[selectedRoom].exits;
      exits[i] = Math.max(0, intField(e.target.value, exits[i]));
      changed();
    });
  });
  $("room-scene").addEventListener("change", (e) => {
    game.rooms[selectedRoom].scene_id = e.target.value || null;
    changed();
  });
  $("room-add").addEventListener("click", () => {
    const numeric = Object.keys(game.rooms).map(Number).filter(Number.isInteger);
    const id = String(numeric.length ? Math.max(...numeric) + 1 : 1);
    game.rooms[id] = { name: `Room ${id}`, description: "", exits: [0, 0, 0, 0], scene_id: null };
    changed();
    selectRoom(id);
    $("room-name").focus();
  });
  $("room-delete").addEventListener("click", () => {
    if (!selectedRoom || !confirm(`Delete room ${selectedRoom}?`)) return;
    delete game.rooms[selectedRoom];
    changed();
    selectRoom(null);
  });
  wireListKeys("room-list", roomIds, () => selectedRoom, selectRoom);
}

// --------------------------------------------------------------- objects --

function renderObjectList() {
  const list = $("object-list");
  list.replaceChildren();
  for (const id of objectIds()) {
    const li = document.createElement("li");
    li.setAttribute("role", "option");
    li.dataset.id = id;
    li.textContent = `${id}: ${game.objects[id].name}`;
    li.setAttribute("aria-selected", String(id === selectedObject));
    li.addEventListener("click", () => selectObject(id));
    list.append(li);
  }
}

function selectObject(id) {
  selectedObject = id in game.objects ? id : null;
  renderObjectList();
  renderObjectDetails();
}

function objectNote(text) {
  $("object-id-note").textContent = text;
  $("object-id-note").hidden = !text;
}

function renderObjectDetails() {
  const obj = selectedObject && game.objects[selectedObject];
  $("object-details").hidden = !obj;
  $("object-empty").hidden = Boolean(obj);
  objectNote("");
  if (!obj) return;
  $("object-id").value = selectedObject;
  $("object-name").value = obj.name;
  $("object-room").value = obj.start_room;
  $("object-description").value = obj.description;
  $("object-properties").value = obj.properties;
}

/** How many responses mention `word` as a whole word. */
function responsesUsing(word) {
  const re = new RegExp(`(^|[^A-Z0-9_])${word}([^A-Z0-9_]|$)`, "i");
  return game.responses.filter((r) =>
    ["command", "condition", "action"].some((k) => re.test(String(r[k] ?? "")))).length;
}

/** Rename an object, keeping its place in the file. Returns an error or "". */
function renameObject(from, to) {
  if (!/^[A-Z0-9_]+$/.test(to)) return "An ID is one word: letters, digits or _.";
  if (to !== from && to in game.objects) return `There is already an object called ${to}.`;
  game.objects = Object.fromEntries(Object.entries(game.objects)
    .map(([k, v]) => [k === from ? to : k, v]));
  return "";
}

function wireObjects() {
  $("object-id").addEventListener("change", (e) => {
    const from = selectedObject;
    const to = e.target.value.trim().toUpperCase();
    if (to === from) { e.target.value = from; return; }
    const error = renameObject(from, to);
    if (error) {
      e.target.value = from;
      objectNote(error);
      return;
    }
    changed();
    selectObject(to);
    const n = responsesUsing(from);
    if (n) objectNote(`${n} response${n > 1 ? "s" : ""} still say${n > 1 ? "" : "s"} ${from}. Change them in Responses.`);
  });
  const field = (id, key, read = (v) => v) => {
    $(id).addEventListener("input", (e) => {
      const obj = game.objects[selectedObject];
      obj[key] = read(e.target.value, obj[key]);
      if (key === "name") {
        const li = $("object-list").querySelector(`[data-id="${CSS.escape(selectedObject)}"]`);
        if (li) li.textContent = `${selectedObject}: ${obj.name}`;
      }
      changed();
    });
  };
  field("object-name", "name");
  field("object-room", "start_room", (v, old) => Math.max(0, intField(v, old)));
  field("object-description", "description", (v) => v.trim());
  field("object-properties", "properties");
  $("object-add").addEventListener("click", () => {
    let n = Object.keys(game.objects).length + 1;
    while (`OBJ${n}` in game.objects) n++;
    const id = `OBJ${n}`;
    game.objects[id] = { name: `Object ${id}`, start_room: 1, description: "", properties: "" };
    changed();
    selectObject(id);
    $("object-id").focus();
    $("object-id").select();
  });
  $("object-delete").addEventListener("click", () => {
    if (!selectedObject || !confirm(`Delete ${selectedObject}?`)) return;
    delete game.objects[selectedObject];
    changed();
    selectObject(null);
  });
  wireListKeys("object-list", objectIds, () => selectedObject, selectObject);
}

// ---------------------------------------------------------------- scenes --

const CROP_ROWS = 96, CROP_MAX = 104, CROP_STEP = 8, CROP_CENTERED = 48;

/** As the desktop's normalize_crop_offset: a legal, cell-aligned band start. */
function snapCrop(value) {
  const v = Math.max(0, Math.min(CROP_MAX, Math.trunc(Number(value)) || 0));
  return v - (v % CROP_STEP);
}

/** A scene's band, defaulting as the desktop does when the file has none. */
const sceneCrop = (scene) => snapCrop(scene.crop_offset ?? 0);

function renderSceneList() {
  const list = $("scene-list");
  list.replaceChildren();
  for (const sid of sceneIds()) {
    const li = document.createElement("li");
    li.setAttribute("role", "option");
    li.dataset.id = sid;
    const name = game.scenes[sid].name;
    li.textContent = name ? `${sid}: ${name}` : sid;
    li.setAttribute("aria-selected", String(sid === selectedScene));
    li.addEventListener("click", () => selectScene(sid));
    list.append(li);
  }
}

function selectScene(sid) {
  selectedScene = sid in game.scenes ? sid : null;
  renderSceneList();
  renderSceneDetails();
}

function roomsUsing(sid) {
  return roomIds().filter((rid) => game.rooms[rid].scene_id === sid);
}

function renderSceneDetails() {
  const scene = selectedScene && game.scenes[selectedScene];
  $("scene-details").hidden = !scene;
  $("scene-empty").hidden = Boolean(scene);
  if (!scene) return;
  $("scene-id").textContent = selectedScene;
  $("scene-name").value = scene.name ?? "";
  const crop = sceneCrop(scene);
  $("scene-band").value = crop;
  $("scene-band-label").textContent = `rows ${crop}-${crop + CROP_ROWS - 1} of 200`;
  const used = roomsUsing(selectedScene);
  $("scene-usage").textContent = used.length
    ? "Used by: " + used.map((rid) => `${rid} (${game.rooms[rid].name})`).join(", ")
    : "Not yet attached to any room.";
  drawScenePreview();
}

let previewToken = 0;
async function drawScenePreview() {
  if ($("tab-scenes").hidden) return;          // drawn when the tab opens
  const token = ++previewToken;
  const canvas = $("scene-preview");
  const ctx = canvas.getContext("2d");
  const scene = game.scenes[selectedScene];
  canvas.dataset.state = "drawing";
  try {
    const rgb = await scenePreview(scene.koala_b64 ?? "", sceneCrop(scene));
    if (token !== previewToken) return;          // a newer preview took over
    const img = ctx.createImageData(160, 200);
    for (let i = 0, j = 0; i < rgb.length; i += 3, j += 4) {
      img.data[j] = rgb[i]; img.data[j + 1] = rgb[i + 1]; img.data[j + 2] = rgb[i + 2];
      img.data[j + 3] = 255;
    }
    ctx.putImageData(img, 0, 0);
    canvas.dataset.state = "ready";
  } catch (err) {
    if (token !== previewToken) return;
    ctx.clearRect(0, 0, 160, 200);
    canvas.dataset.state = "error";
    showResult("error", `Couldn't show scene ${selectedScene}.`, [String(err.message || err)]);
  }
}

function setCrop(value) {
  const scene = game.scenes[selectedScene];
  const crop = snapCrop(value);
  if (crop === sceneCrop(scene) && scene.crop_offset !== undefined) return;
  scene.crop_offset = crop;
  changed();
  renderSceneDetails();
}

function wireScenes() {
  $("scene-name").addEventListener("input", (e) => {
    game.scenes[selectedScene].name = e.target.value;
    const li = $("scene-list").querySelector(`[data-id="${CSS.escape(selectedScene)}"]`);
    if (li) li.textContent = e.target.value ? `${selectedScene}: ${e.target.value}` : selectedScene;
    changed();
  });
  $("scene-band").addEventListener("input", (e) => setCrop(e.target.value));
  $("scene-center").addEventListener("click", () => setCrop(CROP_CENTERED));
  $("scene-import").addEventListener("click", () => $("scene-file").click());
  $("scene-file").addEventListener("change", async (e) => {
    const file = e.target.files[0];
    e.target.value = "";
    if (!file) return;
    const result = await importScene(game.scenes, file.name, new Uint8Array(await file.arrayBuffer()));
    if (!result.ok) {
      showResult("error", `Couldn't read ${file.name} as a Koala image.`, [result.error]);
      return;
    }
    game.scenes[result.sid] = result.scene;
    changed();
    selectScene(result.sid);
    renderRoomDetails();
    showResult("info", `Imported ${file.name} as scene ${result.sid}.`);
  });
  $("scene-delete").addEventListener("click", () => {
    if (!selectedScene) return;
    const used = roomsUsing(selectedScene);
    const question = used.length
      ? `Scene ${selectedScene} is used by ${used.length} room(s): ${used.join(", ")}.\n\n`
        + "Deleting will clear the scene from those rooms. Continue?"
      : `Delete scene ${selectedScene}?`;
    if (!confirm(question)) return;
    for (const rid of used) game.rooms[rid].scene_id = null;
    delete game.scenes[selectedScene];
    changed();
    selectScene(null);
    renderRoomDetails();
  });
  wireListKeys("scene-list", sceneIds, () => selectedScene, selectScene);
}

// ------------------------------------------------------------------- map --
// Where rooms go and which are joined comes from the desktop's map_layout
// and map_links. Positions last while the page is open and aren't saved in
// the game file, as on the desktop.

const SVG_NS = "http://www.w3.org/2000/svg";
const OPPOSITE = [1, 0, 3, 2];           // N<->S, E<->W
const MAP_MARGIN = 80;
let mapPositions = {};                   // room id -> [x, y], the box's top-left
let mapBox = [130, 50];
let mapLinks = [];                       // [from, direction, to, twoWay]

function svgEl(name, attrs = {}) {
  const el = document.createElementNS(SVG_NS, name);
  for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
  return el;
}

/** Where a link leaves or reaches a box, for direction 0-3 (N S E W). */
function boxEdge(direction) {
  const [w, h] = mapBox;
  return [[w / 2, 0], [w / 2, h], [w, h / 2], [0, h / 2]][direction];
}

function renderMap() {
  if ($("tab-map").hidden) return;       // drawn when the tab opens
  const note = (text) => { $("map-note").textContent = text; $("map-note").hidden = !text; };
  const needLayout = Object.keys(mapPositions).length === 0;
  const data = mapData(game, needLayout);
  if (!data) {
    note("The map needs Python, which is still loading…");
    return;
  }
  note(Object.keys(game.rooms).length ? "" : "No rooms yet. Add one on the Rooms tab.");
  mapBox = data.box;
  mapLinks = data.links;
  if (data.positions) mapPositions = data.positions;
  for (const rid of Object.keys(mapPositions)) {
    if (!(rid in game.rooms)) delete mapPositions[rid];
  }
  // A room added since the last layout is parked to the right of the rest.
  for (const rid of Object.keys(game.rooms)) {
    if (rid in mapPositions) continue;
    const xs = Object.values(mapPositions).map((p) => p[0]);
    mapPositions[rid] = [(xs.length ? Math.max(...xs) : 60) + mapBox[0] + 80, 60];
  }
  drawMapRooms();
  drawMapLinks();
  sizeMap();
  $("map").dataset.state = "ready";
}

function drawMapLinks() {
  const group = $("map-links");
  group.replaceChildren();
  for (const [from, direction, to, twoWay] of mapLinks) {
    const a = mapPositions[from], b = mapPositions[to];
    if (!a || !b) continue;
    const [dx, dy] = boxEdge(direction), [ex, ey] = boxEdge(OPPOSITE[direction]);
    const line = svgEl("line", {
      x1: a[0] + dx, y1: a[1] + dy, x2: b[0] + ex, y2: b[1] + ey,
      class: twoWay ? "two-way" : "one-way",
    });
    line.dataset.from = from;
    line.dataset.to = to;
    if (!twoWay) line.setAttribute("marker-end", "url(#map-arrow)");
    group.append(line);
  }
}

/** Big enough for every box plus a margin, and never smaller than its frame. */
function sizeMap() {
  const frame = $("map-scroll");
  const all = Object.values(mapPositions);
  const w = Math.max(frame.clientWidth, ...all.map((p) => p[0] + mapBox[0] + MAP_MARGIN));
  const h = Math.max(frame.clientHeight, ...all.map((p) => p[1] + mapBox[1] + MAP_MARGIN));
  $("map").setAttribute("width", w);
  $("map").setAttribute("height", h);
}

function moveMapRoom(rid, x, y) {
  mapPositions[rid] = [Math.max(0, Math.round(x)), Math.max(0, Math.round(y))];
  const g = $("map-rooms").querySelector(`[data-id="${CSS.escape(rid)}"]`);
  g.setAttribute("transform", `translate(${mapPositions[rid][0]},${mapPositions[rid][1]})`);
  drawMapLinks();
  sizeMap();
}

function markMapRoom(rid) {
  for (const g of $("map-rooms").children) g.classList.toggle("selected", g.dataset.id === rid);
}

/** Leave the map for the Rooms screen, with this room open. */
function openRoomFromMap(rid) {
  showTab("tab-rooms");
  selectRoom(rid);
  $("room-name").focus();
}

function drawMapRooms() {
  const group = $("map-rooms");
  group.replaceChildren();
  const [w, h] = mapBox;
  for (const rid of roomIds()) {
    const room = game.rooms[rid];
    const [x, y] = mapPositions[rid];
    const g = svgEl("g", {
      class: rid === selectedRoom ? "room selected" : "room",
      transform: `translate(${x},${y})`,
      tabindex: 0,
      role: "button",
      "aria-label": `Room ${rid}: ${room.name}. Enter opens it. Arrow keys move it.`,
    });
    g.dataset.id = rid;
    g.append(svgEl("rect", { width: w, height: h, rx: 4 }));
    const badge = svgEl("text", { class: "rid", x: 8, y: 18 });
    badge.textContent = rid;
    const name = svgEl("text", { class: "name", x: w / 2, y: h / 2 + 9 });
    name.textContent = room.name.length > 14 ? room.name.slice(0, 13) + "…" : room.name;
    g.append(badge, name);

    // Drag to move; a press and release without moving opens the room.
    let drag = null;
    g.addEventListener("pointerdown", (e) => {
      if (e.button !== 0) return;
      drag = { x: e.clientX, y: e.clientY, from: mapPositions[rid], moved: false };
      g.setPointerCapture(e.pointerId);
      g.classList.add("dragging");
      markMapRoom(rid);
    });
    g.addEventListener("pointermove", (e) => {
      if (!drag) return;
      const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
      if (Math.abs(dx) > 2 || Math.abs(dy) > 2) drag.moved = true;
      if (drag.moved) moveMapRoom(rid, drag.from[0] + dx, drag.from[1] + dy);
    });
    const release = (e, open) => {
      if (!drag) return;
      const moved = drag.moved;
      drag = null;
      g.classList.remove("dragging");
      if (g.hasPointerCapture(e.pointerId)) g.releasePointerCapture(e.pointerId);
      if (open && !moved) openRoomFromMap(rid);
    };
    g.addEventListener("pointerup", (e) => release(e, true));
    g.addEventListener("pointercancel", (e) => release(e, false));
    g.addEventListener("keydown", (e) => {
      const step = { ArrowUp: [0, -10], ArrowDown: [0, 10], ArrowLeft: [-10, 0], ArrowRight: [10, 0] }[e.key];
      if (step) {
        e.preventDefault();
        moveMapRoom(rid, mapPositions[rid][0] + step[0], mapPositions[rid][1] + step[1]);
      } else if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        openRoomFromMap(rid);
      }
    });
    group.append(g);
  }
}

function wireMap() {
  $("map-auto").addEventListener("click", () => {
    mapPositions = {};
    renderMap();
  });
}

// ---------------------------------------------------------------- player --
// The desktop's game engine, run in the page's Python.

let playing = false;
let pictureRoom = null;      // the room whose picture is showing

/**
 * Show the current room's picture above the text, as the C64 does. It is
 * the picture the graphical disk gets; redrawn only on a change of room.
 */
async function showPlayerPicture(room) {
  if (room === pictureRoom) return;
  let picture;
  try {
    picture = await playerPicture();
  } catch (err) {                 // the game still plays without its picture
    console.error(err);
    $("player-picture-box").hidden = true;
    return;
  }
  const { caption, width, height, rgb } = picture;
  const canvas = $("player-picture");
  canvas.width = width;
  canvas.height = height;
  const img = new ImageData(width, height);
  for (let i = 0, j = 0; i < rgb.length; i += 3, j += 4) {
    img.data[j] = rgb[i]; img.data[j + 1] = rgb[i + 1]; img.data[j + 2] = rgb[i + 2]; img.data[j + 3] = 255;
  }
  canvas.getContext("2d").putImageData(img, 0, 0);
  $("player-picture-caption").textContent = caption;
  $("player-picture-box").hidden = false;
  pictureRoom = room;
}

function showPlayerState(state) {
  $("player-score").textContent = state.score;
  $("player-room").textContent = state.room;
  $("player-inventory").textContent = state.inventory.length ? state.inventory.join("\n") : "(empty)";
  $("player-debug-log").textContent = state.debug.join("\n");
  $("player-debug-log").scrollTop = $("player-debug-log").scrollHeight;
}

/** A different game was opened: the one being played is no longer it. */
function resetPlayer() {
  playing = false;
  pictureRoom = null;
  $("player-picture-box").hidden = true;
  $("player-output").textContent = "";
  $("player-output").dataset.turns = "";
  for (const id of ["player-score", "player-inventory", "player-room"]) $(id).textContent = "—";
  $("player-debug-log").textContent = "";
}

async function startGame() {
  const out = $("player-output");
  out.textContent = "Starting…";
  out.dataset.turns = "";
  try {
    const { text, state } = await playerStart(game);
    out.textContent = text;
    showPlayerState(state);
    pictureRoom = null;                    // a new game: draw it afresh
    await showPlayerPicture(state.room);
    playing = true;
    out.dataset.turns = "0";
    $("player-command").focus();
  } catch (err) {
    playing = false;
    out.textContent = `The game couldn't start: ${err.message || err}`;
  }
}

async function sendCommand() {
  if (!playing) { await startGame(); return; }
  const input = $("player-command");
  const command = input.value.trim();
  if (!command) return;
  input.value = "";
  const out = $("player-output");
  try {
    const { text, state } = await playerCommand(command);
    out.textContent += text;
    showPlayerState(state);
    await showPlayerPicture(state.room);
  } catch (err) {
    out.textContent += `\n> ${command}\nThat command stopped the game engine: ${err.message || err}\n`;
  }
  out.scrollTop = out.scrollHeight;
  out.dataset.turns = String(Number(out.dataset.turns || 0) + 1);
}

function wirePlayer() {
  $("player-start").addEventListener("click", startGame);
  $("player-restart").addEventListener("click", startGame);
  $("player-form").addEventListener("submit", (e) => { e.preventDefault(); sendCommand(); });
  $("player-debug").addEventListener("click", (e) => {
    const on = e.currentTarget.getAttribute("aria-pressed") !== "true";
    e.currentTarget.setAttribute("aria-pressed", String(on));
    $("player-debug-panel").hidden = !on;
  });
}

// ----------------------------------------------------- vocabulary/messages --
// Plain text, one entry per line, read exactly as the desktop reads it.

function parseVocabulary(text) {
  const vocab = {};
  for (const line of text.trim().split("\n")) {
    const parts = line.split("=");
    if (parts.length !== 2) continue;
    vocab[parts[0].trim()] = parts[1].split(",").map((w) => w.trim());
  }
  return vocab;
}

function parseMessages(text) {
  const msgs = {};
  for (const line of text.trim().split("\n")) {
    const at = line.indexOf("=");
    if (at < 0) continue;
    const key = line.slice(0, at).trim().toUpperCase();
    const value = line.slice(at + 1).trim();
    if (key && value) msgs[key] = value;
  }
  return msgs;
}

/** Read exactly as the desktop's parse_responses reads it. */
function parseResponses(text) {
  const out = [];
  for (const line of text.trim().split("\n")) {
    if (!line.trim() || !line.includes(":")) continue;
    const parts = line.split(":");
    if (parts.length < 3) continue;
    out.push({ command: parts[0].trim(), condition: parts[1].trim(),
               message: parts[2].trim(), action: (parts[3] ?? "").trim() });
  }
  return out;
}

const MARK_CLASS = { both: "both", "graphics only": "graphics", "not a response": "bad" };

/** The gutter marks and the report, from the desktop's responses_report. */
function refreshResponseReport() {
  const text = $("resp-text").value.replace(/\n+$/, "");
  const report = responsesReport(text, game);
  const gutter = $("resp-gutter");
  gutter.replaceChildren();
  if (!report) {
    $("resp-report").textContent = "Checking needs Python, which is still loading…";
    return;
  }
  for (const mark of report.marks) {
    const span = document.createElement("span");
    span.textContent = mark;
    if (mark) span.className = MARK_CLASS[mark] || "";
    gutter.append(span);
  }
  gutter.scrollTop = $("resp-text").scrollTop;
  $("resp-report").textContent = report.body;
}

function renderTextPanels() {
  $("vocab-text").value = Object.entries(game.vocabulary)
    .map(([w, syns]) => `${w}=${syns.join(",")}\n`).join("");
  $("messages-text").value = Object.entries(game.messages)
    .map(([k, v]) => `${k}=${v}`).join("\n");
  $("resp-text").value = game.responses
    .map((r) => `${r.command}:${r.condition}:${r.message}:${r.action}\n`).join("");
  refreshResponseReport();
}

function wireTextPanels() {
  $("vocab-text").addEventListener("input", (e) => {
    game.vocabulary = parseVocabulary(e.target.value);
    changed();
  });
  $("messages-text").addEventListener("input", (e) => {
    game.messages = parseMessages(e.target.value);
    changed();
  });
  $("resp-text").addEventListener("input", (e) => {
    game.responses = parseResponses(e.target.value);
    changed();
    refreshResponseReport();
  });
  $("resp-text").addEventListener("scroll", (e) => {
    $("resp-gutter").scrollTop = e.target.scrollTop;
  });
}

// ----------------------------------------------------------------- tabs --

function showTab(panelId) {
  for (const t of document.querySelectorAll('[role="tab"]')) {
    const on = t.getAttribute("aria-controls") === panelId;
    t.setAttribute("aria-selected", String(on));
    $(t.getAttribute("aria-controls")).hidden = !on;
  }
  // These depend on other screens, which may have changed meanwhile.
  if (panelId === "tab-responses") refreshResponseReport();
  if (panelId === "tab-scenes") renderSceneDetails();
  if (panelId === "tab-map") renderMap();
}

function wireTabs() {
  for (const tab of document.querySelectorAll('[role="tab"]')) {
    tab.addEventListener("click", () => showTab(tab.getAttribute("aria-controls")));
  }
}

// ------------------------------------------------------------ open/save --

function loadGame(data, source) {
  game = normalise(data);
  selectedRoom = roomIds()[0] ?? null;
  selectedObject = objectIds()[0] ?? null;
  selectedScene = sceneIds()[0] ?? null;
  resetPlayer();
  mapPositions = {};
  renderAll();
  saveLocally();
  markUntouched(true);
  showResult("info", `Opened ${source}.`);
}

/** The AI-made adventure the front page left in this browser, if any. */
function waitingSketch() {
  try {
    const made = JSON.parse(localStorage.getItem(SKETCH_KEY));
    return made && made.game && made.game.settings && made.game.rooms ? made : null;
  } catch {
    return null;
  }
}

/**
 * The front page's links: editor.html?new=1 starts a blank adventure,
 * editor.html?game=<id> opens the sample games/<id>.json, and
 * editor.html?sketch=1 opens the AI-made adventure the front page left in
 * this browser. Edited work kept in this browser is never replaced without
 * asking.
 */
async function openFromLink() {
  const params = new URLSearchParams(location.search);
  const sample = params.get("game");
  const sketch = params.has("sketch");
  if (sample === null && !params.has("new") && !sketch) return;
  // Drop the request from the address, so a reload carries on with the
  // adventure instead of starting it over.
  history.replaceState(null, "", location.pathname);
  const made = sketch ? waitingSketch() : null;
  if (sketch && !made) {
    // said before anything is asked: there is nothing to replace the work with
    showResult("error", "There is no AI adventure waiting in this browser. "
                      + "Make one on the front page.");
    return;
  }
  if (keptWorkWouldBeLost()) {
    const title = game.settings.title || "your adventure";
    if (!confirm(`Replace “${title}”, the adventure kept in this browser?\n\n`
                 + "To keep it, choose Cancel, then Save it to a file first.")) {
      showResult("info", `Kept “${title}”. Nothing was replaced.`);
      return;
    }
  }
  if (sketch) {
    loadGame(made.game, `the AI adventure ${made.game.settings.title}`);
    // Unlike a sample, this can't be had again: treat it as work to keep.
    markUntouched(false);
    try { localStorage.removeItem(SKETCH_KEY); } catch { /* nothing to clear */ }
    const way = (made.walkthrough || []).join(", ");
    showResult("info", `Opened the AI adventure ${game.settings.title}. `
                     + "It is a starting point: change anything you like.",
               (made.notes || []).concat(way ? [`One way to finish it: ${way}`] : []));
    return;
  }
  if (sample === null) {
    loadGame(newGame(), "a new adventure");
    return;
  }
  try {
    if (!/^[a-z0-9_]+$/.test(sample)) throw new Error("there is no sample by that name");
    const response = await fetch(`games/${sample}.json`);
    if (!response.ok) throw new Error("there is no sample by that name");
    const data = await response.json();
    loadGame(data, `the sample ${data?.settings?.title || sample}`);
  } catch (err) {
    showResult("error", `Couldn't open that sample: ${err.message}.`);
  }
}

function wireFiles() {
  $("file-new").addEventListener("click", () => {
    if (!confirm("Start a new adventure? Save first if you want to keep this one.")) return;
    loadGame(newGame(), "a new adventure");
  });
  $("file-open").addEventListener("click", () => $("file-input").click());
  $("file-input").addEventListener("change", async (e) => {
    const file = e.target.files[0];
    e.target.value = "";
    if (!file) return;
    try {
      loadGame(JSON.parse(await file.text()), file.name);
    } catch (err) {
      showResult("error", `Couldn't open ${file.name}: ${err.message}`);
    }
  });
  $("file-save").addEventListener("click", () => {
    download(`${slugify(game.settings.title)}.json`,
             JSON.stringify(game, null, 2), "application/json");
  });
}

// ---------------------------------------------------------------- builds --

function showResult(kind, message, notes = []) {
  const box = $("result");
  box.dataset.kind = kind;
  box.replaceChildren();
  const p = document.createElement("p");
  p.textContent = message;
  box.append(p);
  if (notes.length) {
    const ul = document.createElement("ul");
    for (const n of notes) {
      const li = document.createElement("li");
      li.textContent = n;
      ul.append(li);
    }
    box.append(ul);
  }
  box.hidden = false;
}

function wireBuilds() {
  const buttons = [$("build-text"), $("build-graphical"), $("play-c64")];
  // `deliver` takes the built disk's bytes and returns what to tell the user.
  // Resolves to "" or, if the disk couldn't be built, to why in one line.
  const run = async (label, build, deliver) => {
    buttons.forEach((b) => { b.disabled = true; });
    showResult("info", `Building the ${label} disk…`);
    const failed = (why) => {
      showResult("error", `The ${label} disk couldn't be built.`, [why]);
      return `The ${label} disk couldn't be built: ${why.split("\n")[0]}`;
    };
    try {
      const result = await build(game);
      if (!result.ok) return failed(result.error);
      showResult("ok", deliver(result.disk), result.notes);
      return "";
    } catch (err) {
      return failed(String(err.message || err));
    } finally {
      buttons.forEach((b) => { b.disabled = false; });
    }
  };
  const save = (label, fileName) => (disk) => {
    download(fileName, disk, "application/octet-stream");
    return `Your ${label} disk is ready: ${fileName}`;
  };
  $("build-text").addEventListener("click", () =>
    run("text", buildText, save("text", `${slugify(game.settings.title)}-text.d64`)));
  $("build-graphical").addEventListener("click", () =>
    run("graphical", buildGraphical, save("graphical", `${slugify(game.settings.title)}.d64`)));
  // Play on a C64 starts with the graphical disk; the panel can switch.
  const play = (kind) =>
    run(kind, kind === "text" ? buildText : buildGraphical, (disk) => {
      playOnC64({ disk, kind, title: game.settings.title, switchTo: play });
      return `The ${kind} disk was built and is playing on a C64.`;
    });
  $("play-c64").addEventListener("click", () => play("graphical"));
}

// ----------------------------------------------------------------- start --

function renderAll() {
  renderSettings();
  renderRoomList();
  renderRoomDetails();
  renderObjectList();
  renderObjectDetails();
  renderSceneList();
  renderSceneDetails();
  renderTextPanels();
  renderMap();
  refreshCapacity();
}

function start() {
  wireSettings();
  wireRooms();
  wireObjects();
  wireScenes();
  wirePlayer();
  wireMap();
  wireTextPanels();
  wireTabs();
  wireFiles();
  wireBuilds();
  game = restore() ?? newGame();
  selectedRoom = roomIds()[0] ?? null;
  selectedObject = objectIds()[0] ?? null;
  selectedScene = sceneIds()[0] ?? null;
  renderAll();
  openFromLink();
  // Python loads in the background, so the first build doesn't wait for it.
  startPython((msg) => { $("python-status").textContent = msg; })
    .then(() => {
      refreshCapacity();
      refreshResponseReport();
      renderMap();
      document.body.dataset.python = "ready";
    })
    .catch((e) => { $("python-status").textContent = `Python didn't load: ${e.message}`; });
}

start();
