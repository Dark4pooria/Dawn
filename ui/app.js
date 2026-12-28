"use strict";
const $ = (id) => document.getElementById(id);
const inWindow = location.protocol === "file:";
const ready = !inWindow || window.pywebview?.api?.state ? Promise.resolve()
  : new Promise((done) => window.addEventListener("pywebviewready", done, { once: true }));

/* Which list a status belongs to, and how a line shows it: colour, icon, words, button */
const LOOK = {
  new: ["", "", "waiting", "Not checked yet"],
  checking: ["", "turning", "again", "Looking for updates"],
  comparing: ["", "turning", "again", "Comparing your files"],
  ready: ["ready", "blue", "coming", "Update ready", "Update"],
  alone: ["", "", "alone", "Left alone", "Update"],
  waiting: ["ready", "", "waiting", "Waiting"],
  downloading: ["ready", "blue", "coming", "Downloading"],
  unzipping: ["ready", "blue", "coming", "Unzipping"],
  current: ["good", "good", "good", "Up to date"],
  newer: ["good", "good", "good", "Yours is newer"],
  done: ["good", "good", "good", "Updated just now"],
  setup: ["asks", "asks", "trouble", "Now run its Setup", "Run it"],
  choose: ["asks", "asks", "asks", "Which file is yours?", "Choose"],
  place: ["asks", "asks", "asks", "Is it the right folder?", "Look"],
  problem: ["asks", "alert", "trouble", "There’s a problem", "Try again"],
};
const EMPTY = { ready: "No updates are waiting.", good: "Nothing here yet.", asks: "Nothing needs you right now." };
const ACTIVE = new Set(["waiting", "downloading", "unzipping"]), HAS_UPDATE = new Set(["ready", "alone"]);
const HISTORY = 48; // speeds in the graph

let state = { programs: [], drives: [] }, list = "all", picked = "", asked = false, speeds = [], timer = 0;
const rows = new Map(); // id -> the parts of its line

/* Talking to the program */
async function ask(name, ...args) {
  await ready;
  const answer = inWindow ? await window.pywebview.api[name](...args)
    : await (await fetch(`/api/${name}`, { method: "POST", headers: { "X-Dawn": "1" }, body: JSON.stringify(args) })).json();
  if (!answer.ok) throw Object.assign(new Error(answer.error.message), { code: answer.error.code });
  return answer.data;
}
function toast(text) {
  $("toast").textContent = text;
  $("toast").hidden = false;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => { $("toast").hidden = true; }, 7000);
}
/* Run something, show the problem if it fails, and show what changed */
const attempt = (work) => async (...args) => {
  try { return await work(...args); } catch (e) { toast(e.message); } finally { refresh(); }
};

async function refresh() {
  clearTimeout(timer);
  const turn = refresh.turn = (refresh.turn || 0) + 1;
  try {
    const answer = await ask("state");
    if (turn !== refresh.turn) return;
    state = answer;
    draw();
  } catch (e) { toast(e.message); }
  timer = setTimeout(refresh, state.busy || ["looking", "downloading"].includes(state.app.update.step) ? 250 : 3000);
}

/* Small helpers */
function make(tag, props = {}, ...children) {
  const el = Object.assign(document.createElement(tag), props);
  el.append(...children);
  return el;
}
function icon(name) { // drawn in index.html
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg"), use = document.createElementNS(svg.namespaceURI, "use");
  svg.setAttribute("class", "icon");
  svg.setAttribute("aria-hidden", "true");
  use.setAttribute("href", `#icon-${name}`);
  svg.append(use);
  return svg;
}
const setIcon = (svg, name) => { const use = svg.firstElementChild, to = `#icon-${name}`; if (use.getAttribute("href") !== to) use.setAttribute("href", to); };
const say = (el, text, tip) => { if (el.textContent !== text) el.textContent = text; if (tip !== undefined && el.title !== tip) el.title = tip; };
const number = (n) => (n >= 1e9 ? [(n / 1e9).toFixed(n >= 1e11 ? 0 : 1), "GB"] : n >= 1e8 ? [String(Math.round(n / 1e6)), "MB"] : [(n / 1e6).toFixed(1), "MB"]);
const bytes = (n) => number(n).join(" ");
const part = (got, all) => { const [a, unit] = number(got), [b, other] = number(all); return unit === other ? `${a} of ${b} ${b && other}` : `${a} ${unit} of ${b} ${other}`; };
const day = (s, year = "numeric") => (s ? new Date(s * 1000).toLocaleDateString("en-GB", { day: "numeric", month: "short", ...(year && { year }) }) : "");
function when(s) {
  if (!s) return "Not yet";
  const then = new Date(s * 1000), days = Math.round((new Date().setHours(0, 0, 0, 0) - new Date(then).setHours(0, 0, 0, 0)) / 864e5);
  const clock = then.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
  return `${days === 0 ? "Today" : days === 1 ? "Yesterday" : then.toLocaleDateString("en-GB", { day: "numeric", month: "short" })}, ${clock}`;
}
const left = (s) => (s < 60 ? `${Math.max(1, Math.round(s))}s left` : s < 3600 ? `${Math.round(s / 60)} min left` : `${Math.floor(s / 3600)} h ${Math.round((s % 3600) / 60)} min left`);
const site = { github: "GitHub", gitlab: "GitLab" };
const from = (p) => `${site[p.site] || "Codeberg"}, ${p.owner}`;
const own = (p) => [...p.id].reduce((sum, c) => sum + c.charCodeAt(0), 0) % 8; // each program keeps a colour of its own
const share = (p) => (p.status === "unzipping" ? p.share : p.newest?.size ? p.got / p.newest.size : 0);
const programs = (n) => `${n} program${n === 1 ? "" : "s"}`;
const program = (id) => state.programs.find((p) => p.id === id);

/* Drawing */
const inList = (p, name) => name === "all" || LOOK[p.status][0] === name;
function found(p) {
  const words = $("search").value.trim().toLowerCase().split(/\s+/).filter(Boolean), text = `${p.name} ${p.folder} ${p.owner}/${p.project}`.toLowerCase();
  return words.every((w) => text.includes(w));
}
const shownNow = () => state.programs.filter((p) => inList(p, list) && found(p)).sort((a, b) => a.name.localeCompare(b.name));

function draw() {
  const shown = shownNow();
  if (!state.busy) asked = false;
  for (const button of document.querySelectorAll("[data-list]")) {
    say(button.querySelector("b"), String(state.programs.filter((p) => inList(p, button.dataset.list)).length));
    if (button.dataset.list === list) button.setAttribute("aria-current", "page"); else button.removeAttribute("aria-current");
  }
  const { ready } = state.app.update;
  $("restart").hidden = !ready;
  say($("restart").querySelector("span"), `Dawn ${ready}`);
  drawVersion();
  if (picked && !program(picked)) picked = "";
  for (const [id, row] of rows) if (!shown.some((p) => p.id === id)) { row.line.remove(); rows.delete(id); }
  shown.forEach((p, i) => {
    if (!rows.has(p.id)) rows.set(p.id, newRow(p.id));
    const row = rows.get(p.id);
    fill(row, p);
    if ($("rows").children[i] !== row.line) $("rows").insertBefore(row.line, $("rows").children[i] || null);
  });
  $("nothing").hidden = shown.length > 0;
  $("load-here").hidden = state.programs.length > 0 || list !== "all";
  say($("nothing"), $("search").value.trim() && state.programs.length ? "No program matches your search." : list === "all"
    ? "Your list is empty. Below, choose a program’s folder and paste the link it’s downloaded from." : EMPTY[list]);
  drawBar();
  drawCard();
  drawPanel();
  drawFoot();
}

function newRow(id) {
  const text = () => ({ top: make("div"), low: make("div") }), cell = (t, cls = "") => make("div", { className: `two ${cls}` }, t.top, t.low);
  const r = { letter: make("span", { className: "letter", ariaHidden: "true" }), name: text(), from: text(), have: text(), newest: text(), icon: icon("waiting"),
    says: make("span", { className: "says" }), end: make("small"), lane: make("i", { className: "lane" }, make("i")), act: make("button", { type: "button", className: "button" }),
    more: make("button", { type: "button", className: "square" }, icon("dots")) };
  r.newestCell = cell(r.newest);
  r.status = make("div", { className: "status" }, make("div", {}, r.icon, r.says, r.end), r.lane);
  const head = make("th", { scope: "row" }, make("div", { className: "who" }, r.letter, cell(r.name)));
  r.line = make("tr", {}, head, make("td", {}, cell(r.from)), make("td", {}, cell(r.have)), make("td", {}, r.newestCell), make("td", {}, r.status), make("td", {}, make("div", { className: "does" }, r.act, r.more)));
  r.line.addEventListener("click", () => pick(id));
  r.line.addEventListener("contextmenu", (e) => { e.preventDefault(); pick(id); openMenu(id, r.more, e.clientX, e.clientY); });
  r.line.addEventListener("dblclick", (e) => { if (!e.target.closest("button")) attempt(() => ask("open_folder", id))(); });
  r.act.addEventListener("click", (e) => { e.stopPropagation(); act(id); });
  r.more.setAttribute("aria-haspopup", "menu");
  r.more.addEventListener("click", (e) => {
    e.stopPropagation();
    if (!$("menu").hidden && openMenu.from === r.more) return closeMenu();
    pick(id);
    const at = r.more.getBoundingClientRect();
    openMenu(id, r.more, at.right, at.bottom + 4, true);
  });
  return r;
}

function fill(r, p) {
  const [, tone, sign, words, button] = LOOK[p.status], active = ACTIVE.has(p.status), done = p.status === "done" || (p.status === "setup");
  if (picked === p.id) r.line.setAttribute("aria-current", "true"); else r.line.removeAttribute("aria-current");
  say(r.letter, (p.name.match(/[\p{L}\p{N}]/u) || ["?"])[0].toUpperCase());
  r.letter.dataset.own = own(p);
  say(r.name.top, p.name, p.name);
  say(r.name.low, p.folder, p.folder);
  say(r.from.top, p.project, p.project);
  say(r.from.low, from(p));
  const older = !p.have.version && p.newest && !["new", "checking", "comparing"].includes(p.status);
  say(r.have.top, p.have.version || (older ? (p.status === "newer" ? "Newer" : p.have.date ? "Older" : "Different") : "–"), p.have.version ? "" : older ? "Your files differ from the newest version. Dawn knows the exact version after its first update." : "");
  say(r.have.low, day(p.have.date), p.have.version || !p.have.date ? "" : "The date of the program in your folder");
  say(r.newest.top, p.newest?.version || "–", p.newest?.version || "");
  say(r.newest.low, day(p.newest?.date));
  r.newestCell.classList.toggle("newer", p.status === "ready" || active);
  r.status.dataset.tone = tone;
  setIcon(r.icon, sign);
  say(r.says, words, p.problem && p.status === "problem" ? p.problem : p.status === "newer" ? "Your files are newer than this release, so Dawn leaves them alone."
    : p.status === "alone" ? "Update all skips it. Its own button still updates it." : "");
  say(r.end, p.status === "downloading" || p.status === "unzipping" ? `${Math.floor(share(p) * 100)}%` : ["ready", "waiting", "alone"].includes(p.status) && p.newest?.size ? bytes(p.newest.size)
    : p.alone && LOOK[p.status][0] === "good" ? "Left alone" : "");
  r.lane.hidden = !active && !done;
  r.lane.classList.toggle("full", done);
  r.lane.firstChild.style.width = done ? "" : `${share(p) * 100}%`;
  r.act.hidden = !button || (state.updating && p.status === "ready" && asked);
  say(r.act, button || "");
  r.act.setAttribute("aria-label", `${button}: ${p.name}`);
  r.more.setAttribute("aria-label", `More for ${p.name}`);
}

function drawBar() {
  const going = state.updating || (asked && state.busy), p = program(picked);
  $("update-all").hidden = going;
  $("stop").hidden = !going;
  $("update-all").disabled = !state.programs.length || (!state.busy && state.checked > Date.now() / 1000 - 600 && !state.programs.some((q) => q.status === "ready"));
  $("check").disabled = state.busy || !state.programs.length;
  $("open-folder").disabled = !p;
  $("remove").disabled = !p || ACTIVE.has(p.status);
}

function drawCard() {
  const waiting = state.programs.filter((p) => p.status === "ready"), going = state.updating;
  $("graph").hidden = !going;
  if (going) {
    speeds = [...speeds, state.speed].slice(-HISTORY);
    const top = Math.max(...speeds, 1) * 1.15, at = speeds.map((s, i) => `${((i + HISTORY - speeds.length) / (HISTORY - 1)) * 192},${(41 - (s / top) * 38).toFixed(1)}`);
    $("graph-line").setAttribute("d", `M${at.join("L")}`);
    $("graph-under").setAttribute("d", `M${at.join("L")}L192,42L${at[0].split(",")[0]},42Z`);
    const [n, unit] = number(state.speed), rest = state.total - state.got;
    say($("card-title"), "Download speed");
    say($("card-tag"), `${state.programs.filter((p) => ACTIVE.has(p.status)).length} to go`);
    say($("card-number"), n);
    say($("card-unit"), `${unit}/s`);
    say($("card-left"), part(state.got, state.total));
    say($("card-right"), rest > 0 && state.speed > 1e4 ? left(rest / state.speed) : "");
  } else {
    speeds = [];
    const size = waiting.reduce((sum, p) => sum + (p.newest.size || 0), 0), [n, unit] = size ? number(size) : ["0", "MB"], looking = state.programs.some((p) => ["checking", "comparing"].includes(p.status));
    say($("card-title"), "To download");
    say($("card-tag"), looking ? "Checking" : `${waiting.length} ready`);
    say($("card-number"), n);
    say($("card-unit"), unit);
    say($("card-left"), "Last check");
    say($("card-right"), looking ? "Now" : when(state.checked));
  }
}

function drawPanel() {
  const now = state.programs.find((p) => p.status === "downloading" || p.status === "unzipping"), shown = program(picked), news = !now && HAS_UPDATE.has(shown?.status);
  const p = now || (news || shown?.status === "problem" ? shown : null);
  $("panel").hidden = !p;
  if (!p) return;
  $("steps").hidden = !now;
  $("panel-text").hidden = Boolean(now || news);
  $("panel-news").hidden = !news;
  $("panel").classList.toggle("reading", news);
  say($("panel-name"), p.name);
  say($("panel-have"), p.have.version || day(p.have.date, null) || "Unknown");
  say($("panel-get"), p.newest?.version || "–");
  $("panel-tag").className = `tag ${now || news ? "" : "alert"}`;
  if (news) { say($("panel-tag"), "What’s new"); readNews(p, $("panel-news")); return; }
  if (!now) { say($("panel-text"), p.problem || ""); say($("panel-tag"), "Problem"); return; }
  const size = p.newest.size || 0, step = p.status === "unzipping" ? 2 : size && p.got >= size ? 1 : 0;
  say($("panel-tag"), `Step ${step + 1} of 3`);
  [...$("steps").children].forEach((line, i) => {
    line.dataset.now = i < step ? "done" : i === step ? "now" : "next";
    setIcon(line.querySelector("svg"), i < step ? "good" : i === step ? "coming" : "waiting");
    line.querySelector(".lane > i").style.width = i === step ? `${(i === 1 ? 1 : share(p)) * 100}%` : i < step ? "" : "0";
    say(line.querySelector("small"), i > step ? "Next" : i === 0 ? (step ? bytes(size) : part(p.got, size)) : i < step ? "Done" : i === 1 ? "Checking" : `${Math.floor(p.share * 100)}%`);
  });
}

/* What's new: the engine sends plain lines (engine/notes.py), and they only ever become text here */
async function readNews(p, box) {
  const key = [p.id, p.newest.version, p.newest.date, p.have.version, p.news].join("|");
  if (box.dataset.key === key) return;
  box.dataset.key = key;
  box.replaceChildren();
  try {
    const news = await ask("whats_new", p.id);
    if (box.dataset.key !== key) return;
    box.replaceChildren(...(news.length ? news.flatMap((n) => newsLines(n, news.length > 1)) : [make("p", {}, "Dawn reads this the next time it checks for updates.")]));
    box.scrollTop = 0;
  } catch (e) { toast(e.message); }
}
function newsLines({ version, date, text }, several) {
  const lines = (text || "The project didn’t write anything about this version.").split("\n").map((line) => {
    const [, sign, words] = line.match(/^(# |- | {2}- )?(.*)$/);
    return make(sign === "# " ? "h4" : "p", { className: { "- ": "point", "  - ": "point below" }[sign] || "" }, words);
  });
  return several ? [make("h3", {}, version, make("small", {}, day(date))), ...lines] : lines;
}

function drawFoot() { // free room is counted the way Explorer counts it
  const line = (el, sign, text, cls = "") => {
    if (el.dataset.said === sign + text) return;
    el.dataset.said = sign + text;
    el.className = cls;
    el.replaceChildren(...(text ? [...(sign ? [icon(sign)] : []), text] : []));
  };
  const waiting = state.programs.filter((p) => p.status === "waiting").length;
  if (state.updating) line($("foot-left"), "get", `${bytes(state.speed)}/s`, "fast");
  else if (state.notice) line($("foot-left"), "trouble", state.notice, "asks");
  else line($("foot-left"), "shield", "Every download is checked before it’s used");
  line($("foot-more"), "", state.updating && waiting ? `${waiting} waiting` : "");
  line($("foot-room"), "disk", state.drives.length ? `Free: ${state.drives.map((d) => `${bytes(d.free / 1.024 ** 3)} on ${d.drive}`).join(", ")}` : "");
}

/* Picking a line */
function pick(id, into) {
  picked = id;
  const before = $("list").clientHeight;
  draw();
  if (into || $("list").clientHeight < before) rows.get(id)?.line.scrollIntoView({ block: "nearest" }); // what's new may have covered it
}
$("list").addEventListener("keydown", (e) => {
  if (e.target !== $("list")) return;
  const shown = shownNow(), at = shown.findIndex((p) => p.id === picked), to = { ArrowDown: at + 1, ArrowUp: at < 0 ? 0 : at - 1, Home: 0, End: shown.length - 1 }[e.key];
  if (to !== undefined && shown.length) { e.preventDefault(); pick(shown[Math.min(shown.length - 1, Math.max(0, to))].id, true); }
  else if (e.key === "Enter" && picked) attempt(() => ask("open_folder", picked))();
  else if (e.key === "Delete" && picked && !$("remove").disabled) askRemove(picked);
});

/* A line's own button, by its status */
function act(id) {
  const p = program(id);
  if (p.status === "setup") return attempt(() => ask("run_setup", id))();
  if (p.status === "choose") return askFile(p);
  if (p.status === "place") return askPlace(p);
  asked = true;
  attempt(() => ask("update", id))();
}

/* The menu behind the three dots */
function openMenu(id, button, x, y, fromRight) {
  closeMenu();
  const p = program(id), busy = ACTIVE.has(p.status) || ["checking", "comparing"].includes(p.status), menu = $("menu");
  const line = (sign, text, run, off) => {
    const el = make("button", { type: "button", disabled: Boolean(off) }, icon(sign), text);
    el.setAttribute("role", "menuitem");
    el.addEventListener("click", () => { closeMenu(); run(); });
    return el;
  };
  const alone = line("alone", "Leave this one alone", attempt(() => ask("leave_alone", id, !p.alone)), ACTIVE.has(p.status));
  alone.setAttribute("role", "menuitemcheckbox");
  alone.setAttribute("aria-checked", String(p.alone));
  alone.append(make("i", { className: `toggle ${p.alone ? "on" : ""}` }));
  menu.replaceChildren(
    line("folder", "Open its folder", attempt(() => ask("open_folder", id))),
    line("link", "Open its page", attempt(() => ask("open_page", id))),
    line("news", "What’s new", () => askNews(p), !p.newest),
    make("hr"),
    alone,
    ...(p.status === "newer" ? [line("get", "Update it anyway", () => askAnyway(p))] : []),
    ...(p.options.length > 1 && p.file ? [line("asks", "Choose another file", () => askFile(p), busy)] : []),
    line("again", "Compare its files again", attempt(() => ask("compare_again", id)), busy),
    line("pen", "Rename", () => askName(p)),
    make("hr"),
    line("delete", "Take it off the list", () => askRemove(id), busy),
  );
  menu.hidden = false;
  button.setAttribute("aria-expanded", "true");
  openMenu.from = button;
  const { offsetWidth: w, offsetHeight: h } = menu;
  menu.style.left = `${Math.max(8, Math.min(fromRight ? x - w : x, innerWidth - w - 8))}px`;
  menu.style.top = `${y + h > innerHeight - 8 ? Math.max(8, fromRight ? y - h - 38 : y - h) : y}px`;
  menu.querySelector("button").focus({ focusVisible: false });
}
function closeMenu() {
  if ($("menu").hidden) return;
  const back = $("menu").contains(document.activeElement);
  $("menu").hidden = true;
  openMenu.from.removeAttribute("aria-expanded");
  if (back) openMenu.from.focus({ focusVisible: false });
}
$("menu").addEventListener("keydown", (e) => {
  const all = [...$("menu").querySelectorAll("button:enabled")], at = all.indexOf(document.activeElement), to = { ArrowDown: at + 1, ArrowUp: at - 1, Home: 0, End: -1 }[e.key];
  if (to !== undefined) { e.preventDefault(); all.at(to % all.length).focus(); }
  if (e.key === "Escape" || e.key === "Tab") { e.preventDefault(); closeMenu(); }
});
document.addEventListener("pointerdown", (e) => { if (!$("menu").contains(e.target) && !openMenu.from?.contains(e.target)) closeMenu(); });
$("list").addEventListener("scroll", closeMenu);
window.addEventListener("resize", closeMenu);
window.addEventListener("blur", closeMenu);

/* Questions */
function question({ caption, title, text, about, sign, inside = [], yes, no = "Cancel", small = true, run, refuse }) {
  say($("question-caption"), caption);
  say($("question-title"), title);
  say($("question-text"), text || "");
  $("question-letter").replaceChildren(about ? about.name[0].toUpperCase() : icon(sign));
  $("question-letter").dataset.own = about ? own(about) : 7;
  $("question-in").replaceChildren(...inside);
  say($("question-no"), no);
  $("question-no").hidden = !no;
  say($("question-yes"), yes);
  $("question").classList.toggle("small", small);
  question.run = run;
  question.refuse = refuse;
  $("question").showModal();
  ($("question-in").querySelector("input:checked, input") || $("question-yes")).focus();
}
$("question-form").addEventListener("submit", () => question.run?.());
$("question-no").addEventListener("click", () => { $("question").close(); question.refuse?.(); });
$("question-close").addEventListener("click", () => $("question").close());

function askFile(p) {
  const size = (o) => make("small", {}, bytes(o.size || 0));
  const group = make("div", { className: "group" }, ...p.options.map((o) => {
    const radio = make("input", { type: "radio", name: "file", value: o.name, checked: o.name === p.file, required: true });
    return make("label", { className: "pick", title: o.name }, radio, make("span", {}, o.name), size(o));
  }));
  group.setAttribute("role", "radiogroup");
  group.setAttribute("aria-label", "Files");
  if (!p.file) group.querySelector("input").checked = true;
  question({ caption: p.name, title: "Which file is yours?", text: `${p.project} ${p.newest.version} comes as ${p.options.length} files. Pick once, and it’s remembered.`, about: p, inside: [group],
    yes: "Use this file", small: false, run: attempt(() => ask("choose", p.id, group.querySelector(":checked").value)) });
}
function askNews(p) {
  const box = make("div", { className: "news" });
  question({ caption: p.name, title: `What’s new in ${p.newest.version}`, text: `${p.project}, ${day(p.newest.date)}`, about: p, inside: [box], small: false,
    yes: "Done", no: "Open its page", refuse: attempt(() => ask("open_page", p.id)) });
  readNews(p, box);
}
const askPlace = (p) => question({ caption: p.name, title: "Is this the right folder?", text: "The program isn’t directly in the folder you gave, but it is in the one below.", about: p,
  inside: [make("p", { className: "path" }, p.hint)], yes: "Use that folder", no: "Keep mine", run: attempt(() => ask("use_hint", p.id, true)), refuse: attempt(() => ask("use_hint", p.id, false)) });
const askAnyway = (p) => question({ caption: p.name, title: "Replace your newer files?", text: `Your program is from ${day(p.have.date)}. Version ${p.newest.version} is from ${day(p.newest.date)}, so it’s older.`, about: p,
  yes: "Update anyway", run: () => { asked = true; attempt(() => ask("update", p.id))(); } });
function askRemove(id) {
  const p = program(id);
  question({ caption: p.name, title: `Take ${p.name} off the list?`, text: "The program and its files stay where they are.", about: p, yes: "Take it off", run: attempt(() => ask("remove", id)) });
}
function askName(p) {
  const input = make("input", { type: "text", value: p.name, maxLength: 120, required: true, spellcheck: false, ariaLabel: "Name" });
  question({ caption: p.name, title: "Rename it", text: "Only its name in this list. The folder keeps its own.", about: p, inside: [make("label", { className: "field" }, input)], yes: "Rename", run: attempt(() => ask("rename", p.id, input.value)) });
  input.select();
}
$("settings-open").addEventListener("click", () => {
  const box = make("input", { type: "checkbox", className: "toggle", checked: state.check_on_open });
  box.addEventListener("change", () => attempt(() => ask("set_check_on_open", box.checked))());
  const save = make("button", { type: "button", className: "button", ariaLabel: "Save my list", disabled: !state.programs.length }, "Save");
  const load = make("button", { type: "button", className: "button", ariaLabel: "Load a saved list" }, "Load");
  save.addEventListener("click", saveList);
  load.addEventListener("click", loadList);
  question({ caption: "Dawn", title: "Settings", sign: "settings", no: "", yes: "Done", inside: [make("div", { className: "group" },
    make("label", { className: "option" }, "Check for updates when Dawn opens", box),
    make("div", { className: "option" }, make("span", {}, "Your list", make("small", { id: "list-says", role: "status" }, "Keep a copy on another drive")), make("div", { className: "pair" }, save, load)),
    make("div", { className: "option" }, make("span", {}, `Dawn ${state.app.version}`, make("small", { id: "version-says", role: "status" })), make("button", { type: "button", className: "button", id: "version-do" })))] });
  $("version-do").addEventListener("click", () => attempt(() => ask(state.app.update.ready ? "restart" : "look_for_dawn"))());
  drawVersion();
});

/* A copy of the list */
const aboutList = (text) => ($("question").open && $("list-says") ? say($("list-says"), text) : toast(text)); // a toast would be behind Settings
async function saveList() {
  try {
    const saved = await ask("save_list");
    if (saved) aboutList(`Saved ${programs(saved.programs)} in ${saved.file}`);
  } catch (e) { aboutList(e.message); }
}
async function loadList() {
  try {
    const got = await ask("load_list");
    if (!got) return;
    $("question").close();
    list = "all";
    toast([got.added && `Added ${programs(got.added)}.`, got.already && `${programs(got.already)} ${got.already === 1 ? "was" : "were"} in your list already.`,
      got.unusable && `${programs(got.unusable)} couldn’t be read.`].filter(Boolean).join(" ") || "There are no programs in that file.");
    refresh();
  } catch (e) { aboutList(e.message); }
}
$("load-here").addEventListener("click", loadList);

function drawVersion() { // the line in Settings about Dawn itself
  if (!$("version-says")) return;
  const { step, version, share, message, ready } = state.app.update, looking = step === "looking" || step === "downloading";
  say($("version-says"), step === "downloading" ? `Getting ${version}, ${Math.floor(share * 100)}%` : step === "looking" ? "Looking…" : ready ? `${ready} is ready` : { latest: "The newest version", problem: message }[step] || "Updates itself");
  say($("version-do"), ready ? "Restart" : "Look now");
  $("version-do").disabled = looking;
}
$("restart").addEventListener("click", () => attempt(() => ask("restart"))());

/* The bar */
$("update-all").addEventListener("click", () => { asked = true; attempt(() => ask("update"))(); });
$("stop").addEventListener("click", () => attempt(() => ask("stop"))());
$("check").addEventListener("click", () => attempt(() => ask("check"))());
$("open-folder").addEventListener("click", () => attempt(() => ask("open_folder", picked))());
$("remove").addEventListener("click", () => askRemove(picked));
$("search").addEventListener("input", draw);
$("search").addEventListener("keydown", (e) => { if (e.key === "Escape") { e.target.value = ""; e.target.blur(); draw(); } });
document.addEventListener("keydown", (e) => {
  if (e.ctrlKey && e.key.toLowerCase() === "k" && !$("question").open) { e.preventDefault(); $("search").focus(); $("search").select(); }
  if (e.key === "F5" || (e.ctrlKey && e.key.toLowerCase() === "r")) { e.preventDefault(); if (!$("check").disabled) $("check").click(); }
});
for (const button of document.querySelectorAll("[data-list]")) button.addEventListener("click", () => { list = button.dataset.list; $("list").scrollTop = 0; draw(); });
for (const button of document.querySelectorAll("[data-window]")) button.addEventListener("click", () => ask("window", button.dataset.window).catch((e) => toast(e.message)));

/* Adding a program */
$("browse").addEventListener("click", attempt(async () => { const folder = await ask("browse"); if (folder) { $("add-folder").value = folder; $("add-link").focus(); } }));
$("add").addEventListener("submit", async (e) => {
  e.preventDefault();
  const folder = $("add-folder"), link = $("add-link");
  for (const field of [folder, link]) field.removeAttribute("aria-invalid");
  try {
    const id = await ask("add", folder.value, link.value);
    folder.value = link.value = $("search").value = "";
    list = "all";
    await refresh();
    pick(id, true);
    folder.focus();
  } catch (problem) {
    const wrong = { folder, link }[problem.code];
    if (wrong) { wrong.setAttribute("aria-invalid", "true"); wrong.focus(); }
    toast(problem.message);
  }
});
for (const field of [$("add-folder"), $("add-link")]) field.addEventListener("input", () => field.removeAttribute("aria-invalid"));

function fitWindow() { // "whole" is maximised
  const whole = inWindow && innerWidth === screen.availWidth && innerHeight === screen.availHeight, button = document.querySelector("[data-window=maximise]");
  document.documentElement.classList.toggle("framed", inWindow);
  document.documentElement.classList.toggle("whole", whole);
  setIcon(button.firstElementChild, whole ? "restore" : "bigger");
  button.title = button.ariaLabel = whole ? "Restore" : "Maximise";
}
window.addEventListener("resize", fitWindow);
fitWindow();
refresh();
