"use strict";
// Texte kommen immer über textContent in die Seite, nie als HTML: Datei- und Spurnamen sind fremde Daten.
const $ = id => document.getElementById(id);
function h(tag, props = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (k in e && k !== "list") e[k] = v; else e.setAttribute(k, v);
  }
  e.append(...kids.filter(k => k !== null && k !== undefined && k !== false));
  return e;
}
// Schlüssel aus der Adresse nehmen, für Neuladen merken und aus Adresszeile und Verlauf entfernen
if (location.hash.length > 1) {
  sessionStorage.setItem("key", location.hash.slice(1));
  history.replaceState(null, "", "/");
}
const KEY = sessionStorage.getItem("key") || "";

async function call(method, path, data) {
  const q = method === "GET" && data ? "?" + new URLSearchParams(data) : "";
  let r;
  try {
    r = await fetch("/api/" + path + q, { method, headers: { "X-DubSync": KEY },
      body: method === "POST" ? JSON.stringify(data || {}) : undefined });
  } catch { throw Object.assign(new Error("DubSync läuft nicht mehr. Starte es neu, dann öffnet sich eine neue Seite."), { gone: true }); }
  if (!r.ok) throw Object.assign(new Error((await r.json().catch(() => ({}))).error || "Unerwarteter Fehler."), { status: r.status });
  return (r.headers.get("Content-Type") || "").startsWith("application/json") ? r.json() : r.blob();
}
const get = (p, d) => call("GET", p, d), post = (p, d) => call("POST", p, d);
function banner(text) { $("banner").textContent = text; $("banner").hidden = !text; }
const attempt = fn => async (...a) => { try { await fn(...a); } catch (e) { banner(e.message); scrollTo({ top: 0 }); } };

function clock(t, tenth) {
  const n = tenth ? Math.round(t * 10) : Math.round(t) * 10, s = Math.floor(n / 10), p = x => String(x).padStart(2, "0");
  return `${Math.floor(s / 3600)}:${p(Math.floor(s / 60) % 60)}:${p(s % 60)}` + (tenth ? `,${n % 10}` : "");
}
const size = b => b >= 1e9 ? (b / 1e9).toFixed(1).replace(".", ",") + " GB" : Math.max(1, Math.round(b / 1e6)) + " MB";
const left = s => s == null ? "" : s < 60 ? "noch unter 1 Minute" : `noch etwa ${Math.round(s / 60)} min`;

// ---------------------------------------------------------------- Zwei Fassungen
let conf = { langs: [], formats: [], settings: {} };
const pick = { en: null, de: null };
const LANE = { en: { title: "Referenz", hint: "bestimmt Länge und Bild", lang: "ref_lang" },
               de: { title: "Anzupassende Fassung", hint: "ihr Ton wird passend geschnitten", lang: "adj_lang" } };
const lang = {}, track = { en: 0, de: 0 };
let nameTouched = false, dirTouched = false;

function drawLanes() {
  const longest = Math.max(pick.en?.duration || 0, pick.de?.duration || 0);
  for (const w of ["en", "de"]) {
    const f = pick[w], L = LANE[w];
    const open = () => browse("file", `${L.title} wählen`, (f || pick.en || pick.de)?.dir || conf.last_dir, p => choose(w, p));
    let main;
    if (f) {
      main = h("button", { type: "button", className: "lane-fill", title: `${f.path}\nKlicken, um eine andere Datei zu wählen`, onclick: open }, f.name);
      main.style.width = `${longest ? Math.max(5, f.duration / longest * 100) : 100}%`;
    } else main = h("button", { type: "button", className: "lane-pick", onclick: open }, "Datei wählen");
    const sel = h("select", { "aria-label": `Sprache der Fassung: ${L.title}`, onchange: e => { lang[w] = e.target.value; suggest(); } },
      ...conf.langs.map(([c, n]) => h("option", { value: c, selected: c === lang[w] }, n)));
    const tr = h("select", { "aria-label": `Tonspur: ${L.title}`, disabled: !f, onchange: e => { track[w] = +e.target.value; } },
      ...(f ? f.audio.map(a => h("option", { value: a.rel, selected: a.rel === track[w] }, "Tonspur " + a.text)) : [h("option", {}, "Tonspur")]));
    $("lane-" + w).replaceChildren(
      h("div", { className: "lane-head" }, h("h3", {}, L.title),
        h("span", { className: "soft" }, f ? [clock(f.duration), f.video || "nur Ton"].join(", ") : L.hint)),
      h("div", { className: "lane-track" }, main), h("div", { className: "lane-set" }, sel, tr));
  }
  let t = "";
  if (pick.en && pick.de) {
    const d = pick.en.duration - pick.de.duration;
    t = Math.abs(d) < 1 ? "Beide Fassungen sind praktisch gleich lang."
      : `Die anzupassende Fassung ist ${clock(Math.abs(d))} ${d > 0 ? "kürzer" : "länger"} als die Referenz.`;
  }
  $("compare").textContent = t;
}
async function choose(w, path) {
  const f = await get("inspect", { path });
  pick[w] = f;
  track[w] = (f.audio.find(a => a.lang === lang[w]) || f.audio[0]).rel;
  if (w === "de") {
    document.querySelector(`input[name=tv][value="${f.tv ? 1 : 0}"]`).checked = true;
    $("tv-hint").textContent = f.tv === null ? "DubSync kann das am Dateinamen nicht erkennen." : `Vorschlag wegen: ${f.tv_why}`;
  } else if (!dirTouched) $("out_dir").value = f.dir;
  drawLanes();
  await suggest();
}
async function suggest() {
  if (pick.en && pick.de && !nameTouched)
    $("out_name").value = (await get("name", { en: pick.en.path, de: pick.de.path, lang: lang.de })).name;
}
$("out_name").addEventListener("input", e => { nameTouched = e.target.value !== ""; });
$("out_dir").addEventListener("input", e => { dirTouched = e.target.value !== ""; });
$("pick-dir").addEventListener("click", () => browse("dir", "Zielordner wählen", $("out_dir").value || conf.last_dir,
  p => { $("out_dir").value = p; dirTouched = true; }));

const SELECTS = ["fmt", "channels", "sensitivity", "subs_mode", "track_names", "boost"];
const BOXES = ["review", "mux_mkv", "keep_orig", "loudness", "speech_cuts", "video_match"];
$("new").addEventListener("submit", async ev => {
  ev.preventDefault();
  $("form-error").textContent = "";
  if (!pick.en || !pick.de) {
    $("form-error").textContent = pick.en ? "Wähle noch die anzupassende Fassung." : "Wähle zuerst die Referenz.";
    return;
  }
  const d = { en_path: pick.en.path, de_path: pick.de.path, en_track: track.en, de_track: track.de, ref_lang: lang.en, adj_lang: lang.de,
    out_name: $("out_name").value, out_dir: $("out_dir").value,
    tv_recording: document.querySelector("input[name=tv]:checked").value === "1" };
  for (const k of SELECTS) d[k] = $(k).value;
  for (const k of BOXES) d[k] = $(k).checked;
  $("start").disabled = true;
  try {
    await post("add", d);
    pick.en = pick.de = null;
    nameTouched = dirTouched = false;
    $("out_name").value = $("out_dir").value = $("tv-hint").textContent = "";
    conf.last_dir = (await get("config")).last_dir;
    drawLanes();
    await poll();
    $("jobs").scrollIntoView({ block: "center" });
  } catch (e) { $("form-error").textContent = e.message; }
  $("start").disabled = false;
});

// ---------------------------------------------------------------- Dateiauswahl
let browseDone = null, browseKind = "file", here = "";
function browse(kind, title, start, done) {
  browseDone = done; browseKind = kind;
  $("files-title").textContent = title;
  $("use-dir").hidden = kind !== "dir";
  $("files").showModal();
  list(start).then(ok => { if (!ok) list(""); });
}
const row = (cls, name, info, fn, where) => h("li", {}, h("button", { type: "button", className: cls, onclick: fn },
  h("span", {}, name, where ? h("span", { className: "soft where" }, where) : null), h("span", { className: "soft" }, info)));
const note = text => h("li", {}, h("p", { className: "soft" }, text));
let findNo = 0, findTimer = null;       // nur die Antwort auf die letzte Eingabe zählt
async function find() {
  const q = $("find").value.trim(), no = ++findNo;
  if (!q) return list(here);
  $("files-error").textContent = "";
  $("entries").replaceChildren(note("Suche läuft …"));
  let r;
  try { r = await get("search", { path: here, q, kind: browseKind }); }
  catch (e) { if (no === findNo) { $("entries").replaceChildren(); $("files-error").textContent = e.message; } return; }
  if (no !== findNo) return;
  $("entries").replaceChildren(
    ...r.dirs.map(d => row("dir", d.name, "Ordner", () => list(d.path), d.where)),
    ...r.files.map(f => row("", f.name, size(f.size), () => take(f.path), f.where)),
    ...(r.more ? [note("Es wurde nicht alles durchsucht. Öffne einen Unterordner oder gib mehr vom Namen ein.")]
      : r.dirs.length + r.files.length ? [] : [note(`Hier gibt es nichts mit „${q}“ im Namen.`)]));
  $("entries").scrollTop = 0;
}
$("find").addEventListener("input", () => { clearTimeout(findTimer); findNo++; findTimer = setTimeout(find, 300); });
$("find").addEventListener("keydown", ev => {
  if (ev.key === "Enter") { ev.preventDefault(); clearTimeout(findTimer); find(); }
  if (ev.key === "Escape" && $("find").value) { ev.preventDefault(); clearTimeout(findTimer); $("find").value = ""; find(); }
});
async function list(path) {
  clearTimeout(findTimer); findNo++;
  let r;
  try { r = await get("browse", { path: path || "" }); }
  catch (e) { $("files-error").textContent = e.message; return false; }
  $("files-error").textContent = "";
  here = r.path; $("path").value = r.path; $("find").value = "";
  $("places").replaceChildren(...r.places.map(p => h("button", { type: "button", onclick: () => list(p.path) }, p.label)));
  const files = browseKind === "file" ? r.files : [];
  $("entries").replaceChildren(
    ...(r.dvd && browseKind === "file" ? [row("dvd", "Diese DVD nehmen", "Hauptfilm", () => takeDvd(r.path))] : []),
    ...(r.up ? [row("dir", "Übergeordneter Ordner", "", () => list(r.up))] : []),
    ...r.dirs.map(d => row("dir", d.name, "Ordner", () => list(d.path))),
    ...files.map(f => row("", f.name, size(f.size), () => take(f.path))),
    ...(browseKind === "file" && !files.length && !r.dvd ? [note("In diesem Ordner liegen keine Filme oder Tonspuren.")] : []));
  $("entries").scrollTop = 0;
  return true;
}
async function take(path) {
  try { await browseDone(path); $("files").close(); }
  catch (e) { $("files-error").textContent = e.message; }
}
let dvdBusy = false;
async function takeDvd(path) {
  const done = browseDone;
  $("files-error").textContent = "";
  try {
    await post("dvd", { path });
    dvdBusy = true;
    $("dvd-text").textContent = "Der Hauptfilm wird ohne Qualitätsverlust in eine MKV-Datei ausgelesen …";
    $("dvd-bar").value = 0;
    $("dvd-busy").hidden = false; $("entries").hidden = $("places").hidden = $("goto").hidden = $("find").hidden = true;
    let s;
    while ((s = await get("dvd")).running) {
      $("dvd-bar").value = s.progress;
      await new Promise(r => setTimeout(r, 400));
    }
    if (s.error) throw new Error(s.error);
    await done(s.path);
    $("files").close();
  } catch (e) { $("files-error").textContent = e.message; }
  finally {
    dvdBusy = false;
    $("dvd-busy").hidden = true; $("entries").hidden = $("places").hidden = $("goto").hidden = $("find").hidden = false;
  }
}
const stopDvd = attempt(() => post("dvd_stop"));
$("files").addEventListener("cancel", ev => { if (dvdBusy) { ev.preventDefault(); stopDvd(); } });
$("goto").addEventListener("submit", async ev => {
  ev.preventDefault();
  const p = $("path").value.trim();
  if (browseKind === "file" && /\.[a-z0-9]{2,6}"?$/i.test(p)) return take(p);
  list(p);
});
$("use-dir").addEventListener("click", () => take(here));
$("files-close").addEventListener("click", () => dvdBusy ? stopDvd() : $("files").close());

// ---------------------------------------------------------------- Ergebnis-Spur
const NS = "http://www.w3.org/2000/svg";
function cutLane(segs, dur, refName, adjName, marks = []) {
  const svg = document.createElementNS(NS, "svg"), W = 1000;
  const rect = (a, b, cls, min) => {
    const r = document.createElementNS(NS, "rect"), w = Math.max(min, (b - a) / dur * W);
    r.setAttribute("x", Math.min(a / dur * W, W - w)); r.setAttribute("width", w); r.setAttribute("height", 40); r.setAttribute("class", cls);
    return r;
  };
  svg.setAttribute("viewBox", `0 0 ${W} 40`); svg.setAttribute("preserveAspectRatio", "none"); svg.setAttribute("class", "cut");
  svg.setAttribute("role", "img");
  const sum = s => segs.filter(x => x.src === s).reduce((n, x) => n + x.b - x.a, 0);
  const parts = [["de", adjName], ["en", refName], ["sil", "Stille"]].filter(([s]) => sum(s) > 0);
  svg.setAttribute("aria-label", "Zusammensetzung: " + parts.map(([s, n]) => `${n} ${clock(sum(s))}`).join(", "));
  // kurze Stücke zuletzt und mindestens sichtbar breit zeichnen
  for (const s of [...segs].sort((x, y) => (y.b - y.a) - (x.b - x.a))) svg.append(rect(s.a, s.b, s.src, 2));
  for (const m of marks) svg.append(rect(m.a, m.b, "mark", 6));
  return [svg, h("div", { className: "key" }, ...parts.map(([s, n]) => h("span", { className: s }, `${n} ${clock(sum(s), sum(s) < 60)}`)))];
}
const coarse = ([n, all]) => n ? h("p", { className: "light gelb" }, (n === all ? "Der Feinabgleich hat bei keinem Stück gegriffen." :
  `Der Feinabgleich hat bei ${n} von ${all} Stücken nicht gegriffen.`) + " Der Ton kann dort hörbar neben dem Bild liegen, bitte Dialoge prüfen.") : null;

// ---------------------------------------------------------------- Aufträge
const act = (label, path, data, cls = "") => h("button", { type: "button", className: cls, onclick: attempt(async () => { banner(""); await post(path, data); await poll(); }) }, label);
function drawJob(j) {
  const li = h("li", {}, h("h3", {}, j.name), h("p", { className: "soft" }, `Ton aus ${j.adj}, passend zu ${j.ref}`));
  const row = h("div", { className: "row" });
  if (j.status === "läuft") {
    const p = j.progress;
    li.append(h("progress", { max: 1, value: p ? p.overall : 0, "aria-label": "Fortschritt" }),
      h("p", {}, p ? `${Math.round(p.overall * 100)} %: ${p.step}` : "Startet …", " ", h("span", { className: "soft" }, p ? [p.detail, left(p.eta_total)].filter(Boolean).join(", ") : "")));
    row.append(h("button", { type: "button", onclick: attempt(async () => { if (confirm("Diesen Auftrag abbrechen?")) await post("cancel", { job: j.id }); }) }, "Auftrag abbrechen"));
  } else if (j.status === "fertig") {
    const r = j.result;
    li.append(h("p", {}, h("span", { className: "light " + r.light }, { grün: "Gut", gelb: "Bitte prüfen", rot: "Unsicher" }[r.light] || r.light), `: ${r.why}`),
      ...cutLane(r.segs, r.dur, j.ref_name, j.adj_name), coarse(r.coarse) || "",
      h("p", {}, "Gespeichert als ", h("strong", {}, r.output)));
    if (r.warnings.length) li.append(h("details", {}, h("summary", {}, r.warnings.length === 1 ? "1 Hinweis" : `${r.warnings.length} Hinweise`), h("ul", { className: "notes" }, ...r.warnings.map(w => h("li", {}, w)))));
    row.append(act("Abspielen", "open", { job: j.id, what: "file" }), act("Im Ordner zeigen", "open", { job: j.id, what: "folder" }),
      act("Bericht öffnen", "open", { job: j.id, what: "report" }), act("Aus der Liste entfernen", "remove", { job: j.id }, "quiet"));
  } else {
    if (j.status === "Fehler") li.append(h("p", { className: "error" }, "Fehlgeschlagen: " + j.error));
    else li.append(h("p", {}, j.status === "wartet" ? "Wartet, bis die Aufträge davor fertig sind." : "Abgebrochen."));
    if (j.status !== "wartet") row.append(act("Noch einmal versuchen", "retry", { job: j.id }));
    row.append(act("Aus der Liste entfernen", "remove", { job: j.id }, "quiet"));
  }
  li.append(row);
  return li;
}

// ---------------------------------------------------------------- Fragen und Kontrolle
let player = null, playUrl = null;
async function listen(t, btn) {
  btn.disabled = true;
  try {
    const url = URL.createObjectURL(await get("sound", { t }));
    if (player) { player.pause(); URL.revokeObjectURL(playUrl); }
    player = new Audio(playUrl = url);
    await player.play();
  } finally { btn.disabled = false; }
}
const sound = (label, t) => h("button", { type: "button", onclick: attempt(e => listen(t, e.currentTarget)) }, label);
const shotCache = new Map();
function shot(side, t, name) {
  const img = h("img", { alt: `Bild der Fassung ${name} bei ${clock(t)}` }), cap = h("figcaption", {}, name), k = side + t;
  if (!shotCache.has(k)) shotCache.set(k, get("frame", { side, t }).then(b => URL.createObjectURL(b)));
  shotCache.get(k).then(u => { img.src = u; }, () => { img.hidden = true; cap.textContent = `${name}: hier gibt es kein Bild`; });
  return h("figure", {}, img, cap);
}
function drawReview(p) {
  const v = p.view, open = v.checks.length + v.spots.length;
  const send = (path, data) => attempt(async () => { if (player) player.pause(); await post(path, data); await poll(); });
  const box = h("div", { className: "panel" },
    h("h2", {}, open ? `Bitte ${open === 1 ? "eine Stelle" : open + " Stellen"} prüfen` : "Alles eindeutig, bereit zum Schreiben"),
    h("p", {}, h("span", { className: "light " + v.light }, { grün: "Gut", gelb: "Bitte prüfen", rot: "Unsicher" }[v.light] || v.light), `: ${v.why}`),
    ...cutLane(v.segs, v.dur, v.ref_name, v.adj_name, v.checks), coarse(v.coarse));
  for (const c of v.checks) {
    const mid = (c.a + c.b) / 2;
    box.append(h("div", { className: "spot" + (c.choice !== c.default ? " changed" : "") }, h("h3", {}, c.title),
      h("p", {}, `${clock(c.a, true)} bis ${clock(c.b, true)}. ${c.detail}`),
      v.frames.ref || v.frames.adj ? h("div", { className: "shots" }, v.frames.ref ? shot("ref", mid, v.ref_name) : null, v.frames.adj ? shot("adj", mid, v.adj_name) : null) : null,
      h("fieldset", { className: "opts", disabled: !v.editable, "aria-label": "Welcher Ton?" }, ...c.opts.map(o => h("label", {},
        h("input", { type: "radio", name: "c" + c.id, checked: o.key === c.choice, onchange: attempt(async () => {
          try { p.view = await post("choose", { check: c.id, key: o.key }); } finally { drawAttention(p, true); }
          document.querySelector(`input[name=c${c.id}]:checked`)?.focus();
        }) }), o.label + (o.key === c.default ? " (Vorschlag)" : "")))),
      h("div", { className: "row" }, sound("Anfang anhören", c.a), sound("Ende anhören", c.b))));
  }
  if (v.spots.length) box.append(h("div", { className: "spot" }, h("h3", {}, "Auffällige Übergänge"),
    ...v.spots.map(s => h("div", { className: "row" }, sound(`Bei ${clock(s.t, true)} anhören`, s.t), h("span", {}, s.why)))));
  box.append(h("div", { className: "row" }, h("button", { type: "button", className: "primary", onclick: send("accept") }, "Übernehmen und schreiben"),
    h("button", { type: "button", onclick: attempt(async () => { if (confirm("Diesen Auftrag abbrechen?")) await send("cancel", { job: p.job })(); }) }, "Auftrag abbrechen")));
  return box;
}
let shown = null;
function drawAttention(p, force) {
  if (!force && (p?.id || null) === shown) return;      // nicht neu zeichnen, während jemand auswählt
  if ((p?.id || null) !== shown) { for (const s of shotCache.values()) s.then(URL.revokeObjectURL, () => {}); shotCache.clear(); }
  shown = p?.id || null;
  document.title = p ? "Bitte prüfen: DubSync" : "DubSync";
  const box = $("attention");
  if (!p) return box.replaceChildren();
  if (p.kind === "review") box.replaceChildren(drawReview(p));
  else {
    const yes = v => attempt(async () => { await post("answer", { id: p.id, value: v }); await poll(); });
    box.replaceChildren(h("div", { className: "panel" }, h("h2", {}, "DubSync braucht eine Entscheidung"),
      ...p.text.split("\n").filter(Boolean).map(t => h("p", {}, t)),
      h("div", { className: "row" }, h("button", { type: "button", className: "primary", onclick: yes(true) }, "Ja, weitermachen"), h("button", { type: "button", onclick: yes(false) }, "Nein"))));
  }
  if (!force) scrollTo({ top: 0 });
}

// ---------------------------------------------------------------- Laufend aktualisieren
let logNo = 0, sigs = new Map(), stopped = false, polling = null;
function poll() { return polling ||= refresh().finally(() => { polling = null; }); }
async function refresh() {
  const s = await get("state", { since: logNo });
  logNo = s.log_no;
  if (s.log.length) {
    const l = $("log"), end = l.scrollTop + l.clientHeight >= l.scrollHeight - 20;
    l.append(s.log.join("\n") + "\n");
    if (end) l.scrollTop = l.scrollHeight;
  }
  $("empty").hidden = s.jobs.length > 0;
  // nur geänderte Aufträge neu zeichnen, damit Fokus und aufgeklappte Hinweise bleiben
  const ul = $("jobs"), old = new Map([...ul.children].map(e => [e.dataset.id, e]));
  for (const j of s.jobs) {
    const id = String(j.id), sig = JSON.stringify(j), e = old.get(id);
    old.delete(id);
    if (e && sigs.get(id) === sig) continue;
    const p = e?.querySelector("progress");
    const n = drawJob(j);
    n.dataset.id = id; sigs.set(id, sig);
    if (p && j.status === "läuft") { e.replaceChild(n.children[2], p); e.replaceChild(n.children[2], e.children[3]); }
    else if (e) e.replaceWith(n); else ul.append(n);
  }
  for (const [id, e] of old) { e.remove(); sigs.delete(id); }
  $("start").textContent = s.busy ? "In die Warteschlange" : "Tonspur anpassen";
  drawAttention(s.pending);
}
async function loop() {
  while (!stopped) {
    try { await poll(); } catch (e) { banner(e.message); if (e.gone || e.status === 403) return; }
    await new Promise(r => setTimeout(r, 700));
  }
}
$("quit").addEventListener("click", attempt(async () => {
  const s = await get("state", { since: logNo });
  if (!confirm(s.busy ? "Es läuft noch ein Auftrag. Trotzdem abbrechen und DubSync beenden?" : "DubSync beenden?")) return;
  stopped = true;
  await post("quit", { force: true });
  document.querySelector("main").replaceChildren(h("p", { className: "banner" }, "DubSync ist beendet. Du kannst diese Seite schließen."));
  $("quit").hidden = true;
}));
(async () => {
  try { conf = await get("config"); }
  catch (e) { $("new").hidden = true; return banner(e.message); }
  $("version").textContent = "Version " + conf.version;
  $("fmt").replaceChildren(...conf.formats.map(f => h("option", { value: f }, f)));
  lang.en = conf.settings.ref_lang; lang.de = conf.settings.adj_lang;
  for (const k of SELECTS) $(k).value = conf.settings[k];
  for (const k of BOXES) $(k).checked = conf.settings[k];
  if (conf.problem) banner(conf.problem);
  drawLanes();
  loop();
})();
