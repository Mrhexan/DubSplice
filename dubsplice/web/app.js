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
  localStorage.setItem("key", location.hash.slice(1));         // gilt für alle Tabs dieser Adresse, auch für ein Lesezeichen
  history.replaceState(null, "", "/");
}
const KEY = localStorage.getItem("key") || sessionStorage.getItem("key") || "";
if (!KEY && location.hostname === "localhost") location.replace(`http://127.0.0.1:${location.port}/`);      // dieselbe Seite, aber dort kennt der Browser den Schlüssel
addEventListener("hashchange", () => { if (location.hash.length > 1) location.reload(); });       // neu gestartet, im selben Tab geöffnet

async function call(method, path, data) {
  const q = method === "GET" && data ? "?" + new URLSearchParams(data) : "";
  let r;
  try {
    r = await fetch("/api/" + path + q, { method, headers: { "X-DubSplice": KEY },
      body: method === "POST" ? JSON.stringify(data || {}) : undefined });
  } catch { throw Object.assign(new Error("DubSplice läuft nicht mehr. Starte es neu, dann geht es hier weiter."), { gone: true }); }
  if (!r.ok) throw Object.assign(new Error((await r.json().catch(() => ({}))).error || "Unerwarteter Fehler."), { status: r.status });
  return (r.headers.get("Content-Type") || "").startsWith("application/json") ? r.json() : r.blob();
}
// Was mit der Maus geht, geht auch mit der Tastatur
const pressable = (e, label, fn) => { e.tabIndex = 0; e.setAttribute("role", "button"); if (label) e.setAttribute("aria-label", label); e.addEventListener("click", fn); e.addEventListener("keydown", k => { if (k.key === "Enter" || k.key === " ") { k.preventDefault(); fn(k); } }); return e; };
const get = (p, d) => call("GET", p, d), post = (p, d) => call("POST", p, d);
async function saveReport(job) {
  const a = h("a", { href: URL.createObjectURL(await get("bugreport", job === undefined ? undefined : { job })), download: `DubSplice_Fehlerbericht_${new Date().toISOString().slice(0, 10)}.zip` });
  a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 5000);
}
function banner(text, calm) { $("banner").textContent = text; $("banner").hidden = !text; $("banner").classList.toggle("calm", !!calm); }
// Eine Meldung, die beim nächsten Klick oder Tastendruck wieder geht
function brief(text) { banner(text); const off = () => { removeEventListener("pointerdown", off, true); removeEventListener("keydown", off, true); if ($("banner").textContent === text) banner(""); };
  setTimeout(() => { addEventListener("pointerdown", off, true); addEventListener("keydown", off, true); }, 400); }
const attempt = fn => async (...a) => { try { await fn(...a); } catch (e) { banner(e.message); scrollTo({ top: 0 }); } };

function clock(t, tenth) {
  const n = tenth ? Math.round(t * 10) : Math.round(t) * 10, s = Math.floor(n / 10), p = x => String(x).padStart(2, "0");
  return `${Math.floor(s / 3600)}:${p(Math.floor(s / 60) % 60)}:${p(s % 60)}` + (tenth ? `,${n % 10}` : "");
}
const size = b => b >= 1e9 ? (b / 1e9).toFixed(1).replace(".", ",") + " GB" : Math.max(1, Math.round(b / 1e6)) + " MB";
const left = s => s == null ? "" : s < 60 ? "noch unter 1 Minute" : `noch etwa ${Math.round(s / 60)} min`;

// ---------------------------------------------------------------- Zwei Fassungen
let conf = { langs: [], formats: [], settings: {} }, cutter = "";          // cutter: Kürzel des Schnittprogramms, leer für einen fertigen Film
const pick = { en: null, de: null, de2: null };
// Untertitel, die mit angepasst werden: [{ path ("" = aus der Fassung selbst), rel, name, lang, kind }]
let adjSubs = [], adjNear = [], adjFor = "";
const ownSubs = () => (pick.de?.tracks || []).filter(t => t.kind === "sub").map(t => ({ path: "", rel: t.rel, name: ["Spur " + (t.rel + 1), t.text, t.title].filter(Boolean).join(", "), lang: t.lang || "", kind: t.flags.includes("forced") ? "forced" : t.flags.includes("hearing_impaired") ? "sdh" : "" }));
const adjHas = x => adjSubs.some(y => y.path === x.path && y.rel === x.rel);
function drawAdjSubs() {
  const own = ownSubs().filter(x => !adjHas(x)), near = adjNear.filter(x => !adjSubs.some(y => y.path === x.path));
  $("adj-list").replaceChildren(...adjSubs.map((x, i) => h("li", {}, h("span", { "data-own": "" }, x.name),
    h("select", { "aria-label": "Sprache", onchange: e => { x.lang = e.target.value; } }, h("option", { value: "" }, "Sprache wie der Ton"), ...conf.langs.map(([c, n]) => h("option", { value: c, selected: c === x.lang }, n))),
    h("select", { "aria-label": "Art", onchange: e => { x.kind = e.target.value; } }, ...[["", "Komplett"], ["forced", "Forced"], ["sdh", "SDH"]].map(([v, t]) => h("option", { value: v, selected: v === x.kind }, t))),
    h("button", { type: "button", className: "quiet", onclick: () => { adjSubs.splice(i, 1); drawAdjSubs(); } }, "Entfernen"))));
  $("adj-own").hidden = !own.length; $("adj-own").textContent = own.length === 1 ? "Spur der Fassung übernehmen" : `Alle ${own.length} Spuren der Fassung übernehmen`;
  $("adj-near").hidden = !near.length; $("adj-near").textContent = near.length === 1 ? "Noch eine Datei im selben Ordner hinzufügen" : `Noch ${near.length} Dateien im selben Ordner hinzufügen`;
  summary();
}
async function addAdjSubs(path) {
  $("adj-error").textContent = "";
  try { const r = await get("subs_look", { path }); adjSubs.push(...r.items.filter(x => !adjHas(x))); adjNear = r.beside; } catch (e) { $("adj-error").textContent = e.message; }
  drawAdjSubs();
}
let more = [];                          // Fassungen nach der zweiten: [{ path, name, track }]
const LANE = { en: { title: "Film", under: "Referenz: Bild und Länge kommen von hier", role: "Film", hint: "Der Film mit dem guten Bild. Hierher ziehen oder klicken, gern gleich beide Dateien zusammen", pick: "Film wählen" },
               de: { title: "Tonquelle", under: "Anzupassende Fassung: Dieser Ton wird angepasst", role: "Tonquelle", hint: "Die Fassung mit dem gewünschten Ton. Hierher ziehen oder klicken", pick: "Tonquelle wählen" },
               de2: { title: "Zweite Fassung", under: "Füllt Szenen, die in der ersten fehlen", role: "Zweite Fassung" } };
const lang = {}, track = { en: 0, de: 0, de2: 0 };
let nameTouched = false, dirTouched = false;

// Zwölf Bilder aus dem Film, gleichmäßig verteilt; sie erscheinen, sobald sie da sind
const STILLS = 12, stills = new Map();
function filmstrip(w, f) {
  const box = h("span", { className: "stills", "aria-hidden": "true" });
  if (!f.video) return box;
  const had = stills.get(w);
  if (had?.path !== f.path) {
    had?.pics.forEach(p => p.then(URL.revokeObjectURL, () => {}));
    stills.set(w, { path: f.path, pics: Array.from({ length: STILLS }, (_, i) =>
      get("still", { path: f.path, t: (f.duration * (i + .5) / STILLS).toFixed(1) }).then(b => URL.createObjectURL(b))) });
  }
  for (const pic of stills.get(w).pics) {
    const gap = h("i");
    box.append(gap);
    pic.then(u => gap.replaceWith(h("img", { src: u, alt: "" })), () => {});
  }
  return box;
}
// Der Ton als Hüllkurve: 120 Stichproben über die ganze Länge
const waves = new Map();
function levelsOf(path, rel) {
  const k = path + "|" + rel;
  if (!waves.has(k)) waves.set(k, get("levels", { path, track: rel }).then(r => Object.assign(r.levels, { loud: r.loud }), () => []));
  return waves.get(k);
}
function soundstrip(f, rel) {
  const wait = h("small", { className: "wait" }, "Tonkurve wird gelesen …"), box = h("span", { className: "wave", "aria-hidden": "true" }, wait);
  levelsOf(f.path, rel).finally(() => wait.remove()).then(v => {
    const svg = document.createElementNS(NS, "svg");
    svg.setAttribute("viewBox", `0 0 ${v.length * 5 || 5} 100`); svg.setAttribute("preserveAspectRatio", "none");
    v.forEach((x, i) => { const r = document.createElementNS(NS, "rect"); for (const [a, b] of [["x", i * 5], ["width", 3], ["y", 50 - 48 * x], ["height", 96 * x]]) r.setAttribute(a, b); svg.append(r); });
    box.append(svg);
    // Auffällig leise oder laut: gleich sagen, nicht erst nach dem Rechnen
    if (v.loud > -100 && (v.loud < -36 || v.loud > -9)) box.after(h("small", { className: "light gelb" }, v.loud < -36 ? "Sehr leise" : "Sehr laut, vielleicht übersteuert"));
  });
  return box;
}
// Mehrere Tonspuren: vor dem Start in jede hineinhören, gleich laut und an derselben Stelle
const hearAt = new Map();
function hearTracks(w, f) {
  const spots = [.35, .5, .2, .65, .8], k = f.path, name = a => /5\.1|7\.1|Stereo|Mono/.exec(a?.text)?.[0] || "", me = f.audio[track[w]];
  const same = /[57]\.1/.test(name(me)) && f.audio.some(a => a.lang && a.lang === me.lang && name(a) === "Stereo");
  const hear = async (a, b) => {
    if (playing?.btn === b) return player.pause();
    b.disabled = true; $("form-error").textContent = "";
    try { await play(await get("track_clip", { path: f.path, track: a.rel, t: (f.duration * spots[hearAt.get(k) || 0]).toFixed(1) })); } catch (e) { $("form-error").textContent = e.message; return; } finally { b.disabled = false; }
    const my = { btn: b, label: b.textContent }, p = player; playing = my; b.textContent = "Anhalten";
    const stop = () => { b.textContent = my.label; if (playing === my) playing = null; }; p.addEventListener("pause", stop, { once: true }); p.addEventListener("ended", stop, { once: true });
  };
  const at = h("button", { type: "button", className: "quiet", title: "Eine andere Stelle anhören", onclick: () => { hearAt.set(k, ((hearAt.get(k) || 0) + 1) % spots.length); at.textContent = `ab ${clock(f.duration * spots[hearAt.get(k)])}`; } }, `ab ${clock(f.duration * spots[hearAt.get(k) || 0])}`);
  return h("div", { className: "tone" }, h("span", {}, "Anhören"),
    h("div", { className: "seg" }, ...f.audio.slice(0, 8).map(a => h("button", { type: "button", title: name(a), onclick: e => hear(a, e.currentTarget) }, `Spur ${a.rel + 1}`))), at,
    same ? h("p", { className: "soft" }, "Dieselbe Sprache gibt es auch in Stereo. 5.1 ist bei alten Filmen oft nachträglich erzeugt, höre in beide hinein.") : null);
}
// So heißen die Formate im Alltag
const CODECS = { H264: "H.264", HEVC: "H.265", MPEG2VIDEO: "MPEG-2", MPEG4: "MPEG-4", MPEG1VIDEO: "MPEG-1", VC1: "VC-1", WMV3: "WMV", EAC3: "E-AC3", TRUEHD: "TrueHD", PCM_S16LE: "PCM", PCM_S24LE: "PCM" };
const codecName = t => t.replace(/^[A-Z0-9_]+/, x => CODECS[x] || x);
const inFile = a => { const [, codec = "", title = ""] = a.text.split(" – "); return [langName(a.lang) || "Sprache unbekannt", codecName(codec.replace(/, \d+ Hz.*/, "")), /^„/.test(title) ? title : ""].filter(Boolean).join(", "); };
// Dasselbe gegliedert, wie die Angaben zum Bild rechts daneben. Fehlt die Sprache in der Datei, steht das da
function soundFacts(a) {
  const [, codec = "", title = ""] = a.text.split(" – "), m = /^(.*) (Mono|Stereo|\d\.\d|\d+ Kan\.)$/.exec(codec.replace(/, \d+ Hz.*/, "")) || [null, codec, ""];
  return h("dl", { className: "filefacts" }, ...[["Sprache", langName(a.lang) || "Unbekannt"], ["Tonformat", codecName(m[1])], ["Kanäle", m[2]], ["Titel", /^„/.test(title) ? title : ""]].filter(x => x[1]).map(([k, x]) => h("div", {}, h("dt", {}, k), h("dd", {}, x))));
}
// Umbrochen wird an Punkten und Strichen, nicht mitten im Wort
const breakable = t => t.split(/(?<=[._ -])/).flatMap(x => [x, h("wbr", {})]);
const fileName = f => h("p", { className: "name", title: f.path, "data-own": "" }, ...breakable(f.name));
function fileFacts(f) {
  const [codec, size] = f.video ? f.video.split(", ") : ["nur Ton"];
  return h("dl", { className: "filefacts" }, ...[["Laufzeit", clock(f.duration)], ["Codec", codecName(codec)], ["Auflösung", size]].filter(x => x[1]).map(([k, x]) => h("div", {}, h("dt", {}, k), h("dd", {}, x))));
}
let langWas = null;                     // Sprache, bevor eine andere Tonspur gewählt wurde
const langName = c => c && conf.langs.find(l => l[0] === c)?.[1];
function drawLanes() {
  const both = !!(pick.en && pick.de), longest = Math.max(...["en", "de", "de2"].map(w => pick[w]?.duration || 0));
  for (const w of ["en", "de", "de2"]) {
    const f = pick[w], L = LANE[w], second = w === "de2";
    const open = () => browse("file", `${L.role} wählen`, (f || pick.de || pick.en)?.dir || conf.last_dir, p => second ? chooseSecond(p) : choose(w, p));
    const strip = f ? h("button", { type: "button", className: "strip", title: f.path, "aria-label": `${L.role}: ${f.name}. Andere Datei wählen`, onclick: open },
      w === "en" && f.video ? filmstrip(w, f) : soundstrip(f, track[w]), h("span", { className: "end", "aria-hidden": "true" }, clock(f.duration)))
      : h("button", { type: "button", className: "strip blank", title: L.hint, onclick: open }, h("strong", {}, L.pick));
    if (f) strip.style.width = `${Math.max(5, f.duration / longest * 100)}%`;
    const plate = f ? h("div", { className: "plate" }, h("h3", { title: L.under || "" }, L.title)) : "";
    // Alles zur Datei steht unter ihrem Bild, dort ist Platz für den ganzen Namen. Links steht nur, wofür die Fassung da ist
    const about = f ? h("div", { className: "filebox" }) : null, row = h("div", { className: "filerow" });
    if (f) {
      about.append(fileName(f), fileFacts(f), row);
      // Zu sehen ist nur, was in der Datei steckt. Die Liste aller Sprachen erscheint erst, wenn die Angabe fehlt, nicht passt oder jemand sie ändern will
      const many = f.audio.length > 1, now = f.audio.find(a => a.rel === track[w]) || f.audio[0], field = (text, why, box, aside) => h("div", { className: "tone", title: why }, h("span", {}, text), box, aside || null);
      const box = second ? null : field("Verwenden als", "Welche Sprache wird in dieser Tonspur gesprochen?", h("select", { "aria-label": `Sprache der Tonspur: ${L.role}`, onchange: e => { lang[w] = e.target.value; suggest(); } },
        ...conf.langs.map(([c, n]) => h("option", { value: c, selected: c === lang[w] }, n)))), fits = !!langName(now.lang) && now.lang === lang[w];
      const ask = second ? null : h("button", { type: "button", className: "quiet", title: "Stimmt die Angabe in der Datei nicht?", onclick: () => { ask.hidden = true; box.hidden = false; box.querySelector("select").focus(); } }, "Sprache ändern");
      if (box) { box.hidden = fits; ask.hidden = !fits; }
      if (!many) row.append(soundFacts(now), ask || "");
      else row.append(field("Tonspur", `In dieser Datei sind ${f.audio.length} Tonspuren. Wähle, welche verwendet wird`, h("select", { "aria-label": `Tonspur: ${L.role}`, onchange: e => { track[w] = +e.target.value; const a = f.audio.find(a => a.rel === track[w]);
          if (!second) { if (langName(a?.lang)) { if (w === "de") langWas ??= lang.de; lang[w] = a.lang; } project = null; drawTech(); } drawLanes(); if (!second) suggest(); } },
        ...f.audio.map(a => h("option", { value: a.rel, selected: a.rel === track[w] }, `Spur ${a.rel + 1}: ${inFile(a)}`))), ask));
      if (box) row.append(box);
      if (f.audio.length > 1) row.append(hearTracks(w, f));
      // Ohne Bild ist die Zuordnung unsicherer. Liegt dieselbe Aufnahme mit Bild daneben, genügt ein Klick
      if (w === "de" && !f.video) { const box = h("p", { className: "nopic", role: "status" }, "Diese Tonquelle hat kein Bild, die Zuordnung ist dann unsicherer. Hast du die Aufnahme auch mit Bild, nimm diese."); about.append(box);
        (f.twin ||= get("with_picture", { path: f.path, track: track[w] }).then(r => r.found, () => null)).then(x => { if (!x || !box.isConnected) return; box.replaceChildren("Diese Tonquelle hat kein Bild. Daneben liegt dieselbe Aufnahme mit Bild, damit wird die Zuordnung genauer: ", h("strong", { "data-own": "" }, x.name), " ",
          h("button", { type: "button", onclick: attempt(async () => { await choose("de", x.path); if (track.de !== x.track) { track.de = x.track; drawLanes(); await suggest(); } }) }, "Diese nehmen")); }); }
      if (second) row.append(h("button", { type: "button", onclick: () => { pick.de2 = null; drawLanes(); suggest(); } }, "Entfernen"));
      if (w === "de" && f.audio.length > 1) row.append(h("details", { className: "also" }, h("summary", {}, "Weitere Tonspuren mitnehmen"), ...f.audio.filter(a => a.rel !== track.de).map(a =>
        h("label", {}, h("input", { type: "checkbox", checked: extraDe.has(a.rel), onchange: e => { extraDe[e.target.checked ? "add" : "delete"](a.rel); } }), " " + a.text))));
      if (!second) row.append(h("button", { type: "button", className: "quiet other", onclick: open }, "Andere Datei"));
      if (f.parts?.length) row.append(h("button", { type: "button", title: f.parts.join(", "), onclick: async e => {
        const b = e.currentTarget; b.disabled = true; $("form-error").textContent = "";
        try { const p = await side("join", { path: f.path }, h("progress", {}), b); await (second ? chooseSecond(p) : choose(w, p)); } catch (x) { $("form-error").textContent = x.message; drawLanes(); }
      } }, `Alle ${f.parts.length} Teile verbinden`));
    }
    $("lane-" + w).replaceChildren(...plate ? [plate] : [], h("div", { className: "lane-main" }, h("div", { className: "lane-track" }, strip), ...about ? [about] : []));
  }
  // Untertitel der anzupassenden Fassung: nur anbieten, wenn es welche gibt
  if (adjFor !== (pick.de?.path || "")) { adjFor = pick.de?.path || ""; adjSubs = ownSubs().slice(0, 40); adjNear = []; }          // was zur Synchronfassung gehört, kommt mit, wenn man es nicht entfernt
  drawAdjSubs();
  if (!pick.de2) more = [];
  $("more-box").hidden = !both || !pick.de2;
  $("more").replaceChildren(...more.map((m, i) => h("li", {}, `${i + 3}. Fassung: ${m.name} `, h("button", { type: "button", className: "quiet", onclick: () => { more.splice(i, 1); drawLanes(); } }, "Entfernen"))));
  $("lane-de2").hidden = !both || !pick.de2; $("adding").hidden = !both || !!cutter; $("gap-add").hidden = !!pick.de2; drawThen();
  drawRefSubs();
  $("facts").hidden = $("setup").hidden = $("go").hidden = !both; for (const n of [1, 2, 3, 4, "goal"]) $("stage-" + n).hidden = !both; $("goal").hidden = !both; $("later").hidden = !both; $("restart").hidden = $("swap-row").hidden = !pick.en && !pick.de; $("lane-en").parentElement.classList.toggle("both", both);
  drawStages();
  drawView();
  drawProject();
  if (both) {
    const d = pick.en.duration - pick.de.duration;
    $("compare").textContent = Math.abs(d) < 1 ? "Beide Fassungen sind praktisch gleich lang."
      : `Die Tonquelle ist ${clock(Math.abs(d))} ${d > 0 ? "kürzer" : "länger"} als der Film.`;
  }
  summary();
}
$("more-add").addEventListener("click", () => browse("file", "Weitere Fassung wählen", pick.de2.dir, async path => {
  const f = await get("inspect", { path });
  if ([pick.en, pick.de, pick.de2, ...more].some(x => x.path === f.path)) throw new Error("Diese Datei ist schon dabei.");
  more.push({ path: f.path, name: f.name, track: (f.audio.find(a => a.lang === lang.de) || f.audio[0]).rel });
  drawLanes();
}));
async function chooseSecond(path) {
  const f = await get("inspect", { path });
  pick.de2 = f; track.de2 = (f.audio.find(a => a.lang === lang.de) || f.audio[0]).rel;
  drawLanes();
  suggest();
}
// Untertitel der Referenz, die sich für eingefügte Stellen eignen
function drawRefSubs() {
  const subs = (pick.en?.tracks || []).filter(t => t.kind === "sub"), was = $("subs_track").value;
  $("subs_track").replaceChildren(...subs.map(t => h("option", { value: t.rel }, [t.text, conf.langs.find(l => l[0] === t.lang)?.[1], t.title].filter(Boolean).join(", "))));
  if (subs.some(t => String(t.rel) === was)) $("subs_track").value = was;
  $("subs_mode").querySelector("[value=track]").disabled = !subs.length;
  if ($("subs_mode").value === "track" && !subs.length) $("subs_mode").value = "none";
}
// Übliche Einstellungen oder alle. Selten Gebrauchtes, das vom Üblichen abweicht, bleibt immer sichtbar
const fewView = () => localStorage.getItem("view") !== "full";
const extraDe = new Set();
let fromTv = false;              // Ist die anzupassende Fassung eine Aufnahme vom Fernseher? Gefragt wird nur einmal, in Schritt 3
function drawView() {
  document.body.dataset.view = fewView() ? "few" : "all";
  $("view-few").setAttribute("aria-pressed", String(fewView())); $("view-all").setAttribute("aria-pressed", String(!fewView()));
  const mode = $("subs_mode").value;
  $("simple-tv-yes").setAttribute("aria-pressed", String(fromTv)); $("simple-tv-no").setAttribute("aria-pressed", String(!fromTv));
  $("subs-auto").hidden = mode !== "auto"; $("subs-track").hidden = mode !== "track"; $("subs-file").hidden = mode !== "file";
  const rates = conf.bitrates?.[$("fmt").value] || [], was = $("bitrate").value;
  if ($("bitrate").dataset.for !== $("fmt").value) {
    $("bitrate").dataset.for = $("fmt").value;
    $("bitrate").replaceChildren(h("option", { value: "" }, "Automatisch"), ...rates.map(b => h("option", { value: b }, b.replace("k", " kbit/s"))));
    $("bitrate").value = rates.includes(was) ? was : "";
  }
  $("bitrate").disabled = !rates.length;
  for (const e of document.querySelectorAll("[data-needs]")) e.hidden = !$(e.dataset.needs).checked;
  for (const e of document.querySelectorAll(".f")) {
    const c = e.querySelector("select, input"), usual = conf.usual?.[c?.id];
    if (!e.classList.contains("x") && usual === undefined) continue;
    e.classList.toggle("chg", c && (c.type === "checkbox" ? c.checked !== !!usual : usual !== undefined ? String(c.value) !== String(usual) : !!c.value && c.value !== "0"));
  }
}
// Abweichendes ist mit einem Punkt gekennzeichnet, je Thema geht es mit einem Knopf zurück
const changedIn = p => p ? [...p.querySelectorAll(".f.chg")].map(e => e.querySelector("select, input")).filter(c => conf.usual?.[c.id] !== undefined) : [];
function drawUsual() {
  const p = document.querySelector(".fs:not([hidden])"), n = changedIn(p).length;
  let all = 0;
  for (const q of document.querySelectorAll(".fs")) { const k = changedIn(q).length; all += k; $("count-" + q.id.slice(2)).textContent = k ? `${k} geändert` : ""; }
  $("set-count").textContent = all ? `${all} geändert` : "";
  $("to-usual").hidden = !n; $("to-usual").textContent = `„${p?.dataset.title}“ auf Standard zurücksetzen (${n})`;
}
$("to-usual").addEventListener("click", () => { for (const c of changedIn(document.querySelector(".fs:not([hidden])"))) { if (c.type === "checkbox") c.checked = !!conf.usual[c.id]; else c.value = conf.usual[c.id]; } summary(); });
for (const [id, v] of [["view-few", "few"], ["view-all", "full"]]) $(id).addEventListener("click", () => { localStorage.setItem("view", v); drawView(); });
for (const [id, v] of [["simple-tv-yes", true], ["simple-tv-no", false]]) $(id).addEventListener("click", () => { fromTv = v; summary(); });
// Für die meisten Filme passt alles: Der Bereich startet zugeklappt und merkt sich, wenn du ihn öffnest
function openSet(on, keep) {
  $("set-body").hidden = !on; $("set-now").hidden = on; $("set-open").setAttribute("aria-expanded", String(on)); $("set-open").textContent = on ? "Zuklappen" : "Anpassen";
  if (keep) localStorage.setItem("setopen", on ? "1" : "");
}
$("set-open").addEventListener("click", () => openSet($("set-body").hidden, true));
openSet(localStorage.getItem("setopen") === "1");
// Aufklappmenüs: ein Klick daneben, ein Knopf darin oder Escape schliesst sie
document.addEventListener("pointerdown", e => { for (const m of document.querySelectorAll(".drop[open]")) if (!m.contains(e.target)) m.open = false; });
for (const m of document.querySelectorAll(".drop")) {
  m.addEventListener("click", e => { if (e.target.closest("button")) m.open = false; });
  m.addEventListener("keydown", e => { if (e.key === "Escape") { m.open = false; m.firstElementChild.focus(); } });
}
$("go-warn").lastElementChild.addEventListener("click", () => showSpot($("pair"), "adapt"));
$("will-edit").addEventListener("click", () => { openTab($("tab-file")); showSpot($("out_name"), "adapt"); });
// Suche über alle Gruppen, in Name und Erklärung, nicht in den Auswahllisten
const said = f => [...f.childNodes].filter(e => !e.matches?.("select, .with-button")).map(e => e.textContent).join(" ");
$("seek").addEventListener("input", () => {
  const words = $("seek").value.toLowerCase().split(/\s+/).filter(Boolean);
  $("setup").classList.toggle("seeking", !!words.length);
  let n = 0;
  for (const p of document.querySelectorAll(".fs")) {
    let here = 0;
    for (const f of p.querySelectorAll(".f")) { const hit = !words.length || words.every(w => [said(f), f.closest(".fg").firstElementChild.textContent, p.dataset.title].join(" ").toLowerCase().includes(w)); f.classList.toggle("miss", !hit); if (hit && !f.hidden) here++; }
    p.classList.toggle("empty", !here); n += here;
  }
  $("seek-none").hidden = n > 0;
});
$("seek").addEventListener("keydown", e => { if (e.key === "Enter") e.preventDefault(); if (e.key === "Escape") { $("seek").value = ""; $("seek").dispatchEvent(new Event("input")); } });
function summary() {
  if ($("setup").hidden) return;
  drawProfiles(); drawView(); drawUsual();
  const text = id => $(id).selectedOptions[0]?.textContent || "", list = (...x) => x.filter(Boolean).join(", ");
  const mkv = $("mux_mkv").checked, n = sub => tracks.filter(t => t.on && (t.kind === "sub") === sub).length;
  $("sum-file").textContent = $("out_name").value || "Name wird vorgeschlagen";
  $("sum-tracks").textContent = !mkv ? "Nur die neue Tonspur" : list(`${n(false)} Ton`, `${n(true)} Untertitel`, tracksTouched && "eigene Auswahl");
  const shift = +$("shift_ms").value;
  $("sum-sound").textContent = list($("fmt").selectedIndex ? text("fmt").replace(/ \(.*/, "") : "Format wie Quelle", $("channels").value !== "auto" && text("channels"),
    { max: "so laut wie möglich", ref: "laut wie Original", "lufs-23": "−23 LUFS" }[$("boost").value] || $("boost").value && text("boost"), $("restore").value && "aufgefrischt", $("declip").checked && "entzerrt", $("dynamics").value && "Dialoge angehoben");
  $("sum-check").textContent = list(fromTv ? "TV-Aufnahme" : "Keine TV-Aufnahme",
    $("no_cuts").checked && "keine Schnitte", $("sensitivity").value === "tolerant" && "tolerant", shift && `${Math.abs(shift)} ms ${shift > 0 ? "später" : "früher"}`, !cutter && ($("review").checked ? "mit Kontrolle" : "ohne Kontrolle"));
  $("sum-speech").textContent = list({ none: adjSubs.length ? "" : "Keine Untertitel", auto: "Untertitel automatisch", track: "Untertitel des Films", file: "eigene Untertitel" }[$("subs_mode").value], adjSubs.length ? `${adjSubs.length} Untertitel angepasst` : "", `Spracherkennung: ${text("whisper_model").replace(/ \(.*/, "")}`);
  $("set-now").replaceChildren(...(cutter ? ["check"] : ["check", "sound", "speech", "tracks"]).map(k => h("div", {}, h("dt", {}, $("tab-" + k).firstElementChild.textContent), h("dd", {}, $("sum-" + k).textContent))));
  drawStages();
  // Vom Ordner genügt das Ende, der ganze Weg steht beim Darüberfahren
  const dir = $("out_dir").value || "…", parts = dir.split(/[\\/]/).filter(Boolean), sep = dir.includes("\\") ? "\\" : "/";
  $("will-name").replaceChildren(...breakable(($("out_name").value || "die neue Datei") + (cutter ? "" : mkv ? "." + $("container").value : "")));
  $("mini-name").textContent = $("will-name").textContent; miniAt();
  const inside = !mkv ? [langName(lang.de)] : [...new Set([$("keep_orig").checked && lang.en, lang.de, ...then.map(x => x.lang)].filter(Boolean))].map(langName);
  $("will").replaceChildren(...[cutter ? ["Für", $("cutter").selectedOptions[0]?.textContent] : ["Sprachen", inside.filter(Boolean).join(", ")], ["Ordner", parts.length > 3 ? ["…", ...parts.slice(-2)].join(sep) : dir, dir], ["Dauer", needs(conf.pace_quick && project ? conf.pace_quick : conf.pace)]]
    .filter(x => x[1]).map(([k, x, all]) => h("div", {}, h("dt", {}, k), h("dd", all ? { title: all, "data-own": "" } : k === "Dauer" ? { title: "Geschätzt aus der Rechenzeit deiner letzten Filme" } : {}, x))));
  $("mini-more").textContent = [cutter ? $("cutter").selectedOptions[0]?.textContent : "", parts.at(-1), needs(conf.pace_quick && project ? conf.pace_quick : conf.pace)].filter(Boolean).join(", ");
  lookAhead();
}
const needs = pace => {
  if (!pace || !pick.en) return "";
  const n = Math.max(1, Math.round(pick.en.duration * pace / 60));
  return project && !conf.pace_quick ? `höchstens ${n} Minuten` : `etwa ${n} Minuten`;         // noch kein Vergleich, aber ohne Analyse geht es sicher schneller
};
// Zwei Wege: ein fertiger Film, oder nur die gefundenen Schnitte als Projekt für das eigene Schnittprogramm. Die Wahl gilt, bis jemand sie ändert
const goalWord = busy => busy ? "In die Warteschlange" : cutter ? "Projekt erstellen" : "Film erstellen";
function setGoal(k) {
  cutter = k; if (k) $("cutter").value = k;
  $("goal-film").setAttribute("aria-pressed", String(!k)); $("goal-cut").setAttribute("aria-pressed", String(!!k)); $("cutter-row").hidden = !k; $("clip-box").hidden = !!k;
  // Weitere Sprachen, zweite Fassung und Untertitel gibt es nur im fertigen Film. Der Schritt bleibt stehen und sagt das, damit nichts verspringt
  if (pick.en && pick.de) $("adding").hidden = !!k; $("stage-2").classList.toggle("moot", !!k);
  $("stage-2").querySelector(".stage-need").title = k ? "Weitere Sprachen, eine zweite Aufnahme und Untertitel gibt es nur im fertigen Film. Schon Gewähltes bleibt gemerkt." : ""; if (conf.cutters) drawStages(); $("then").hidden = $("lane-de2").classList.toggle("off", !!k);
  $("start").textContent = $("mini-start").textContent = goalWord(jobsBusy); if (conf.cutters) summary();
}
let jobsBusy = false;
$("goal-film").addEventListener("click", () => setGoal(""));
$("goal-cut").addEventListener("click", () => setGoal(cutter || localStorage.getItem("cutterprog") || "shotcut"));
$("cutter").addEventListener("change", e => { localStorage.setItem("cutterprog", e.target.value); setGoal(e.target.value); });
$("mini-start").addEventListener("click", () => $("start").click());
$("mini-show").addEventListener("click", () => $("go").scrollIntoView({ block: "end", behavior: "smooth" }));
// Solange der Abschnitt „Erstellen“ nicht zu sehen ist, bleibt unten nur eine schmale Zeile mit Name und Knopf
const miniAt = () => { const r = $("go").getBoundingClientRect(); $("go-mini").hidden = $("go").hidden || !r.height || r.top < innerHeight - 40; };
if (window.IntersectionObserver) new IntersectionObserver(miniAt, { rootMargin: "0px 0px -40px" }).observe($("go"));
addEventListener("resize", miniAt);
// Was am Ziel im Weg ist, soll vor dem Rechnen auffallen und nicht danach
let aheadTimer = null, aheadNo = 0;
function lookAhead() {
  clearTimeout(aheadTimer);
  if (!pick.en || !pick.de || cutter) return $("go-notes").replaceChildren();
  aheadTimer = setTimeout(async () => {
    const no = ++aheadNo, box = $("go-notes"), gb = n => (n / 1e9).toFixed(1).replace(".", ",");
    if (!pick.en || !pick.de || cutter) return;
    const r = await get("target", { en_path: pick.en.path, de_path: pick.de.path, en_track: track.en, de_track: track.de, out_dir: $("out_dir").value, out_name: $("out_name").value, container: $("container").value, mux_mkv: $("mux_mkv").checked, film_folder: $("film_folder").checked }).catch(() => null);
    if (!r || no !== aheadNo) return;
    const other = h("button", { type: "button", className: "quiet", onclick: () => $("will-edit").click() }, "Anderer Name");
    box.replaceChildren(...[r.there === "source" && h("li", {}, "So heißt schon eine der beiden Quellen. ", other),
      r.there === "film" && h("li", {}, $("keep_better").checked && $("grade").checked ? "Unter diesem Namen liegt schon ein Film. Behalten wird der bessere von beiden. " : "Unter diesem Namen liegt schon ein Film. Er wird ersetzt. ", other),
      r.free !== null && r.free < r.need && h("li", {}, `Im Zielordner sind nur ${gb(r.free)} GB frei, gebraucht werden etwa ${gb(r.need)} GB.`)].filter(Boolean));
  }, 400);
}
// Grün heisst: Hier ist etwas gemacht. Freiwilliges, das niemand angerührt hat, bleibt grau
const pairKey = () => JSON.stringify([pick.en.path, track.en, pick.de.path, track.de]);
let pairSaid = null;             // Ergebnis von „Ist das derselbe Film?“, gilt nur für genau diese Dateien und Tonspuren
let setBase = null;
const setNow = () => JSON.stringify([profileNow(), $("no_cuts").checked, $("follow_picture").checked, $("shift_ms").value, $("channel_map").value]);
function drawStages() {
  const both = !!(pick.en && pick.de), own = both ? adjSubs.filter(x => x.path).length : 0, second = both ? !!pick.de2 + more.length : 0;        // Untertitel aus der Datei selbst kommen von allein mit und zählen nicht
  const mark = (n, state, text) => { const e = $("stage-" + n), t = e.querySelector(".stage-need"); e.classList.toggle("done", state === "done"); t.classList.toggle("must", state === "must"); if (t.textContent !== text) t.textContent = text; };
  mark(1, both ? "done" : "must", both ? "Erledigt" : "Pflicht");
  const added = [then.length && (then.length === 1 ? "1 Sprache" : `${then.length} Sprachen`), second && (second === 1 ? "1 Fassung" : `${second} Fassungen`), own && `${own} Untertitel`].filter(Boolean).join(", ");
  mark(2, both && added && !cutter ? "done" : "", cutter ? "Entfällt" : both && added || "Optional");
  const said = both && pairSaid?.key === pairKey() ? pairSaid.verdict : "", warn = $("go-warn");
  warn.hidden = !said || said === "same"; warn.firstElementChild.textContent = said === "different" ? "Das scheinen zwei verschiedene Filme zu sein." : "Der Schnelltest ist nicht sicher, ob beide Fassungen zusammengehören.";
  mark(3, said === "same" ? "done" : said ? "must" : "", said === "same" ? "Geprüft" : said ? "Bitte ansehen" : "Optional");
  if (!both) setBase = null; else if (setBase === null) setBase = setNow();          // verglichen wird mit dem, was beim Wählen der Dateien galt
  const set = both && setBase !== setNow();
  mark(4, set ? "done" : "", set ? "Angepasst" : "Optional");
}
for (const t of ["input", "change"]) $("new").addEventListener(t, summary);
// ---------------------------------------------------------------- Profile: alles, was nicht vom einzelnen Film abhängt
const profileNow = () => ({ ...Object.fromEntries([...SELECTS.map(k => [k, $(k).value]), ...BOXES.map(k => [k, $(k).checked]), ...NUMS.map(k => [k, +$(k).value])]),
  release: $("rules-on").checked ? { group: $("r-group").value, template: $("r-template").value } : null });
// Vergleichbar machen: ein Profil gilt nur als gewählt, solange alles noch so eingestellt ist
const same = v => { const n = profileNow(); return Object.entries(v).filter(([k]) => k in n).every(([k, x]) => JSON.stringify(k === "release" && x && !x.template ? { ...x, template: conf.release.template } : x) === JSON.stringify(n[k])); };
// Der Standard von DubSplice, so weit er in diesem Bereich steht. Programmeinstellungen wie der Vorrang anderer Programme gehören nicht dazu
const STD = "\u0000", usualHere = () => Object.fromEntries(Object.entries(conf.usual || {}).filter(([k]) => $(k)?.closest("#set-body")));
const isUsual = () => !$("rules-on").checked && Object.entries(usualHere()).every(([k, x]) => $(k).type === "checkbox" ? $(k).checked === !!x : String($(k).value) === String(x));
let ownBefore = null, applied = null;       // eigener Stand vor dem ersten Profil, und was das letzte Profil hinterlassen hat
function drawProfiles() {
  const names = Object.keys(conf.profiles), given = n => n.startsWith("Vorlage:"), mine = names.filter(n => !given(n)), untouched = applied && applied.now === JSON.stringify(profileNow());
  const cur = untouched && (applied.name in conf.profiles || applied.name === STD || applied.name === "") ? applied.name : isUsual() ? STD : names.find(n => same(conf.profiles[n])) || "";
  const one = n => h("option", { value: n, selected: n === cur }, n.replace(/^Vorlage: /, "")), group = (label, xs) => xs.length ? h("optgroup", { label }, ...xs.map(one)) : null;
  $("profile").replaceChildren(...[h("option", { value: "", selected: !cur }, "Eigene Einstellungen"), h("option", { value: STD, selected: cur === STD }, "Standard"), group("Vorlagen", names.filter(given)), group("Eigene Profile", mine)].filter(Boolean));
  $("profile-drop").hidden = !mine.includes(cur); $("profile-save").hidden = mine.includes(cur);
  drawClipWith();
}
// "input" kommt vor "change" und zeichnet die Liste neu; die Wahl muss vorher angewendet sein
$("profile").addEventListener("input", e => { e.stopPropagation(); useProfile($("profile").value); });
function applyValues(v) {
  const put = ([k, x]) => { if (k === "release" || !$(k)) return; if (typeof x === "boolean") $(k).checked = x; else $(k).value = x; if (k === "fmt") drawView(); };
  const all = Object.entries(v); all.filter(([k]) => k === "fmt").forEach(put); all.filter(([k]) => k !== "fmt").forEach(put);        // die Bitraten hängen vom Format ab
  $("rules-on").checked = !!v.release;
  if (v.release) { $("r-group").value = v.release.group; $("r-template").value = v.release.template || conf.release.template; }
}
// Vorlagen legen nur einen Teil fest. Damit sich beim Durchklicken nichts ansammelt, beginnt jede wieder beim eigenen Stand
function useProfile(name) {
  const v = name === STD ? usualHere() : name ? conf.profiles[name] : {};
  if (!v) return;
  const now = profileNow();
  if (!applied || applied.now !== JSON.stringify(now)) ownBefore = now;
  applyValues(ownBefore); if (name) applyValues(v);
  resetTracks(); drawView();
  applied = { name, now: JSON.stringify(profileNow()) };
  suggest(); summary();
}
$("profile-save").addEventListener("click", attempt(async () => {
  const name = prompt("Name des Profils, zum Beispiel „VHS auf DVD“:");
  if (!name?.trim()) return;
  if (conf.profiles[name.trim()] && !confirm(`Das Profil „${name.trim()}“ gibt es schon. Überschreiben?`)) return;
  conf.profiles = (await post("profile_save", { name, values: profileNow() })).profiles; applied = null;
  drawProfiles();
}));
$("profile-drop").addEventListener("click", attempt(async () => {
  const name = $("profile").value;
  if (!confirm(`Das Profil „${name}“ löschen? Die Einstellungen bleiben, wie sie sind.`)) return;
  conf.profiles = (await post("profile_drop", { name })).profiles;
  drawProfiles();
}));
// Alle Profile nebeneinander: eine Zeile je Einstellung, was vom heutigen Stand der Seite abweicht, ist hervorgehoben
function labelOf(k) {
  const e = $(k), l = e?.closest(".f"); if (!l) return null;
  const t = l.tagName !== "LABEL" && l.querySelector("label") || l;
  return [...t.childNodes].filter(n => n.nodeType === 3).map(n => n.textContent).join(" ").replace(/\s+/g, " ").trim() || k;
}
function valueOf(k, v) {
  if (typeof v === "boolean") return v ? "Ja" : "Nein";
  const o = $(k)?.tagName === "SELECT" && [...$(k).options].find(x => x.value === String(v));
  return o ? o.textContent.replace(/ \(.*\)$/, "") : v === "" || v === null || v === undefined ? "–" : String(v).replace(".", ",");
}
function drawMatrix() {
  const now = profileNow(), names = Object.keys(conf.profiles), all = { "Jetzt eingestellt": now, ...conf.profiles }, only = $("matrix-diff").checked;
  const keys = Object.keys(now).filter(k => k !== "release" && labelOf(k) && names.some(n => k in conf.profiles[n]));
  const rows = keys.map(k => [k, Object.values(all).map(p => k in p ? valueOf(k, p[k]) : null)]).filter(([, vs]) => !only || new Set(vs.filter(v => v !== null)).size > 1);
  $("matrix-body").replaceChildren(!names.length ? h("p", {}, "Es gibt noch keine Profile.") : h("table", { className: "matrix" },
    h("thead", {}, h("tr", {}, h("th", {}, "Einstellung"), ...Object.keys(all).map((n, i) => h("th", { scope: "col" }, n.replace(/^Vorlage: /, ""), i && n.startsWith("Vorlage:") ? h("small", {}, "Vorlage") : null,
      i ? h("button", { type: "button", className: "quiet", onclick: () => { useProfile(n); $("matrix").close(); } }, "Anwenden") : null)))),
    h("tbody", {}, ...rows.map(([k, vs]) => h("tr", {}, h("th", { scope: "row" }, labelOf(k)), ...vs.map((v, i) => h("td", { className: v === null ? "soft" : i && v !== vs[0] ? "other" : "", title: v === null ? "Dieses Profil lässt die Einstellung, wie sie ist" : "" }, v === null ? "bleibt" : v)))))),
    only ? h("p", { className: "soft" }, `${keys.length - rows.length} Einstellungen sind überall gleich.`) : "");
}
$("profile-table").addEventListener("click", () => { drawMatrix(); $("matrix").showModal(); });
$("matrix-diff").addEventListener("change", drawMatrix);
$("matrix-close").addEventListener("click", () => $("matrix").close());
function saveJson(d, name) {
  const a = h("a", { href: URL.createObjectURL(new Blob([JSON.stringify(d, null, 1)], { type: "application/json" })), download: name });
  a.click(); URL.revokeObjectURL(a.href);
}
$("profile-export").addEventListener("click", attempt(async () => {
  const d = await get("profile_export");
  if (!Object.keys(d.profiles).length) return banner("Es gibt noch keine eigenen Profile.");
  saveJson(d, "DubSplice-Profile.json");
}));
$("profile-import").addEventListener("click", () => $("profile-file").click());
$("profile-file").addEventListener("change", attempt(async e => {
  const f = e.target.files[0]; e.target.value = "";
  if (!f) return;
  let data; try { data = JSON.parse(await f.text()); } catch { throw new Error("Das ist keine Profil-Datei von DubSplice."); }
  conf.profiles = (await post("profile_import", { data })).profiles; drawProfiles();
}));
// ---------------------------------------------------------------- Spuren der neuen Datei
let tracks = [], tracksTouched = false;
function resetTracks() {
  tracksTouched = false;
  const on = $("keep_orig").checked;
  tracks = !pick.en?.tracks.length ? [] : [{ kind: "new", rel: 0, on: true, title: "", lang: "", flags: [], default: true, src: {} },
    ...pick.en.tracks.map(t => ({ ...t, flags: [...t.flags], on, default: t.kind === "sub" && t.default, src: t }))];
  applyOrder(); drawTracks();
}
// Reihenfolge, Auswahl und Standard für künftige Filme. Wiedererkannt wird eine Spur an Art, Sprache und Kennzeichen, nicht an ihrem Platz
const trackSort = t => t.kind === "new" ? "new" : [t.kind, t.lang || "?", ...t.flags.filter(f => ["forced", "comment", "hearing_impaired", "visual_impaired"].includes(f)).sort()].join(" ");
const trackOrder = () => { try { return JSON.parse(localStorage.getItem("trackorder") || "null"); } catch { return null; } };
function applyOrder() {
  const list = trackOrder(); if (!list || !tracks.length) return;
  const at = t => { const i = list.findIndex(x => x.sort === trackSort(t)); return i < 0 ? list.length : i; }, sub = t => t.kind === "sub";
  tracks = tracks.map((t, i) => [t, i]).sort(([a, i], [b, j]) => sub(a) - sub(b) || at(a) - at(b) || i - j).map(x => x[0]);
  for (const kind of [false, true]) {
    const mine = tracks.filter(t => sub(t) === kind); let std = false;
    for (const t of mine) { const x = list[at(t)]; if (!x) { t.default = false; continue; } if (t.kind !== "new" && $("keep_orig").checked) t.on = x.on; t.default = t.on && x.default && !std; std ||= t.default; }
    if (!kind && !std) mine.find(t => t.kind === "new").default = true;
  }
}
$("tracks-keep").addEventListener("click", () => {
  const seen = new Set(); localStorage.setItem("trackorder", JSON.stringify(tracks.map(t => ({ sort: trackSort(t), on: t.on, default: t.default })).filter(x => !seen.has(x.sort) && seen.add(x.sort))));
  tracksTouched = true; drawTracks(); });
$("tracks-forget").addEventListener("click", () => { localStorage.removeItem("trackorder"); resetTracks(); });
function drawTracks(focus) {
  $("tracks-box").hidden = !tracks.length || !$("mux_mkv").checked;
  $("tracks-none").hidden = !$("tracks-box").hidden;
  $("tracks-none").textContent = $("mux_mkv").checked ? "Der Film hat kein Bild, deshalb entsteht nur die neue Tonspur." : "Ohne MKV entsteht nur die neue Tonspur als eigene Datei.";
  $("tracks-reset").hidden = !tracksTouched || $("tracks-box").hidden;
  const kept = trackOrder(), same = kept && JSON.stringify(kept) === JSON.stringify(tracks.map(t => ({ sort: trackSort(t), on: t.on, default: t.default })).filter((x, i, l) => l.findIndex(y => y.sort === x.sort) === i));
  $("tracks-keep").hidden = $("tracks-box").hidden || !tracksTouched || !!same; $("tracks-forget").hidden = $("tracks-box").hidden || !kept;
  const change = (fn, key) => () => { fn(); tracksTouched = true; drawTracks(key); };
  $("tracks").replaceChildren(...tracks.map((t, i) => {
    const sub = t.kind === "sub", isNew = t.kind === "new", id = t.kind + t.rel, same = o => o && (o.kind === "sub") === sub;
    const name = isNew ? "Neue Tonspur" : `${sub ? "Untertitel" : "Originalton"} ${t.rel + 1}`;
    // Verschieben nur unter seinesgleichen: Ton steht in der Datei immer vor den Untertiteln
    const go = d => { [tracks[i], tracks[i + d]] = [tracks[i + d], tracks[i]]; };
    const btn = (d, label, sign) => h("button", { type: "button", id: `mv${d}-${id}`, disabled: !same(tracks[i + d]), "aria-label": `${name} ${label}`, title: label,
      onclick: change(() => go(d), `mv${d}-${id}`) }, sign);
    const flag = f => h("label", {}, h("input", { type: "checkbox", id: `${f}-${id}`, checked: t.flags.includes(f), disabled: !t.on,
      onchange: change(() => { t.flags = t.flags.includes(f) ? t.flags.filter(x => x !== f) : [...t.flags, f]; }, `${f}-${id}`) }), conf.flags[f]);
    return h("li", { className: [isNew ? "new" : "", t.on ? "" : "out"].join(" ").trim() },
      h("input", { type: "checkbox", id: "on-" + id, checked: t.on, disabled: isNew, "aria-label": `${name} übernehmen`,
        onchange: change(() => { t.on = !t.on; if (!t.on && t.default) { t.default = false; if (!sub) tracks.find(x => x.kind === "new").default = true; } }, "on-" + id) }),
      h("span", {}, h("strong", {}, name), " ", h("span", { className: "soft" }, isNew ? "" : t.text)),
      h("input", { type: "text", value: t.title, disabled: !t.on, spellcheck: false, placeholder: isNew ? "Name wie eingestellt" : "Ohne Namen", "aria-label": `Name: ${name}`,
        oninput: e => { t.title = e.target.value; tracksTouched = true; $("tracks-reset").hidden = false; } }),
      h("select", { disabled: !t.on, "aria-label": `Sprache: ${name}`, onchange: e => { t.lang = e.target.value; tracksTouched = true; $("tracks-reset").hidden = false; } },
        ...(isNew ? [h("option", { value: "" }, "Wie oben")] : t.src.lang ? [] : [h("option", { value: "" }, "Unbekannt")]),
        ...(isNew ? [] : conf.langs).map(([c, l]) => h("option", { value: c, selected: c === t.lang }, l))),
      h("span", { className: "move" }, btn(-1, "nach oben", "↑"), btn(1, "nach unten", "↓")),
      h("div", { className: "flags" }, h("label", {}, h("input", { type: "checkbox", id: "std-" + id, checked: t.default, disabled: !t.on || (!sub && t.default),
        onchange: change(() => { const v = !t.default; tracks.filter(same).forEach(o => { o.default = false; }); t.default = v; }, "std-" + id) }), "Standard im Player"),
        ...(isNew ? [] : sub ? ["forced", "hearing_impaired", "comment"] : ["original", "comment", "visual_impaired"]).map(flag)));
  }));
  if (release()) later();
  summary();
  if (focus) { const e = $(focus); if (e && !e.disabled) e.focus(); else if (focus.startsWith("mv")) $(focus.replace(/^mv(-?)1/, (m, s) => s ? "mv1" : "mv-1"))?.focus(); }
}
// Nur Geändertes mitschicken: Was unverändert ist, übernimmt DubSplice Bit für Bit aus der Quelle
function trackData() {
  const s = JSON.stringify;
  return tracks.filter(t => t.on).map(t => ({ kind: t.kind, rel: t.rel, default: t.default,
    title: t.kind === "new" ? t.title || null : t.title === t.src.title ? null : t.title,
    lang: t.kind === "new" || t.lang === t.src.lang ? null : t.lang, flags: t.kind === "new" || s(t.flags) === s(t.src.flags) ? null : t.flags }));
}
$("tracks-reset").addEventListener("click", resetTracks);
$("keep_orig").addEventListener("change", resetTracks);
$("mux_mkv").addEventListener("change", () => drawTracks());
// ---------------------------------------------------------------- Projekt: Analyse übernehmen statt neu rechnen
let project = null;
function drawProject() {
  $("project").replaceChildren(...project ? [h("strong", {}, "Projekt"), h("span", { title: project.path }, `${project.name}, vom ${new Date(project.created.replace(" ", "T")).toLocaleString(ENGLISH ? "en-GB" : "de-DE", { dateStyle: "medium", timeStyle: "short" })}. Die Analyse wird übernommen.`),
    h("button", { type: "button", className: "quiet", onclick: () => { project = null; drawProject(); } }, "Neu analysieren")]
    : []);
  $("project").hidden = !$("project").children.length; $("times-row").hidden = !!project; $("entry").hidden = !!(pick.en || pick.de);
}
$("project-open").addEventListener("click", () => browse("project", "Projekt öffnen", $("out_dir").value || conf.last_dir, openProject));
$("times-load").addEventListener("click", () => $("times-file").click());
$("times-file").addEventListener("change", attempt(async e => {
  const f = e.target.files[0]; e.target.value = "";
  if (!f) return;
  const bar = $("times-bar"), text = $("times-text"), data = await f.text(); bar.hidden = false; text.textContent = "Startet …";
  try {
    const r = await side("times", { data, ...source(), out_dir: $("out_dir").value, out_name: $("out_name").value }, bar, text);
    await openProject(r.project); banner(r.text, true);
  } catch (x) { text.textContent = x.message; bar.hidden = true; }
}));
let goalWas = "";
async function openProject(path) {
  const p = await get("project", { path });
  project = null;
  lang.en = p.ref_lang; lang.de = p.adj_lang;
  pick.en = pick.de = null;
  await choose("en", p.en_path);
  await choose("de", p.de_path);
  track.en = p.en_track; track.de = p.de_track;
  fromTv = !!p.tv_recording;
  $("out_dir").value = p.out_dir; dirTouched = true;
  $("out_name").value = p.out_name; nameTouched = true;
  project = p; setBase = null; setGoal("");          // ein Projekt öffnet man, um im Editor weiterzuarbeiten
  drawLanes();
}
// Vom Befund an die Stelle: Der Schnittplan öffnet sich ohne neue Analyse, die Lücke ist gewählt und die Vorschläge stehen schon da
let fixAt = null;
async function fixSpots(project, places, shift = 0) {
  fixAt = places.map(([a, b]) => [a + shift, Math.max(b, a + .5) + shift]);
  if (!await intoEditor(project)) fixAt = null;
}
// Ein fertiger Film geht mit einem Klick im Editor auf. Früher füllte sich nur das Formular, und niemand wusste, dass er dort noch starten muss
let loadNote = false;
async function intoEditor(project) {
  const before = (await get("state")).jobs.find(j => j.status === "läuft")?.name; await openProject(project); openMode("adapt"); $("review").checked = true;
  await begin(null);
  if ($("form-error").textContent) return false;
  openMode("jobs"); scrollTo({ top: 0 }); banner(before ? `Der Film öffnet sich im Editor, sobald „${before}“ fertig oder geschlossen ist.` : "Der Film wird für den Editor geladen. Das dauert meist unter einer Minute.", true); loadNote = true;
  return true;
}
const fixButton = (project, places, shift) => h("button", { type: "button", className: "quiet", title: "Öffnet den Schnittplan an dieser Stelle, ohne neue Analyse", onclick: attempt(() => fixSpots(project, places, shift)) }, places.length === 1 ? "Stelle korrigieren" : "Stellen korrigieren");
async function choose(w, path) {
  const f = await get("inspect", { path });
  $("roles").hidden = true;
  pick[w] = f;
  project = null; mkvIds = [];
  if (w === "de") { extraDe.clear(); if (langWas) lang.de = langWas; langWas = null; }        // die Sprache einer Tonspur der vorigen Datei gilt nicht für diese
  if (w === "en") resetTracks();
  const own = f.audio.find(a => a.lang === lang[w]) || f.audio[0];
  track[w] = own.rel;
  if (w === "en" && own.lang && conf.langs.some(l => l[0] === own.lang)) lang.en = own.lang;        // ein chinesischer Film ist nicht Englisch, nur weil das eingestellt ist
  if (w === "de") {
    fromTv = !!f.tv;
    $("tv-hint").textContent = f.tv === null ? "" : `Vorschlag wegen: ${f.tv_why}.`;
  } else if (!dirTouched) $("out_dir").value = conf.home.there ? conf.home.out : f.dir;
  clearChecks();
  drawLanes();
  drawTech(); drawFacts();
  await suggest();
}
// ---------------------------------------------------------------- Technischer Vergleich
let techNo = 0;
const COPY = "Als Text kopieren";
$("tech-copy").addEventListener("click", attempt(async () => {
  const rows = [...$("tech-table").rows].map(r => [...r.cells].map(c => c.textContent)), wide = [0, 1].map(k => Math.max(...rows.map(r => r[k].length)) + 2);
  const text = [pick.en?.path, pick.de?.path].map((x, k) => `${rows[0][k + 1]}: ${String(x || "").split(/[\\/]/).pop()}`).concat("", rows.map(r => (r[0].padEnd(wide[0]) + r[1].padEnd(wide[1]) + r[2]).trimEnd())).join("\n");
  try { await navigator.clipboard.writeText(text); $("tech-copy").textContent = "Kopiert"; setTimeout(() => { $("tech-copy").textContent = COPY; }, 2000); } catch { prompt(COPY, text); }
}));
async function drawTech() {
  const no = ++techNo, both = pick.en && pick.de; $("picture-pair").hidden = true; $("picture-row").hidden = !(both && pick.en.video && pick.de.video);
  $("tech").hidden = true; $("tech-swap").replaceChildren(); $("tech-notes").replaceChildren();
  if (!both) return;
  const t = await get("tech", source()).catch(() => null);
  if (!t || no !== techNo) return;
  $("tech").hidden = false;
  const wrong = n => /vertauscht/.test(n);        // nur das verlangt eine Handlung, der Rest steht zugeklappt
  $("tech-swap").replaceChildren(...t.notes.filter(wrong).map(n => h("li", { className: "row" }, n, h("button", { type: "button", onclick: attempt(swap) }, "Dateien tauschen"))));
  $("tech-notes").replaceChildren(...t.notes.filter(n => !wrong(n)).map(n => h("li", {}, n)));
  $("tech-table").replaceChildren(h("thead", {}, h("tr", {}, h("th", {}), h("th", {}, "Film"), h("th", {}, "Tonquelle"))),
    h("tbody", {}, ...t.rows.map(r => h("tr", { className: r.same ? "same" : "" }, h("td", {}, r.label), h("td", {}, r.a), h("td", {}, r.b)))));
  // Mehrere Spuren derselben Sprache: Klingt eine andere deutlich besser? Das zu messen dauert, der Rest steht schon da
  const me = pick.de.audio[track.de], file = pick.de.path;
  if (!me?.lang || pick.de.audio.filter(a => a.lang === me.lang).length < 2) return;
  const b = await get("better_track", { path: file, track: track.de }).catch(() => null);
  if (!b?.points || no !== techNo) return;
  $("tech-swap").append(h("li", { className: "row" }, `Tonspur ${b.rel + 1} derselben Datei klingt besser: ${b.points} statt ${b.now} von 100.${b.why ? ` Bei der gewählten: ${b.why}.` : ""}`, h("button", { type: "button", onclick: () => { track.de = b.rel; project = null; drawLanes(); drawTech(); } }, `Tonspur ${b.rel + 1} nehmen`)));
}
// Was über den Film bekannt ist: gekürzt? Originalton dabei? Ein Knopf stellt die richtige Spur ein
let factsNo = 0;
async function drawFacts() {
  const no = ++factsNo; $("film-notes").replaceChildren(); $("film-known").replaceChildren(); $("film-card").hidden = true;
  if (!(pick.en && pick.de)) return;
  const r = await get("film_facts", source()).catch(() => null);
  if (!r || no !== factsNo) return;
  if (r.film) {           // schon beim Auswählen zeigen, als welcher Film die Dateien erkannt wurden
    const f = r.film, box = h("div", { className: "known" }, h("div", {}, h("strong", { "data-own": "" }, f.title + (f.year ? ` (${f.year})` : "")),
      h("dl", { className: "filefacts", title: `Erkannt über ${f.source}` }, ...[["Originalsprache", f.language], ["Laufzeit", f.mins && `${Math.round(f.mins)} Minuten`]].filter(x => x[1]).map(([k, x]) => h("div", {}, h("dt", {}, k), h("dd", {}, x)))),
      h("button", { type: "button", className: "quiet", onclick: () => $("name-open").click() }, "Anderer Film?"), filmLinks(linkBox(), { path: pick.en.path, cover: 1 })));
    $("film-known").replaceChildren(box);
    get("film_picture", { path: pick.en.path, cover: 1 }).then(b => { if (no === factsNo) box.prepend(h("img", { className: "poster", alt: "", src: URL.createObjectURL(b) })); }).catch(() => {});
  }
  $("film-notes").replaceChildren(...r.notes.map(n => h("li", {}, n.text + " ", n.pick ? h("button", { type: "button", onclick: () => { [track.en, lang.en] = n.pick; drawLanes(); drawFacts(); later(); } }, "Einstellen") : null)));
  if (!r.film) $("film-known").replaceChildren(r.guess?.title ? h("strong", { "data-own": "" }, r.guess.title + (r.guess.year ? ` (${r.guess.year})` : "")) : "", h("p", { className: "soft" }, r.guess?.title ? "So steht es in den Namen. Nachgeschlagen und eindeutig gefunden wurde der Film nicht, deshalb fehlen Cover, Laufzeit und Links." : "Film nicht erkannt."), h("div", { className: "row" }, h("button", { type: "button", onclick: () => $("name-open").click() }, "Film suchen")));
  $("film-card").hidden = false;
}
async function swap() {
  const [a, b] = [pick.en?.path, pick.de?.path];      // die Sprachen gehören zur Rolle, nicht zur Datei
  pick.en = pick.de = null;
  if (b) await choose("en", b);
  if (a) await choose("de", a);                       // ist erst eine gewählt, wandert sie auf den anderen Platz
}
// ---------------------------------------------------------------- Name, auf Wunsch nach Release-Regeln
const RULES = ["video_source", "group", "audio_source", "dub_type", "audio_source2", "dub_type2", "title", "year", "edition", "template"];
const release = () => $("rules-on").checked ? Object.fromEntries(RULES.map(k => [k, $("r-" + k).value])) : null;
const source = () => ({ en_path: pick.en.path, de_path: pick.de.path, en_track: track.en, de_track: track.de, ref_lang: lang.en, adj_lang: lang.de });
let nameNo = 0, nameTimer = null;
async function suggest() {
  clearTimeout(nameTimer);
  $("rules-body").hidden = !$("rules-on").checked;
  document.querySelectorAll(".r2").forEach(e => { e.hidden = !pick.de2; });
  if (!(pick.en && pick.de)) return;
  const no = ++nameNo;
  let r;
  try {
    r = await post("name", { ...source(), release: release(), keep_orig: $("keep_orig").checked, mux_mkv: $("mux_mkv").checked,
      tracks: tracksTouched ? trackData() : [] });
  } catch (e) { if (no === nameNo) $("rules-note").textContent = e.message; return; }
  if (no !== nameNo) return;
  if (!nameTouched) $("out_name").value = r.name;
  summary(); autoName();
  $("rules-note").replaceChildren(...!release() ? [] : [(r.missing.length ? `Noch unbekannt und deshalb nicht im Namen: ${r.missing.join(", ")}. ` : "") +
    (nameTouched ? `Nach den Regeln hieße die Datei ${r.name}. Leere das Namensfeld, um das zu übernehmen.` : "")]);
  for (const [id, found] of [["r-video_source", r.video_source], ["r-audio_source", r.audio_source]])
    $(id).options[0].textContent = found ? `Erkannt: ${found}` : "Unbekannt";
}
const later = () => { clearTimeout(nameTimer); nameTimer = setTimeout(suggest, 300); };
for (const k of RULES) $("r-" + k).addEventListener("input", later);
$("rules-on").addEventListener("change", suggest);
$("r-look").addEventListener("click", async () => {
  const b = $("r-look"), said = $("r-look-text"); b.disabled = true; said.textContent = "Bilder werden angesehen, das dauert einige Sekunden …";
  try {
    const r = await get("origin", source());
    for (const [id, x] of [["r-video_source", r.en], ["r-audio_source", r.de]]) if (x.source && [...$(id).options].some(o => o.value === x.source)) $(id).value = x.source;
    said.textContent = [["Bild", r.en], ["Ton", r.de]].map(([n, x]) => `${n}: ${x.source ? `vermutlich ${x.source}. ` : ""}${x.why}`).join(" "); later();
  } catch (e) { said.textContent = e.message; }
  b.disabled = false;
});
function setupRules() {
  const R = conf.release, fill = (id, list, first) => $(id).replaceChildren(h("option", { value: "" }, first), ...list.map(v => h("option", { value: v }, v)));
  fill("r-video_source", R.video, "Unbekannt");
  for (const n of ["", "2"]) { fill("r-audio_source" + n, R.audio, "Unbekannt"); fill("r-dub_type" + n, R.dub, "Unbekannt"); }
  $("rules-on").checked = R.on; $("r-group").value = R.saved.group || ""; $("r-template").value = R.saved.template || R.template;
  suggest();
}
// Jede Prüfung zeigt Fortschritt und Ergebnis in ihrer eigenen Zeile. Es läuft immer nur eine
const CHECKS = ["pair", "which-picture", "straighten", "times-load"];
const clearChecks = () => { for (const k of ["pair", "picpair", "tempo", "times"]) { $(k + "-text").textContent = ""; $(k + "-bar").hidden = true; } $("tempo-curve").replaceChildren(); $("picture-pair").hidden = true; };
async function check(k, work) {
  const bar = $(k + "-bar"), text = $(k + "-text"); for (const b of CHECKS) $(b).disabled = true; bar.hidden = false; text.textContent = ""; text.className = "";
  if (k === "pair") pairButton(true);
  try { await work(bar, text); } catch (e) { text.textContent = e.message; text.className = e.message === "Abgebrochen." ? "soft" : "error"; }
  if (k === "pair") pairButton(false);
  for (const b of CHECKS) $(b).disabled = false; bar.hidden = true;
}
// Solange der Schnelltest läuft, bricht derselbe Knopf ihn ab. Warten muss niemand: „Film erstellen“ geht jederzeit
let pairBusy = false;
function pairButton(on) { pairBusy = on; const b = $("pair"); b.disabled = false; b.textContent = on ? "Abbrechen" : "Prüfen"; }
$("pair").addEventListener("click", () => pairBusy ? ($("pair").disabled = true, $("pair").textContent = "Bricht ab …", post("side_stop").catch(() => {})) : check("pair", async (bar, text) => {
  const key = pairKey(); pairShow(key, await side("pair", source(), bar, text), text);
}));
function pairShow(key, r, text) {
  text.className = ""; pairSaid = { key, verdict: r.verdict }; drawStages();
  if (!r.notes) text.textContent = r.text + " ";
  else {            // erst das Urteil, dann die Zahlen, dann was zu beachten ist
    const f = r.forecast, fact = (k, v, small) => v ? h("div", {}, h("dt", {}, k), h("dd", {}, h("b", {}, v), small ? h("small", {}, small) : null)) : null;
    text.className = "said-pair " + r.verdict;
    text.replaceChildren(h("p", { className: "pair-head" }, h("strong", {}, r.head), r.advice ? h("span", {}, r.advice) : null),
      h("dl", {}, ...[r.verdict !== "different" && fact("Passung", `${r.fit.gesamt} %`, `Ton ${r.fit.ton} %, Länge ${r.length} %`),
        r.sure && fact("Bleibt im Original", clock(f.orig), f.share < .005 ? "Unter 1 % des Films" : `${Math.round(100 * f.share)} % des Films`),
        r.sure && fact("Andere Schnitte", String(f.cuts), f.extra >= 20 ? `${clock(f.extra)} nur in der Tonquelle` : ""),
        r.verdict === "same" && r.tempo !== 1 && fact("Tempo", "Verschieden", r.odd ? `${r.odd}, wird ausgeglichen` : "PAL, wird ausgeglichen"),
        fact("Stichproben", `${r.hit} von ${r.n}`, "Stellen passen zusammen")].filter(Boolean)),
      r.notes.length ? h("ul", { className: "notes" }, ...r.notes.map(t => h("li", {}, t))) : "");
  }
  if (r.track) text.append(h("button", { type: "button", onclick: e => { track.en = r.track.rel; if (r.track.lang) lang.en = r.track.lang; e.currentTarget.remove(); drawLanes(); summary(); text.textContent = `${r.track.name} ist jetzt gewählt.`; } }, `${r.track.name} nehmen`));
}
// Dasselbe Bild aus beiden Dateien nebeneinander. Wer das andere besser findet, tauscht mit einem Klick, samt den Sprachen
$("which-picture").addEventListener("click", () => check("picpair", async (bar, text) => {
    const box = $("picture-pair"), en = pick.en, de = pick.de; box.hidden = true;
    const r = await side("picture_pair", source(), bar, text); text.textContent = "";
    if (pick.en !== en || pick.de !== de) return;
    // Blättern mit Pfeilen, Pfeiltasten oder über die kleinen Bilder. Jedes Bild wird nur einmal geholt
    let at = 0; const got = new Map(), pic = (f, t) => { const k = f.path + "|" + t.toFixed(3); if (!got.has(k)) got.set(k, get("frame_at", { path: f.path, t: t.toFixed(3) }).then(y => URL.createObjectURL(y))); return got.get(k); };
    const sides = [[en, 0, "Jetzt gewählt"], [de, 1, "Andere Fassung"]].map(([f, k, who]) => ({ f, k, who, img: h("img", { alt: "" }) })), n = h("span", { className: "num", role: "status" });
    const shots = h("div", { className: "picpair-shots" }, ...sides.map(x => h("figure", {}, x.img, h("figcaption", {}, h("strong", {}, x.who), " ", h("span", { "data-own": "" }, x.f.name)))));
    const thumbs = r.pairs.map(([t], i) => h("button", { type: "button", title: clock(t), ariaLabel: `Bild ${i + 1}`, onclick: () => show(i) }, h("img", { alt: "" })));
    const show = i => { at = (i + r.pairs.length) % r.pairs.length; const mine = at; n.textContent = `Bild ${at + 1} von ${r.pairs.length}`; thumbs.forEach((b, j) => b.setAttribute("aria-current", String(j === at)));
      for (const x of sides) { const t = r.pairs[at][x.k]; x.img.alt = `${x.who}: ${x.f.name} bei ${clock(t)}`; pic(x.f, t).then(u => { if (at === mine) x.img.src = u; }, () => {}); } };
    const turn = (d, t, label) => h("button", { type: "button", className: "turn", ariaLabel: label, title: label, onclick: () => show(at + d) }, t);
    const strip = h("div", { className: "picpair-nav", role: "group", ariaLabel: "Bilder", onkeydown: e => { const d = { ArrowLeft: -1, ArrowRight: 1 }[e.key]; if (d) { e.preventDefault(); show(at + d); if (thumbs.includes(document.activeElement)) thumbs[at].focus(); } } },
      turn(-1, "‹", "Vorheriges Bild"), h("div", { className: "picpair-thumbs" }, ...thumbs), turn(1, "›", "Nächstes Bild"), n);
    box.replaceChildren(h("ul", { className: "notes" }, ...r.notes.map(t => h("li", {}, t))), ...(r.pairs.length ? [shots, r.pairs.length > 1 ? strip : ""] : []),
      h("div", { className: "row" }, h("button", { type: "button", className: "primary", onclick: attempt(async () => { const l = { ...lang }; box.hidden = true; await swap(); lang.en = l.de; lang.de = l.en; drawLanes(); later();
        for (const t of tracks) if (t.kind !== "sub") t.default = t.kind === "audio" && t.rel === track.en;          // gehört wird weiter die Sprache, um die es ging
        tracksTouched = true; drawTracks(); }) }, "Bild der anderen Fassung nehmen"), h("button", { type: "button", onclick: () => { box.hidden = true; } }, "So lassen")),
      h("p", { className: "soft" }, "Nimmst du das andere Bild, wird der Ton der jetzigen Datei darauf angepasst. Am Ende sind beide Sprachen drin."));
    if (r.pairs.length) show(0); box.hidden = false;
    for (const [i, [t]] of r.pairs.entries()) await pic(en, t).then(u => { thumbs[i].firstElementChild.src = u; }, () => {});         // nacheinander, damit das große Bild nicht warten muss
}));
$("out_name").addEventListener("input", e => { nameTouched = e.target.value !== ""; later(); });
$("out_dir").addEventListener("input", e => { dirTouched = e.target.value !== ""; });
$("pick-dir").addEventListener("click", () => browse("dir", "Zielordner wählen", $("out_dir").value || conf.last_dir,
  p => { $("out_dir").value = p; dirTouched = true; }));

// Gemessenes Tempo über die Zeit der Aufnahme, 100 % ist das Tempo der Referenz
function tempoCurve(r) {
  document.querySelector(".tempo")?.remove();
  const lo = Math.min(99, ...r.line) - .3, hi = Math.max(101, ...r.line) + .3, W = 1000, H = 120, y = v => H - (v - lo) / (hi - lo) * H, el = (n, a) => { const e = document.createElementNS(NS, n); for (const k in a) e.setAttribute(k, a[k]); return e; };
  const s = el("svg", { viewBox: `0 0 ${W} ${H}`, preserveAspectRatio: "none", role: "img", "aria-label": `Tempo zwischen ${Math.min(...r.line)} und ${Math.max(...r.line)} Prozent` });
  s.append(el("line", { x1: 0, x2: W, y1: y(100), y2: y(100), class: "even" }), el("polyline", { points: r.line.map((v, i) => `${i / (r.line.length - 1) * W},${y(v)}`).join(" ") }));
  const ticks = h("div", { className: "ticks", "aria-hidden": "true" });
  new ResizeObserver(() => scale(ticks, 0, r.dur)).observe(ticks);
  return h("figure", { className: "tempo" }, h("figcaption", {}, `Tempo der Aufnahme, ${Math.min(...r.line).toFixed(1).replace(".", ",")} bis ${Math.max(...r.line).toFixed(1).replace(".", ",")} % der Referenz. Die gerade Linie ist 100 %.`), s, ticks);
}
// Aufnahme, die mal zu schnell und mal zu langsam läuft: messen, begradigen, die neue Datei gleich nehmen
$("straighten").addEventListener("click", () => check("tempo", async (bar, text) => {
  const r = await side("straighten", source(), bar, text);
  if (r.path) await choose("de", r.path);
  $("tempo-curve").replaceChildren(...r.line?.length > 3 ? [tempoCurve(r)] : []);
  text.textContent = r.text + (r.path ? " Sie liegt neben dem Original und ist schon ausgewählt." : "");
}));
const SELECTS = ["fmt", "channels", "sensitivity", "subs_mode", "track_names", "boost", "restore", "dynamics", "container", "bitrate", "err_mode", "whisper_model", "whisper_device"];
const NUMS = ["sample_rate", "xfade_ms", "maxshift_min", "speech_ext_s", "extra_gain_db", "calm_inserts", "min_insert_s"];
// Gilt nur für den einen Film und wird nach dem Start geleert
const ONCE = ["aspect", "video_path", "mkv_title", "track_title", "subs_file", "subs_langs"];
const BOXES = ["review", "mux_mkv", "keep_orig", "no_default", "plain_subs", "loudness", "match_sound", "speech_cuts", "video_match", "dialog_check", "declip", "fix_hum", "fix_clicks", "fix_balance", "clearer", "air", "de2_better", "film_folder", "checksum", "manifest", "media_files", "trim", "gentle", "dub_subs", "subs_text", "azimuth",
  "tempo_auto", "keep_pitch", "allow_reorder", "detect_errors", "video_hw", "chapters", "previews", "debug", "grade", "keep_better"];
for (const [id, which] of [["hear-before", "vorher"], ["hear-after", "nachher"]]) $(id).addEventListener("click", async ev => {
  const b = ev.currentTarget;
  $("form-error").textContent = "";
  if (!pick.de) { $("form-error").textContent = "Wähle zuerst die Tonquelle."; return; }
  b.disabled = true;
  try { await play(await get("restore", { path: pick.de.path, track: track.de, level: $("restore").value || "light", which })); }
  catch (e) { $("form-error").textContent = e.message; }
  b.disabled = false;
});
$("new").addEventListener("submit", ev => { ev.preventDefault(); begin(null); });
$("clip").addEventListener("click", () => begin($("clip-at").value));
$("clip-three").addEventListener("click", () => { const n = Math.min(pick.en?.duration || 0, pick.de?.duration || 0); begin(n > 300 ? [.2, .5, .8].map(f => clock(n * f)) : ""); });
$("clip-at").addEventListener("keydown", e => { if (e.key === "Enter") { e.preventDefault(); begin(e.target.value); } });
// clip: null = ganzer Film, sonst die Stelle für den Testclip
// Übungsfilm: entsteht auf diesem Rechner, danach ist alles für den ersten Versuch eingestellt
const practice = attempt(async e => {
  const b = e.currentTarget, bar = h("progress", { max: 1 }), said = h("span", { className: "soft", role: "status" }); b.disabled = true; b.after(said);
  try { const r = await side("practice", {}, bar, said); await choose("en", r.en); await choose("de", r.de); $("review").checked = true; $("review").dispatchEvent(new Event("change", { bubbles: true })); banner("Drei Fehler stecken darin. In der Synchronfassung fehlt Szene 4, und in Szene 6 bleibt die Figur stumm: Beides findet DubSplice selbst. In Szene 8 kommt ihre Stimme zu spät, Musik und Geräusche stimmen aber. So etwas gilt als Absicht der Synchronisation und wird nicht gemeldet. Such die Stelle und verschieb sie im Editor. Drück zuerst unten auf „Film erstellen“.", true); }
  finally { b.disabled = false; said.remove(); }
});
$("practice").addEventListener("click", async e => { await practice(e); $("help").close(); openMode("adapt"); });
let then = [];
// Weitere Sprachen für denselben Film: je Datei ein Kasten wie bei den ersten beiden
const thenTrack = x => x.f.audio.find(a => a.lang === x.lang) || x.f.audio[0];
function drawThen() {
  const longest = Math.max(1, pick.en?.duration || 0, pick.de?.duration || 0, ...then.map(x => x.f.duration)), show = !!(pick.en && pick.de);
  $("then").replaceChildren(...(show ? then : []).map(x => {
    const now = thenTrack(x), strip = h("div", { className: "strip", title: x.path }, soundstrip(x.f, now.rel), h("span", { className: "end", "aria-hidden": "true" }, clock(x.f.duration)));
    strip.style.width = `${Math.max(5, x.f.duration / longest * 100)}%`;
    return h("div", { className: "lane" }, h("div", { className: "plate" }, h("h3", {}, "Weitere Sprache"), h("p", { className: "under" }, "Kommt danach in denselben Film")),
      h("div", { className: "lane-main" }, h("div", { className: "lane-track" }, strip), h("div", { className: "filebox" }, fileName(x.f), fileFacts(x.f), h("div", { className: "filerow" },
        h("div", { className: "tone" }, h("span", {}, "Verwenden als"), h("select", { "aria-label": `Sprache: ${x.f.name}`, onchange: e => { x.lang = e.target.value; drawThen(); } }, ...conf.langs.map(l => h("option", { value: l[0], selected: l[0] === x.lang }, l[1])))),
        x.f.audio.length > 1 ? h("div", { className: "tone" }, h("span", {}, "Tonspur"), h("p", { className: "only" }, `Spur ${now.rel + 1}: ${inFile(now)}`)) : soundFacts(now),
        h("button", { type: "button", className: "quiet", onclick: () => { then = then.filter(y => y !== x); drawThen(); } }, "Entfernen")))));
  }));
  drawStages(); summary();
}
$("then-add").addEventListener("click", () => browse("file", "Tonquelle für die nächste Sprache wählen", pick.de?.dir || conf.last_dir, async p => {
  const f = await get("inspect", { path: p }), used = [lang.en, lang.de, ...then.map(x => x.lang)];
  then.push({ path: f.path, f, lang: f.audio.map(a => a.lang).find(l => l && !used.includes(l)) || conf.langs.find(l => !used.includes(l[0]))[0] }); drawThen();
}));
$("restart").addEventListener("click", () => {
  if (pick.en && pick.de && !confirm("Die Auswahl leeren und von vorn beginnen? Deine Dateien und gemerkten Einstellungen bleiben.")) return;
  clearNew(); lang.en = conf.settings.ref_lang; lang.de = conf.settings.adj_lang; $("out_name").value = $("form-error").textContent = ""; if (!conf.home.there) $("out_dir").value = ""; drawLanes(); $("ask").scrollIntoView({ block: "start" });
});
$("gap-add").addEventListener("click", () => browse("file", "Zweite Fassung wählen", pick.de?.dir || conf.last_dir, chooseSecond));
function drawClipWith() {
  const names = Object.keys(conf.profiles || {});
  const was = $("clip-with").value; $("clip-other").hidden = !names.length;        // wird bei jeder Eingabe neu gezeichnet, die Wahl bleibt
  $("clip-with").replaceChildren(h("option", { value: "" }, "Nein"), ...names.map(n => h("option", { value: n, selected: n === was }, n.replace(/^Vorlage: /, ""))));
}
// Neuer Film: alles leeren, was nur für diesen einen Film galt. Gemerkte Einstellungen bleiben
function clearNew() {
  $("roles").hidden = true;
  pick.en = pick.de = pick.de2 = project = null;
  drawTech();
  resetTracks();
  $("shift_ms").value = 0; $("channel_map").value = "";
  for (const k of ONCE) $(k).value = "";
  then = []; drawThen();
  mkvIds = []; $("no_cuts").checked = $("follow_picture").checked = false; if (conf.cutters) setGoal(goalWas);
  if (["track", "file"].includes($("subs_mode").value)) $("subs_mode").value = "none";
  for (const k of RULES) if (!["group", "template"].includes(k)) $("r-" + k).value = "";
  nameTouched = dirTouched = false;
  more = []; langWas = null; extraDe.clear();
}
async function begin(clip) {
  $("form-error").textContent = "";
  if (!pick.en || !pick.de) {
    $("form-error").textContent = pick.en ? "Wähle noch die Tonquelle." : "Wähle zuerst den Film.";
    return;
  }
  const d = { en_path: pick.en.path, de_path: pick.de.path, en_track: track.en, de_track: track.de, ref_lang: lang.en, adj_lang: lang.de,
    out_name: $("out_name").value, out_dir: $("out_dir").value,
    tv_recording: fromTv };
  if (tracksTouched && tracks.length) d.tracks = trackData();
  if (pick.de2 && !cutter) { d.de2_path = pick.de2.path; d.de2_track = track.de2; d.de_more = more.map(m => ({ path: m.path, track: m.track })); }
  for (const k of SELECTS) d[k] = $(k).value;
  for (const k of BOXES) d[k] = $(k).checked;
  for (const k of NUMS) d[k] = +$(k).value;
  for (const k of ONCE) d[k] = $(k).value.trim();
  d.no_cuts = $("no_cuts").checked; d.follow_picture = $("follow_picture").checked; d.cutter = clip === null ? cutter : "";
  d.subs_track = $("subs_track").value; d.mkv_ids = mkvIds;
  if (project) d.project_file = project.path;
  d.adj_more = adjSubs.map(({ path, rel, lang, kind }) => ({ path, rel, lang, kind })); d.keep_langs = $("keep_langs").value;
  d.extra_tracks = [...extraDe]; d.shift_ms = $("shift_ms").value; d.channel_map = $("channel_map").value; d.release = release();
  const rows = Array.isArray(clip) ? clip : [clip];
  if (clip !== null) d.clip = rows[0];
  if (clip === null && then.length && !cutter) d.then = then.map(({ path, lang }) => ({ path, lang }));
  $("start").disabled = $("clip").disabled = $("clip-three").disabled = true;
  try {
    const notes = clip === null && !project ? (await post("odd", d)).notes : [];
    if (notes.length && !confirm(`Bevor es losgeht:\n\n${notes.map(t => "• " + t).join("\n")}\n\nTrotzdem starten?`)) return;
    if (clip === null && !project) goalWas = cutter;
    await post("add", d);
    for (const at of rows.slice(1)) await post("add", { ...d, clip: at });
    if (clip !== null && $("clip-with").value) {        // dieselbe Stelle noch einmal mit dem anderen Profil, danach stehen beide unter „Fertig“
      const name = $("clip-with").value, v = conf.profiles[name];
      await post("add", { ...d, ...Object.fromEntries(Object.entries(v).filter(([k]) => k in d && k !== "release")), once: true, out_name: `${d.out_name || "Probe"} (${name.replace(/^Vorlage: /, "")})` });
    }
    if (clip !== null) {                        // alles bleibt eingestellt: nach dem Hören geht es hier weiter
      await poll();
      openMode("jobs");
      return;
    }
    clearNew();
    $("out_name").value = $("out_dir").value = $("tv-hint").textContent = "";
    conf.last_dir = (await get("config")).last_dir;
    drawLanes();
    await poll();
    openMode("jobs");
  } catch (e) { $("form-error").textContent = e.message; }
  finally { $("start").disabled = $("clip").disabled = $("clip-three").disabled = false; }
}

// ---------------------------------------------------------------- Namenssuche
let mkvIds = [];
async function findName(q) {
  $("names-text").textContent = "Sucht …"; $("names-hits").replaceChildren(); $("names-pick").hidden = true;
  try {
    const r = await get("name_find", { en_path: pick.en.path, de_path: pick.de.path, ...q });
    $("names-q").value = r.q; $("names-year").value = r.year; $("names-kind").value = r.kind;
    $("names-text").textContent = [r.hits.length ? "" : "Nichts gefunden.", ...r.notes].filter(Boolean).join(" ");
    $("names-hits").replaceChildren(...r.hits.map((c, i) => row("", c.label, c.source, () => pickTitle(i, c))));
  } catch (e) { $("names-text").textContent = e.message; }
}
// Der Dateiname verrät nichts? Im Vorspann steht es
$("names-read").addEventListener("click", async () => {
  const b = $("names-read"); b.disabled = true; $("names-bar").hidden = false; $("names-hits").replaceChildren(); $("names-pick").hidden = true;
  try {
    const r = await side("name_read", { en_path: pick.en.path, de_path: pick.de?.path }, $("names-bar"), $("names-text")), names = r.people.slice(0, 5).join(", ");
    $("names-text").textContent = r.hits.length ? "Gefunden über die Namen im Film." : !names ? "Im Film war kein Name zu lesen." : r.key ? `Zu keinem Film passt genug davon. Gelesen: ${names}` : `Gelesen: ${names}. Mit einem TMDB-Schlüssel (Einstellungen, Filmdaten) sucht DubSplice den Film dazu.`;
    $("names-hits").replaceChildren(...r.hits.map((c, i) => row("", c.label, c.why, () => pickTitle(i, c))));
  } catch (e) { $("names-text").textContent = e.message; }
  b.disabled = false; $("names-bar").hidden = true;
});
async function pickTitle(i, c) {
  const box = $("names-pick"), out = h("div", {}), ask = { i, en_path: pick.en.path, de_path: pick.de.path, de_track: track.de, fmt: $("fmt").value, channels: $("channels").value, adj_lang: lang.de, keep_orig: $("keep_orig").checked };
  const show = async ep => {
    try {
      const r = await get("name_pick", { ...ask, ep });
      out.replaceChildren(h("ul", {}, ...[...new Set(dots ? [...r.names].reverse() : r.names)].map(n => row("dir", n, "Übernehmen", async () => {
        try { await post("name_keep", { i, en_path: ask.en_path, de_path: ask.de_path }); } catch (e) { $("names-text").textContent = e.message; return; }
        $("out_name").value = n; nameTouched = true; $("mkv_title").value = r.title; mkvIds = r.ids; $("names").close(); summary(); drawFacts();
      }))), ...await renameRows(i, out));
    } catch (e) { $("names-text").textContent = e.message; }
  };
  $("names-text").textContent = c.kind === "tv" ? "Folgen werden geladen …" : ""; box.hidden = false;
  $("names-hits").replaceChildren(row("dir", c.label, c.source, () => findName({ q: $("names-q").value, year: $("names-year").value, kind: $("names-kind").value })));
  if (c.kind !== "tv") { box.replaceChildren(h("p", {}, "So könnte die Datei heißen:"), out); return show(""); }
  try {
    const r = await get("name_episodes", { i });
    $("names-text").textContent = r.episodes.length ? "" : "Zu dieser Serie gibt es dort keine Folgenliste.";
    const s = h("select", { "aria-label": "Folge", onchange: e => show(e.target.value) }, h("option", { value: "" }, "Folge wählen"), ...r.episodes.map((t, k) => h("option", { value: k, selected: k === r.best }, t)));
    box.replaceChildren(s, out);
    if (r.best !== null) show(r.best);
  } catch (e) { $("names-text").textContent = e.message; }
}
// Auf Wunsch auch die Originaldatei umbenennen: alter und neuer Name sichtbar, der neue lässt sich ändern, ein Knopf macht es rückgängig
let withTech = true, dots = localStorage.getItem("dots") !== "0";
async function renameRows(i) {
  const swap = (key, f) => { pick[key] = f; $("sum-file").textContent = $("out_name").value; later(); };
  const files = c => (c === null ? [] : c.files);
  const names = async () => files(await get("rename_plan", { i, tech: withTech, dots, en_path: pick.en.path, de_path: pick.de.path, en_lang: lang.en, de_lang: lang.de, en_track: track.en, de_track: track.de }).catch(() => null));
  const plan = await names(), fields = {};
  if (!plan.length) return [];
  return [h("details", {}, h("summary", {}, "Auch die Originaldatei umbenennen"), h("p", { className: "soft" }, "Der Film selbst bleibt unverändert. Untertitel mit demselben Namen kommen mit."),
    h("div", { className: "row" }, ...[["Auflösung, Ton und Codec anhängen", withTech, v => { withTech = v; }], ["Punkte statt Leerzeichen", dots, v => { dots = v; localStorage.setItem("dots", v ? "1" : "0"); }]].map(([t, on, set]) =>
      h("label", { className: "row" }, h("input", { type: "checkbox", checked: on, onchange: async e => {
        set(e.target.checked);
        for (const x of await names()) if (fields[x.key] && !fields[x.key].disabled) fields[x.key].value = x.new;
      } }), t))),
    ...plan.map(x => {
      const field = h("input", { type: "text", value: x.new, spellcheck: false, "aria-label": `Neuer Name für ${x.old}` }), said = h("p", { className: "soft", role: "status" });
      fields[x.key] = field;
      const go = h("button", { type: "button", onclick: async () => {
        go.disabled = true; said.textContent = "";
        try {
          if (x.done) { swap(x.key, await post("rename", { path: x.done, undo: true })); x.done = null; go.textContent = "Umbenennen"; field.disabled = false; said.textContent = "Rückgängig gemacht."; }
          else { const f = await post("rename", { i, path: x.path, new: field.value }); x.done = f.path; swap(x.key, f); go.textContent = "Rückgängig"; field.disabled = true; said.textContent = "Umbenannt."; }
        } catch (e) { said.textContent = e.message; }
        go.disabled = false;
      } }, "Umbenennen");
      return h("div", { className: "field" }, h("p", { "data-own": "" }, x.old), h("span", { className: "with-button" }, field, go), said);
    }))];
}
// Kürzel im Dateinamen: Titel vorschlagen, wenn eingeschaltet, sonst nur auf die Suche hinweisen
let autoNo = 0;
async function autoName() {
  const my = ++autoNo, box = $("name-hint"), key = pick.en.path + pick.de.path;
  if (autoName.key === key) return;
  autoName.key = key; box.replaceChildren();
  const r = await get("name_auto", { en_path: pick.en.path, de_path: pick.de.path, de_track: track.de, fmt: $("fmt").value, channels: $("channels").value, adj_lang: lang.de, keep_orig: $("keep_orig").checked }).catch(() => null);
  if (my !== autoNo || !r?.code) return;
  const ask = h("button", { type: "button", className: "quiet", onclick: () => $("name-open").click() }, r.label ? "Anderen Titel suchen oder Originaldatei umbenennen" : "Filmtitel suchen");
  if (r.label && !nameTouched) { $("out_name").value = r.names[dots ? 1 : 0]; nameTouched = true; $("mkv_title").value = r.title; mkvIds = r.ids; summary(); }
  box.replaceChildren(r.label ? `Titel gefunden: ${r.label} (${r.source}). ` : r.tried ? `Zu „${r.code}“ fand sich kein eindeutiger Film. ` : `„${r.code}“ ist ein Kürzel. `, ask);
}
$("name-open").addEventListener("click", () => { $("names").showModal(); findName({}); });
$("names-close").addEventListener("click", () => $("names").close());
$("names-form").addEventListener("submit", e => { e.preventDefault(); findName({ q: $("names-q").value, year: $("names-year").value, kind: $("names-kind").value }); });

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
  let r, late = false; const slow = setTimeout(() => { late = true; $("entries").replaceChildren(note("Ordner wird gelesen …")); }, 400);          // schlafende Platten brauchen ein paar Sekunden
  try { r = await get("browse", { path: path || "" }); }
  catch (e) { if (late) $("entries").replaceChildren(); $("files-error").textContent = e.message; return false; }
  finally { clearTimeout(slow); }
  $("files-error").textContent = "";
  here = r.path; $("path").value = r.path; $("find").value = "";
  $("places").replaceChildren(...r.places.map(p => h("button", { type: "button", onclick: () => list(p.path) }, p.label)));
  const files = browseKind === "file" ? r.files : browseKind === "project" ? r.projects : browseKind === "text" ? r.texts : browseKind === "subs" ? r.subs : browseKind === "any" ? [...r.files, ...r.subs] : browseKind === "image" ? r.images : [];
  $("entries").replaceChildren(
    ...(r.dvd && browseKind === "file" && r.dvd.some(t => t.long) ? [note(`Auf dieser DVD liegen ${r.dvd.filter(t => t.long).length} lange Filme. Welcher ist es?`)] : []),
    ...(r.dvd && browseKind === "file" ? [...r.dvd].sort((a, b) => (b.long || false) - (a.long || false) || (a.long ? a.no - b.no : b.main - a.main)).map(t =>
      row("dvd" + (t.long ? " film" : ""), t.long ? `DVD: Titel ${t.no}, langer Film` : t.main ? "DVD: Hauptfilm nehmen" : `DVD: Titel ${t.no} nehmen`, clock(t.duration), () => takeDvd(r.path, t.no),
        [`${t.chapters} Kapitel`, "Ton: " + (t.audio.join(", ") || "keiner"), t.subs.length ? "Untertitel: " + t.subs.join(", ") : ""].filter(Boolean).join(". "))) : []),
    ...(r.up ? [row("dir", "Übergeordneter Ordner", "", () => list(r.up))] : []),
    ...r.dirs.map(d => row("dir", d.name, "Ordner", () => list(d.path))),
    ...files.map(f => row("", f.name, size(f.size), () => take(f.path))),
    ...(browseKind === "file" && !files.length && !r.dvd ? [note("In diesem Ordner liegen keine Filme oder Tonspuren.")] : ["text", "subs"].includes(browseKind) && !files.length ? [note("In diesem Ordner liegen keine SRT-Dateien.")] : browseKind === "project" && !files.length ? [note("In diesem Ordner liegen keine Projekte. Sie enden auf .dubsplice.json und liegen neben dem fertigen Film.")] : []));
  // Bei mehreren Filmen auf einer DVD sagt ein Bild mehr als die Länge
  if (r.dvd && browseKind === "file") r.dvd.filter(t => t.long).sort((a, b) => a.no - b.no).forEach((t, i) => { const b = $("entries").querySelectorAll("button.film")[i]; get("dvd_still", { path: r.path, title: t.no }).then(x => { if (b?.isConnected) b.prepend(h("img", { alt: "", src: URL.createObjectURL(x) })); }, () => {}); });
  $("entries").scrollTop = 0;
  return true;
}
async function take(path) {
  if (browseKind === "file" && /\.(iso|img)"?$/i.test(path)) return list(path.replaceAll('"', ""));      // Abbild: erst den Titel wählen
  // Was gleich scheitert, steht im Fenster. Rechnet die Aufgabe länger, geht es zu: Sie läuft weiter, und ihr Fortschritt steht dahinter
  let shut = false; const close = () => { if (!shut) { shut = true; $("files").close(); } }, slow = setTimeout(close, 700);
  try { await browseDone(path); close(); }
  catch (e) { if (shut) banner(e.message); else $("files-error").textContent = e.message; }
  finally { clearTimeout(slow); }
}
let dvdBusy = false;
// Nebenaufgabe starten und bis zum Ende verfolgen
async function side(path, data, bar, text) {
  await post(path, data);
  return follow(bar, text);
}
// Fortschritt einer laufenden Arbeit zeigen, auch nach dem Neuladen der Seite
async function follow(bar, text) {
  bar.value = 0;
  let s;
  while ((s = await get("side")).running) {
    bar.value = s.progress;
    if (s.text) text.textContent = s.text + " …";
    await new Promise(r => setTimeout(r, 400));
  }
  if (s.error) { if (/^ffmpeg fehlt noch|: ffmpeg fehlt noch/.test(s.error)) await showFfmpeg(); throw new Error(s.error); }
  return s.result;
}
async function takeDvd(path, title) {
  const done = browseDone;
  $("files-error").textContent = "";
  try {
    dvdBusy = true;
    $("dvd-text").textContent = "Der Film wird ohne Qualitätsverlust in eine MKV-Datei ausgelesen …";
    $("dvd-busy").hidden = false; $("entries").hidden = $("places").hidden = $("goto").hidden = $("find").hidden = true;
    await done(await side("dvd", { path, title }, $("dvd-bar"), $("dvd-text")));
    $("files").close();
  } catch (e) { $("files-error").textContent = e.message; }
  finally {
    dvdBusy = false;
    $("dvd-busy").hidden = true; $("entries").hidden = $("places").hidden = $("goto").hidden = $("find").hidden = false;
  }
}
const stopDvd = attempt(() => post("side_stop"));
$("files").addEventListener("cancel", ev => { if (dvdBusy) { ev.preventDefault(); stopDvd(); } });
$("goto").addEventListener("submit", async ev => {
  ev.preventDefault();
  const p = $("path").value.trim();
  if (browseKind !== "dir" && /\.[a-z0-9]{2,6}"?$/i.test(p)) return take(p);
  list(p);
});
$("use-dir").addEventListener("click", () => take(here));
$("files-close").addEventListener("click", () => dvdBusy ? stopDvd() : $("files").close());

// ---------------------------------------------------------------- Ergebnis-Spur
const NS = "http://www.w3.org/2000/svg";
function cutLane(segs, dur, refName, adjName, marks = [], wave = null, peek = false) {
  const sum = s => segs.filter(x => x.src === s).reduce((n, x) => n + x.b - x.a, 0);
  const parts = [["de", adjName], ["alt", `${adjName} aus der zweiten Fassung`], ["en", refName], ["sil", "Stille"], ["gone", "herausgeschnitten"]].filter(([s]) => sum(s) > 0);
  const c = h("canvas", { role: "img", "aria-label": "Zusammensetzung: " + parts.map(([s, n]) => `${n} ${clock(sum(s))}`).join(", ") });
  let levels = [];
  const paint = () => {
    const D = devicePixelRatio, w = c.width = Math.round(c.clientWidth * D), y = c.height = Math.round(c.clientHeight * D), g = c.getContext("2d"), css = getComputedStyle(document.documentElement);
    if (!w) return;
    const col = k => css.getPropertyValue(k).trim(), X = t => t / dur * w;
    const hatch = document.createElement("canvas"); hatch.width = hatch.height = 7 * D;
    const q = hatch.getContext("2d"); q.fillStyle = col("--pick"); q.fillRect(0, 0, 7 * D, 7 * D); q.strokeStyle = col("--soft"); q.lineWidth = 1.6 * D;
    for (const o of [-7, 0, 7]) { q.beginPath(); q.moveTo((o - 1) * D, 8 * D); q.lineTo((o + 8) * D, -1 * D); q.stroke(); }
    const fill = { de: col("--track"), alt: col("--mid-track"), en: g.createPattern(hatch, "repeat"), sil: col("--line"), gone: col("--soft") };
    // Schräge an jeder Grenze, höchstens so breit, wie die Stücke daneben erlauben
    const lean = segs.map((s, i) => i ? Math.min(y * .22, (X(s.b) - X(s.a)) * .45, (X(segs[i - 1].b) - X(segs[i - 1].a)) * .45) : 0); lean.push(0);
    segs.forEach((s, i) => { if (X(s.b) - X(s.a) < 2 * D) return; g.fillStyle = fill[s.src]; g.beginPath(); g.moveTo(X(s.a) + lean[i], 0); g.lineTo(X(s.b) + lean[i + 1], 0); g.lineTo(X(s.b) - lean[i + 1], y); g.lineTo(X(s.a) - lean[i], y); g.fill(); });
    if (levels.length) { g.fillStyle = col("--wave"); g.globalCompositeOperation = "source-atop";
      const n = Math.min(levels.length * 2, Math.floor(w / (4 * D)));
      for (let k = 0; k < n; k++) { const t = (k + .5) / n * dur, s = segs.find(x => t < x.b); if (!s || s.src === "en" || s.src === "sil" || s.src === "gone") continue;
        const p = (k + .5) / n * levels.length - .5, a = levels[Math.max(0, Math.floor(p))], b = levels[Math.min(levels.length - 1, Math.floor(p) + 1)], v = (a + (b - a) * (p - Math.floor(p))) * (k % 2 ? .82 : 1), bh = y * .84 * v;
        g.fillRect(k / n * w, (y - bh) / 2, w / n * .58, bh); }
      g.globalCompositeOperation = "source-over"; }
    g.strokeStyle = col("--sheet"); g.lineWidth = 3 * D;
    segs.forEach((s, i) => { if (lean[i] > 2 * D) { g.beginPath(); g.moveTo(X(s.a) + lean[i] * 1.1, -y * .05); g.lineTo(X(s.a) - lean[i] * 1.1, y * 1.05); g.stroke(); } });
    segs.forEach(s => { if (X(s.b) - X(s.a) < 2 * D && s.src !== "de") { g.fillStyle = col("--soft"); g.fillRect(X(s.a), 0, Math.max(D, X(s.b) - X(s.a)), y); } });      // zu schmal zum Schrägstellen
  };
  new ResizeObserver(paint).observe(c);
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", paint); addEventListener("theme", paint);
  if (wave) new IntersectionObserver((es, o) => { if (es.some(e => e.isIntersecting)) { o.disconnect(); wave().then(v => { levels = v; paint(); }); } }).observe(c);
  const box = h("div", { className: "cut" }, c);
  if (peek) {
    const see = h("div", { className: "peek", hidden: true });
    let wait = 0, now = null;
    box.addEventListener("pointermove", e => {
      if (e.pointerType === "touch") return;
      const r = box.getBoundingClientRect(), k = Math.max(0, Math.min(1, (e.clientX - r.left) / r.width)), t = Math.round(k * dur / 5) * 5;
      see.style.left = `${Math.max(8, Math.min(92, k * 100))}%`;
      if (t === now) return;
      now = t; clearTimeout(wait); wait = setTimeout(() => { if (now === t) { see.replaceChildren(shot("ref", Math.min(t, dur - 1), clock(t))); see.hidden = false; } }, 150);
    });
    box.addEventListener("pointerleave", () => { clearTimeout(wait); now = null; see.hidden = true; });
    box.append(see);
  }
  for (const m of marks) {
    const b = h("button", { type: "button", className: "mark", title: `${clock(m.a)}: ${m.title || ""}${m.said ? `\nDeine Antwort: ${m.said}` : ""}`, "aria-label": `${clock(m.a)}: ${m.title || "Stelle"}`, tabIndex: -1 });
    if (m.on) b.addEventListener("click", m.on);
    if (m.now) b.classList.add("now"); if (m.done) b.classList.add("done");
    b.style.left = `${m.a / dur * 100}%`; b.style.width = `${(m.b - m.a) / dur * 100}%`;
    box.append(b);
  }
  const ticks = h("div", { className: "ticks", "aria-hidden": "true" });
  new ResizeObserver(() => scale(ticks, 0, dur)).observe(ticks);
  // Nummern über der Leiste. Liegen Stellen dicht beieinander, rücken die Nummern auseinander, ein Strich zeigt auf die Stelle
  const pins = marks.some(m => m.on) ? h("div", { className: "pins" }, ...marks.map((m, i) => h("button", { type: "button", className: "pin" + (m.now ? " now" : "") + (m.done ? " done" : ""), "aria-current": m.now ? "step" : null,
    "aria-label": `Stelle ${i + 1} bei ${clock(m.a)}${m.said ? `, deine Antwort: ${m.said}` : ""}`, title: `${clock(m.a)}: ${m.title}${m.said ? `\nDeine Antwort: ${m.said}` : ""}`, onclick: m.on }, String(i + 1)))) : null;
  if (pins) new ResizeObserver(() => {
    const W = pins.clientWidth, w = marks.length > 9 ? 30 : 26, x = marks.map(m => m.a / dur * W);
    for (let i = 1; i < x.length; i++) x[i] = Math.max(x[i], x[i - 1] + w);
    for (let i = x.length - 1; i >= 0; i--) x[i] = Math.min(x[i], (i === x.length - 1 ? W - w / 2 : x[i + 1] - w));
    [...pins.children].forEach((e, i) => { e.style.left = `${Math.max(w / 2, x[i])}px`; });
  }).observe(pins);
  return [...(pins ? [pins] : []), box, ticks, h("div", { className: "key" }, ...parts.map(([s, n]) => h("span", { className: s }, `${n} ${clock(sum(s), sum(s) < 60)}`)), marks.length ? h("span", { className: "you" }, "Zum Anhören") : null)];
}
const coarse = ([n, all]) => n ? h("p", { className: "light gelb" }, (n === all ? "Der Feinabgleich hat bei keinem Stück gegriffen." :
  `Der Feinabgleich hat bei ${n} von ${all} Stücken nicht gegriffen.`) + " Der Ton kann dort hörbar neben dem Bild liegen, bitte Dialoge prüfen.") : null;

// ---------------------------------------------------------------- Aufträge
// Was ist gemacht, was läuft, was kommt noch?
const lasted = s => s < 1 ? "" : s < 60 ? `${s} s` : `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")} min`;
const stepList = p => h("ol", { className: "steps" }, ...(p?.steps || []).map(([name, state, secs]) => h("li", { className: { fertig: "done", "läuft": "now", offen: "open", "entfällt": "skip" }[state] },
  h("span", {}, name, h("span", { className: "hush" }, `, ${state}`)), h("small", {}, state === "fertig" ? lasted(secs) : state === "läuft" ? `${Math.round((p.step_frac || 0) * 100)} %` : state === "entfällt" ? "entfällt" : ""))));
const at = t => new Date(t * 1000).toLocaleTimeString(ENGLISH ? "en-GB" : "de-DE", { hour: "2-digit", minute: "2-digit" });
$("use-profile").addEventListener("change", attempt(async e => {
  const name = e.target.value; e.target.value = "";
  if (!name || !confirm(`Das Profil „${name}“ auf alle wartenden Aufträge anwenden? Dateien, Namen und Zielordner bleiben.`)) return;
  const { n } = await post("use_profile", { name }); banner(`Das Profil „${name}“ gilt jetzt für ${n} Aufträge.`); await poll();
}));
// Wartende Aufträge lassen sich an eine andere Stelle ziehen
let dragging = null;
function movable(li, j) {
  li.draggable = true; li.classList.add("movable");
  li.addEventListener("dragstart", e => { dragging = j.id; e.dataTransfer.effectAllowed = "move"; e.dataTransfer.setData("text/plain", j.name); });
  li.addEventListener("dragend", () => { dragging = null; document.querySelectorAll(".drop-here").forEach(x => x.classList.remove("drop-here")); });
  li.addEventListener("dragover", e => { if (dragging === null || dragging === j.id) return; e.preventDefault(); li.classList.add("drop-here"); });
  li.addEventListener("dragleave", () => li.classList.remove("drop-here"));
  li.addEventListener("drop", attempt(async e => { if (dragging === null) return; e.preventDefault(); e.stopPropagation(); const id = dragging; dragging = null; if (id !== j.id) { await post("shift", { job: id, before: j.id }); await poll(); } }));
}
const act = (label, path, data, cls = "") => h("button", { type: "button", className: cls, onclick: attempt(async () => { banner(""); await post(path, data); await poll(); }) }, label);
function drawJob(j) {
  const li = h("li", {}, h("h3", { "data-own": "" }, j.name), h("p", { className: "soft" }, `Ton aus ${j.adj}, passend zu ${j.ref}`));
  const row = h("div", { className: "row" });
  if (j.status === "läuft") {
    const p = j.progress;
    li.append(h("progress", { max: 1, value: p ? p.overall : 0, "aria-label": "Fortschritt" }),
      h("p", {}, p ? `${Math.round(p.overall * 100)} %: ${p.step}` : "Startet …", " ", h("span", { className: "soft" }, p ? [p.detail, left(p.eta_total), j.ends ? `fertig gegen ${at(j.ends)} Uhr` : ""].filter(Boolean).join(", ") : "")), stepList(p));
    row.append(h("button", { type: "button", onclick: attempt(async () => { if (confirm("Diesen Auftrag abbrechen?")) await post("cancel", { job: j.id }); }) }, "Auftrag abbrechen"));
  } else {
    if (j.status === "Fehler" && j.why) li.append(h("p", { className: "error" }, `Fehlgeschlagen: ${j.why.title}.`), h("p", {}, `${j.why.cause} ${j.why.advice}`),
      h("details", {}, h("summary", {}, "Genaue Meldung"), h("p", { className: "raw" }, j.error)));
    else if (j.status === "Fehler") li.append(h("p", { className: "error" }, "Fehlgeschlagen: " + j.error));
    else li.append(h("p", {}, { wartet: "Wartet, bis die Aufträge davor fertig sind." + (j.ends ? ` Fertig gegen ${at(j.ends)} Uhr.` : ""), gemerkt: j.aside ? "Geschlossen, alles ist gespeichert." : "Vom letzten Mal übrig." }[j.status] || (j.late ? "Angehalten, weil er länger rechnete als eingestellt." : "Abgebrochen.")));
    if (["wartet", "gemerkt"].includes(j.status)) movable(li, j);
    if (j.status === "gemerkt") row.append(j.aside ? act("Weiter bearbeiten", "resume", { job: j.id }, "primary") : act("Fortsetzen", "resume", { job: j.id }));
    else if (j.status !== "wartet") row.append(act("Noch einmal versuchen", "retry", { job: j.id }));
    if (j.status === "wartet" || j.status === "gemerkt") row.append(act("Früher", "shift", { job: j.id, by: -1 }), act("Später", "shift", { job: j.id, by: 1 }));
    if (j.status === "Fehler") row.append(h("button", { type: "button", title: "Ohne deinen Namen, ohne Ordner und ohne Filmnamen", onclick: attempt(async () => {
      await saveReport(j.id); banner("Fehlerbericht gespeichert, in der Regel im Ordner Downloads. Er enthält weder deinen Namen noch Ordner oder Filmnamen. Melden kannst du den Fehler auf der Projektseite unter „Issues“.", true);
    }) }, "Fehlerbericht speichern"));
    row.append(act("Aus der Liste entfernen", "remove", { job: j.id }, "quiet"));
  }
  li.append(row);
  return li;
}

// ---------------------------------------------------------------- Fragen und Kontrolle
let player = null, playUrl = null;
async function play(blob) {
  if (player) { player.pause(); URL.revokeObjectURL(playUrl); }
  for (const m of document.querySelectorAll("#attention video")) m.pause();
  player = new Audio(playUrl = URL.createObjectURL(blob));
  await player.play();
}
// Bild in ein eigenes Fenster legen, etwa auf den zweiten Bildschirm. Bedient wird weiter hier, das Fenster zeigt nur, was gerade läuft
// Solange es offen ist, macht das Bild im Editor Platz. Steht der Film, zeigt das Fenster das Standbild der Abspielstelle
let screenWin = null, screenVid = null, screenPic = null, screenText = null, screenWait = 0;
const screenOn = () => !!screenWin && !screenWin.closed;
function screenSeat() { const on = screenOn(); document.body.classList.toggle("popped", on); if (!on) { clearInterval(screenWait); screenWait = 0; } for (const x of document.querySelectorAll(".poproom")) x.hidden = !on; dispatchEvent(new Event("resize")); }
function screenStill(img) { if (!screenOn() || !screenPic || !img) return; const put = () => { if (img.src && screenOn()) { screenPic.src = img.src; screenPic.hidden = false; } }; if (img.src) put(); else img.addEventListener("load", put, { once: true }); }
const screenSay = text => { if (screenOn() && screenText) { screenText.textContent = text; screenText.hidden = !text; } };
function screenShow(v) {
  screenOf = v;
  if (!screenOn() || !screenVid || v.twin) return;                 // der Strom aus dem Editor bringt sein Bild selbst mit, siehe streamer
  const s = v.streamed && (v.captureStream?.() || v.mozCaptureStream?.());
  if (s) { if (screenVid.srcObject !== s) screenVid.srcObject = s; } else if (screenVid.src !== v.currentSrc) { screenVid.srcObject = null; screenVid.src = v.currentSrc; }
  const go = () => { if (screenPic && !v.paused) screenPic.hidden = true; if (!s && Math.abs(screenVid.currentTime - v.currentTime) > 0.12) screenVid.currentTime = v.currentTime; if (v.paused) screenVid.pause(); else screenVid.play().catch(() => {}); };
  go(); for (const e of ["play", "pause", "seeked", "timeupdate"]) v[`on${e}`] ||= go;
}
// Bedienleiste im eigenen Fenster und im Vollbild. Sie kommt mit der Maus und geht nach drei Sekunden wieder. Alle Tasten des Editors gelten auch dort
let screenOf = null;
const SCREENCSS = `[hidden]{display:none!important} html,body{overflow:hidden} body.idle{cursor:none} .bar{position:absolute;left:0;right:0;bottom:0;padding:2.6rem 1.2rem .9rem;display:grid;gap:.6rem;color:#fff;background:linear-gradient(transparent,rgb(0 0 0/.82));font:500 .95rem/1.2 "Avenir Next","Segoe UI",sans-serif;transition:opacity .18s} .idle .bar,.idle .names{opacity:0;pointer-events:none}
  body:not(.idle) .cap{bottom:7.2rem!important} .row{display:flex;align-items:center;gap:.5rem;white-space:nowrap} .row .gap{flex:1} button{font:inherit;color:inherit;background:rgb(255 255 255/.12);border:0;border-radius:5px;min-height:2.3rem;min-width:2.3rem;padding:0 .7rem;cursor:pointer;display:inline-flex;align-items:center;justify-content:center} button:hover{background:rgb(255 255 255/.26)} button[aria-pressed=true]{background:#fff;color:#111}
  button:focus-visible,input:focus-visible{outline:2px solid #fff;outline-offset:2px} svg{width:1.25rem;height:1.25rem;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round} .play{min-width:3.2rem} .play svg{fill:currentColor} .seg{display:flex;gap:2px} .time{font-variant-numeric:tabular-nums;margin:0 .5rem} input{width:100%;margin:0;accent-color:#fff;cursor:pointer}
  .names{position:absolute;inset:0 0 auto;display:grid;grid-template-columns:1fr 1fr;pointer-events:none;color:#fff;font:600 1rem/1.2 "Avenir Next","Segoe UI",sans-serif;transition:opacity .18s} @media(max-width:58rem){.bar{font-size:.85rem;padding-inline:.8rem} .row{gap:.3rem} button{padding:0 .45rem} .time{margin:0 .2rem}} .names span{justify-self:start;margin:.8rem;padding:.25rem .7rem;border-radius:5px;background:rgb(0 0 0/.6)}`;
// Was die Leiste steuert: den Editor, sonst das Video, das zuletzt lief
const screenCtl = () => {
  const v = screenOf, room = studioKeys?.room; if (room?.isConnected && room.remote && (!v?.isConnected || room.contains(v) && !v.matches(".spotvid"))) return room.remote;
  return v?.isConnected ? { playing: () => !v.paused, play: () => v.paused ? v.play().catch(() => {}) : v.pause(), now: () => v.currentTime, dur: () => v.duration || 0, goTo: t => { v.currentTime = Math.max(0, Math.min(v.duration || 0, t)); } } : null;
};
function screenBar(win) {
  const d = win.document, SIGNS = { go: "M7 4.500v15l12-7.500z", stop: "M7 5h3.500v14H7zM13.500 5H17v14h-3.500z", both: ICONS.split, full: "M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5" };
  const sign = k => { const s = d.createElementNS("http://www.w3.org/2000/svg", "svg"), p = d.createElementNS("http://www.w3.org/2000/svg", "path"); s.setAttribute("viewBox", "0 0 24 24"); s.setAttribute("aria-hidden", "true"); p.setAttribute("d", SIGNS[k]); s.append(p); return s; };
  const make = (tag, cls, ...kids) => { const e = d.createElement(tag); if (cls) e.className = cls; e.append(...kids); return e; };
  // Nach einem Mausklick gehört die Tastatur wieder dem Film
  const knob = (what, title, fn, cls) => { const b = make("button", cls, what); b.type = "button"; b.title = tr(title); b.setAttribute("aria-label", tr(title)); b.onclick = e => { const c = screenCtl(); if (e.detail) b.blur(); if (c) fn(c); paint(); }; return b; };
  const play = knob(sign("go"), "Abspielen und anhalten", c => c.play(), "play"), hop = (text, title, by) => knob(text, title, c => c.goTo((c.now() ?? 0) + by));
  const line = make("input"), time = make("span", "time"), ears = make("div", "seg"), split = knob(sign("both"), "Splitscreen: beide Fassungen nebeneinander", c => c.split?.click()), names = make("div", "names", make("span"), make("span"));
  const wide = knob(sign("full"), "Vollbild ein oder aus", () => {}), full = () => d.fullscreenElement ? d.exitFullscreen() : d.documentElement.requestFullscreen?.().catch(() => {}); wide.addEventListener("click", full);
  Object.assign(line, { type: "range", min: 0, step: .1 }); line.setAttribute("aria-label", tr("Abspielstelle"));
  let drag = false, soon = 0, seen = 0;
  // Steht der Film, läuft das Standbild beim Ziehen mit. Läuft er, springt er beim Loslassen
  line.oninput = () => { drag = true; const c = screenCtl(); if (c && !c.playing() && performance.now() - soon > 150) { soon = performance.now(); c.goTo(+line.value); } paint(); };
  line.onchange = () => { drag = false; screenCtl()?.goTo(+line.value); line.blur(); paint(); };
  const step = c => c.frame ? [knob("‹", "Ein Bild zurück", c => c.frame(-1)), knob("›", "Ein Bild vor", c => c.frame(1))] : [];
  const frames = make("div", "seg");
  let had;
  const paint = () => { const c = screenCtl(); bar.hidden = !c; if (!c) { names.hidden = true; return; }
    if (had !== c) { had = c; frames.replaceChildren(...step(c)); ears.replaceChildren(...(c.ears || []).map(b => { const x = knob(tr(b.textContent), b.title || b.textContent, () => b.click()); x.of = b; return x; })); }
    const on = c.playing(), k = on ? "stop" : "go"; if (play.dataset.k !== k) { play.dataset.k = k; play.replaceChildren(sign(k)); }
    line.max = c.dur(); if (!drag) line.value = c.now() ?? 0; time.textContent = `${clock(+line.value)} / ${clock(c.dur())}`; line.setAttribute("aria-valuetext", clock(+line.value));
    for (const x of ears.children) x.setAttribute("aria-pressed", x.of.getAttribute("aria-pressed")); split.hidden = !c.split; const two = !!c.split && c.split.getAttribute("aria-pressed") === "true"; split.setAttribute("aria-pressed", String(two)); names.hidden = !two; if (two) c.names.forEach((n, i) => { names.children[i].textContent = tr(n); });
    d.body.classList.toggle("idle", !drag && performance.now() - seen > 3000 && !bar.querySelector(":focus-visible")); };
  const wake = () => { seen = performance.now(); d.body.classList.remove("idle"); };
  const bar = make("div", "bar", line, make("div", "row", play, hop("−5 s", "5 Sekunden zurück", -5), hop("+5 s", "5 Sekunden vor", 5), frames, time, make("span", "gap"), ears, split, wide));
  for (const e of ["pointermove", "pointerdown", "keydown"]) d.addEventListener(e, wake); wake();
  // Ein Klick ins Bild hält an oder spielt weiter, ein Doppelklick schaltet das Vollbild
  let tap = 0; d.body.onclick = e => { if (e.target.closest(".bar")) return; clearTimeout(tap); if (e.detail === 1) tap = win.setTimeout(() => { screenCtl()?.play(); paint(); }, 260); }; d.body.ondblclick = e => { if (e.target.closest(".bar")) return; win.clearTimeout(tap); full(); };
  // Tasten gehen an den Editor. Nur was die Leiste selbst braucht, bleibt hier
  d.addEventListener("keydown", e => { const t = e.target; if (/^(Escape|Tab)$/.test(e.key) || t.closest?.("button") && /^( |Enter)$/.test(e.key) || t === line && /^(Arrow|Home|End|Page)/.test(e.key)) return; const c = screenCtl(); if (!c) return;
    if (!c.ears) { const by = { ArrowLeft: -5, ArrowRight: 5 }[e.key]; if (e.key === " ") { e.preventDefault(); if (!e.repeat) c.play(); } else if (by) { e.preventDefault(); c.goTo(c.now() + by); } return paint(); }
    const x = new KeyboardEvent("keydown", { key: e.key, code: e.code, shiftKey: e.shiftKey, ctrlKey: e.ctrlKey, metaKey: e.metaKey, altKey: e.altKey, repeat: e.repeat, bubbles: true, cancelable: true }); document.body.dispatchEvent(x); if (x.defaultPrevented) e.preventDefault(); paint(); });
  win.setInterval(paint, 200); paint();
  return [names, bar];
}
document.addEventListener("play", e => {
  const v = e.target; if (!(v instanceof HTMLVideoElement)) return;
  if (!v.nextElementSibling?.classList.contains("popbtn")) v.after(h("button", { type: "button", className: "quiet popbtn", onclick: () => {
    if (!screenWin || screenWin.closed) { screenWin = open("", "dubsplice-bild", "popup,width=1280,height=720"); if (!screenWin) return banner("Dein Browser hat das Fenster blockiert. Erlaube es für diese Seite."); const d = screenWin.document; d.title = "DubSplice"; d.body.style.cssText = "margin:0;background:#000;display:grid;height:100vh"; screenVid = d.createElement("video"); screenVid.muted = true; screenVid.playsInline = true; screenVid.style.cssText = "width:100%;height:100vh;object-fit:contain"; d.body.style.position = "relative"; screenPic = d.createElement("img"); screenPic.hidden = true; screenPic.alt = ""; screenPic.style.cssText = "position:absolute;inset:0;width:100%;height:100vh;object-fit:contain;background:#000"; screenText = d.createElement("p"); screenText.hidden = true; screenText.style.cssText = "position:absolute;left:6%;right:6%;bottom:5%;margin:0;text-align:center;color:#fff;font:600 4.4vh/1.35 \"Avenir Next\",\"Segoe UI\",sans-serif;text-shadow:0 0 .3em #000,0 0 .1em #000,0 .1em .2em #000;pointer-events:none"; const css = new screenWin.CSSStyleSheet(); css.replaceSync(SCREENCSS); d.adoptedStyleSheets = [css];          // ein <style> sperrt die Sicherheitsregel der Seite
 screenText.className = "cap"; screenOf = v; d.body.replaceChildren(screenVid, screenPic, screenText, ...screenBar(screenWin)); screenWait = setInterval(() => { if (!screenOn()) screenSeat(); }, 500); }
    if (!v.again?.()) screenShow(v); screenSeat(); screenWin.focus(); } }, "Bild in eigenem Fenster"));
  screenShow(v);
}, true);
addEventListener("pagehide", () => screenWin?.close());
// Der Knopf wird beim Abspielen zu „Anhalten“, ein zweiter Klick stoppt
let playing = null;
// Wie angehört wird: Quelle, Tempo, Schleife, danach weiter. Gilt, bis die Seite neu lädt
const ear = { which: "new", rate: 1, loop: false };
async function listen(t, btn, how = {}) {
  if (playing?.btn === btn) return player.pause();
  btn.disabled = true;
  try { await play(await get("sound", { t, which: ear.which, ...how })); } finally { btn.disabled = false; }
  player.playbackRate = ear.rate; player.loop = ear.loop;
  const my = { btn, label: btn.textContent, p: player };
  // Wie lange noch? Laufende Zeit und Balken neben dem Knopf
  const bar = h("progress", { max: 1, value: 0, "aria-label": "Fortschritt der Hörprobe" }), time = h("span", {}), mini = s => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
  const run = h("span", { className: "run" }, bar, time);
  const tick = () => { if (my.done) return; const d = my.p.duration; if (Number.isFinite(d)) { bar.value = my.p.currentTime / d; time.textContent = `${mini(my.p.currentTime)} von ${mini(Math.round(d))}`; } requestAnimationFrame(tick); };
  btn.after(run); tick();
  const stop = () => { if (my.done) return; my.done = true; run.remove(); btn.textContent = my.label; btn.removeAttribute("aria-pressed"); if (playing === my) playing = null; };
  playing = my; btn.textContent = "Anhalten"; btn.setAttribute("aria-pressed", "true");
  my.p.addEventListener("pause", stop); my.p.addEventListener("ended", () => { stop(); });
}
// Fortlaufend abspielen, ohne Pausen zum Nachladen: Der Browser bekommt Bild und Ton als Strom und holt rechtzeitig das nächste Stück
const TYPE = 'video/mp4; codecs="avc1.4D401F, mp4a.40.2"', canStream = () => "MediaSource" in window && MediaSource.isTypeSupported(TYPE);
// Ist das eigene Fenster offen, geht derselbe Strom ein zweites Mal dorthin. Abgefilmt würde es ruckeln, weil der Browser am verdeckten Bild Bilder spart
function streamer(video, dur, said, which = () => "new", more = () => "") {
  let run = null, pull = 0;
  const stop = () => { run?.quit.abort(); run = null; clearInterval(pull); video.twin = false; };
  video.streamed = true; video.again = () => { if (!run || video.paused) return false; start(run.at + video.currentTime); return true; };
  // Beide laufen gleich: kleine Abweichungen gleicht das Tempo aus, große ein Sprung
  const follow = twin => { if (!screenOn()) { twin.src = ""; return stopTwin(); } const off = video.currentTime - twin.currentTime; if (video.paused !== twin.paused) video.paused ? twin.pause() : twin.play().catch(() => {});
    if (!video.paused && screenPic) screenPic.hidden = true; if (Math.abs(off) > .3) twin.currentTime = video.currentTime; twin.playbackRate = video.playbackRate * (Math.abs(off) > .3 || Math.abs(off) < .02 ? 1 : 1 + Math.max(-.06, Math.min(.06, off))); };
  const stopTwin = () => { clearInterval(pull); video.twin = false; };
  const start = async at => {
    stop(); const my = run = { quit: new AbortController(), at }, ms = new MediaSource(), ear = which(), twin = screenOn() ? screenVid : null; let other = null;
    URL.revokeObjectURL(video.src); video.src = URL.createObjectURL(ms); said("wird geladen …");
    await new Promise(ok => ms.addEventListener("sourceopen", ok, { once: true }));
    const buf = ms.addSourceBuffer(TYPE), calm = b => b.updating ? new Promise(ok => b.addEventListener("updateend", ok, { once: true })) : Promise.resolve(), idle = () => calm(buf);
    if (twin) try {
      const ms2 = new MediaSource(); URL.revokeObjectURL(twin.src); twin.srcObject = null; twin.src = URL.createObjectURL(ms2);
      await Promise.race([new Promise(ok => ms2.addEventListener("sourceopen", ok, { once: true })), new Promise((_, no) => setTimeout(no, 3000))]);
      if (run !== my) return; other = ms2.addSourceBuffer(TYPE); video.twin = true; for (const e of ["play", "pause", "seeked"]) video.addEventListener(e, () => { if (run === my && video.twin) follow(twin); }, { signal: my.quit.signal }); pull = setInterval(() => follow(twin), 400);
    } catch { other = null; }                                          // dann wie bisher abgefilmt
    if (run !== my) return;
    let line = Promise.resolve(); const also = fn => line = line.then(async () => { if (!other || run !== my || !video.twin) return; try { await calm(other); fn(other); await calm(other); } catch { other = null; stopTwin(); screenShow(video); } });          // der Reihe nach
    const put = async x => { also(b => b.appendBuffer(x)); for (;;) { await idle(); if (run !== my) return; try { buf.appendBuffer(x); return idle(); } catch (e) { if (e.name !== "QuotaExceededError") throw e; await new Promise(r => setTimeout(r, 1000)); } } };
    video.play().catch(() => said("Der Browser hat das Abspielen angehalten. Drücke auf ▶ im Bild."));
    try {
      for (let t = at; t < dur - .5 && run === my;) {
        const r = await fetch(`/api/play?t=${t}&which=${ear}${other ? "&big=1" : ""}${more()}`, { headers: { "X-DubSplice": KEY }, signal: my.quit.signal });
        if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error || "Unerwarteter Fehler.");
        await idle(); buf.timestampOffset = t - at; await also(b => { b.timestampOffset = t - at; });
        const rd = r.body.getReader();
        for (;;) { const { done, value } = await rd.read(); if (done || run !== my) break; await put(value); if (t === at) said(""); }
        if (run !== my) return;
        const end = buf.buffered.length ? buf.buffered.end(buf.buffered.length - 1) + at : t;
        if (end < t + 1) break;
        t = end;
        while (run === my && end - at - video.currentTime > 30) await new Promise(ok => setTimeout(ok, 1000));
        if (video.currentTime > 90) { await idle(); buf.remove(0, video.currentTime - 60); await also(b => b.remove(0, video.currentTime - 60)); }
      }
      await idle(); if (run === my && ms.readyState === "open") ms.endOfStream();
    } catch (e) { if (e.name !== "AbortError" && run === my) said(e.message); }
  };
  return { start, stop, now: () => run ? run.at + video.currentTime : null };
}
const sound = (label, t, how) => h("button", { type: "button", onclick: attempt(e => listen(t, e.currentTarget, how)) }, label);
const shotCache = new Map();
function shot(side, t, name) {
  const img = h("img", { alt: `Bild der Fassung ${name} bei ${clock(t)}` }), cap = h("figcaption", {}, name), k = side + t + (screenOn() ? "big" : "");          // im eigenen Fenster schärfer
  if (!shotCache.has(k)) shotCache.set(k, get("frame", { side, t, ...screenOn() ? { big: 1 } : {} }).then(b => URL.createObjectURL(b)));
  shotCache.get(k).then(u => { img.src = u; }, () => { img.hidden = true; cap.textContent = `${name}: hier gibt es kein Bild`; });
  return h("figure", {}, img, cap);
}
// Einen Schnitt verschieben: oben der Ton vor dem Schnitt, unten der danach. Kräftig ist, was zu hören sein wird
// ---- Zeitleiste: beide Fassungen übereinander, zum Hineinzoomen. Klick setzt die Stelle, Ziehen wählt einen Bereich
let tl = null;
const TRUST = { sound: "am Ton gemessen", sentence: "nach den Sätzen zugeordnet", picture: "nach dem Bild gelegt, am Ton nicht messbar", near: "nicht gemessen, von Nachbarstellen übernommen", own: "von dir festgelegt", room: "ruhiger Ton der Aufnahme als Überbrückung" };
// Eine Dauer: unter einer Minute in Sekunden, darüber als Uhrzeit
const secs = n => n < 60 ? `${n.toFixed(1).replace(".", ",")} s` : clock(n);
const pieceAt = (v, t) => v.pieces.find(s => t >= s.a && t < s.b) || v.pieces.at(-1);
// Was geschah mit diesem Stück?
function pieceText(p, t) {
  const v = p.view, s = pieceAt(v, t), i = v.pieces.indexOf(s), before = v.pieces.slice(0, i).reverse().find(x => x.d !== null);
  const name = { de: v.adj_name, alt: `${v.adj_name} aus der zweiten Fassung`, en: s.calm ? `${v.ref_name} ohne Stimme` : v.ref_name, sil: "Stille" }[s.src], ms = before && s.d !== null ? Math.round((s.d - before.d) * 1000) : 0;
  return [`Stück ${clock(s.a, true)} bis ${clock(s.b, true)}: ${name}`, ms ? `${Math.abs(ms) >= 1000 ? (Math.abs(ms) / 1000).toFixed(2).replace(".", ",") + " s" : Math.abs(ms) + " ms"} ${ms > 0 ? "später" : "früher"} aus der Aufnahme als davor` : "",
    s.gain ? `${Math.abs(s.gain).toFixed(1).replace(".", ",")} dB ${s.gain > 0 ? "lauter" : "leiser"}` : "", s.own ? "von Hand geändert" : "", s.trust ? TRUST[s.trust] : ""].filter(Boolean).join(", ") + ".";
}
// Zeitskala unter einer Wellenform oder Schnittliste: passende runde Schritte, bei starkem Zoom bis auf Zehntelsekunden
function scale(box, a, b) {
  const wide = box.clientWidth || 900, most = Math.max(2, Math.floor(wide / 95)), step = [.1, .2, .5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600].find(s => (b - a) / s <= most) || 7200;
  const out = [];
  for (let k = Math.ceil(a / step - 1e-6); k * step <= b + 1e-6; k++) {
    const t = k * step, x = (t - a) / (b - a) * 100;
    // Am rechten Rand steht die Zeit links vom Strich, wenn sie rechts keinen Platz hat. Passt sie auch dort nicht, bleibt der Strich allein
    const end = wide * (1 - x / 100) < 76, tight = end && out.length && wide * step / (b - a) < 160;
    out.push(h("span", { style: `left:${x}%`, className: end && !tight ? "end" : "" }, tight ? "" : clock(t, step < 1)));
  }
  box.replaceChildren(...out);
}
// Änderungen im Editor gehen der Reihe nach zum Programm und sind sofort zu sehen. Die Sätze prüft es danach, wenn gerade nichts mehr kommt
let editLine = Promise.resolve(), checkSoon = 0;
function edited(p, path, q) {
  const one = editLine.then(async () => { const got = await post(path, { ...q, fast: 1 }); for (let n = 0; n < 80 && studioKeys?.room.isConnected && studioKeys.room.held(); n++) await new Promise(r => setTimeout(r, 50)); p.view = got; if (shown !== p.id) return false; drawAttention(p, true); checkLater(p); return true; });
  editLine = one.catch(() => {});
  return one.catch(e => { brief(e.message); scrollTo({ top: 0 }); drawAttention(p, true); return false; });
}
function checkLater(p, wait = 900) {
  clearTimeout(checkSoon);
  checkSoon = setTimeout(async () => {
    const room = document.querySelector("#attention .studio"), typing = () => $("attention").contains(document.activeElement) && document.activeElement.matches("input[type=text], textarea, select");
    if (shown !== p.id || !p.view.due) return;
    const no = p.view.no, r = await post("recheck").catch(() => null);
    const show = () => { if (shown !== p.id || p.view.no !== no) return; if (room?.busy() || typing()) return void setTimeout(show, 500); p.view = r.view; if (room?.isConnected) { room.renew(p, true); besideRoom(p, room); if (anc) fillAnchor(p); } else drawAttention(p, true); };
    if (r?.view) show();
  }, wait);
}
// studio: der freie Editor. Oben Bild und gewähltes Stück, darunter die Zeitleiste. Er bleibt bei jeder Änderung stehen, nur sein Inhalt wird neu
let studioKeys = null;
// Eigene Tastenkürzel: gemerkt in diesem Browser. Pfeile und Strg Z bleiben fest
const KEYS = { play: [" ", "Abspielen und anhalten"], loop: ["l", "In Schleife"], slow: ["j", "Halbes Tempo ein oder aus"], time: ["t", "Zeit eintippen"], back: [",", "Ein Bild zurück"], ahead: [".", "Ein Bild vor"], fit: ["z", "Auf das Stück zoomen"], near: ["7", "10 Sekunden zeigen"], mid: ["8", "1 Minute zeigen"], far: ["9", "10 Minuten zeigen"], all: ["0", "Ganzen Film zeigen"], next: ["n", "Nächste Stelle"], prev: ["p", "Vorige Stelle"], earNew: ["1", "Ergebnis hören"], earRef: ["2", "Original hören"], earAdj: ["3", "Synchronfassung hören"], was: ["a", "Gedrückt halten: wie vor der letzten Änderung"], dub: ["d", "Synchronton nehmen"], ref: ["o", "Original nehmen"], hush: ["s", "Stille nehmen"], toolPick: ["v", "Werkzeug: Auswahl"], toolCut: ["c", "Werkzeug: Schere"], toolGlue: ["g", "Werkzeug: Kleben"], toolSlide: ["y", "Werkzeug: Verschieben"], toolFade: ["f", "Werkzeug: Fade"], toolStretch: ["r", "Werkzeug: Dehnen"], toolExtend: ["x", "Werkzeug: Verlängern"], split: ["k", "An der Abspielstelle teilen"], fetch: ["i", "Nächsten Schnitt an die Abspielstelle holen"], note: ["m", "Lesezeichen setzen oder entfernen"], wrong: ["h", "Hier stimmt’s nicht: neu messen"], split2: ["b", "Splitscreen ein oder aus"], meter: ["u", "Pegelanzeige ein oder aus"], in: ["+", "Vergrößern"], out: ["-", "Verkleinern"] };
// Wer aus Nuendo oder Cubase kommt, hat die Werkzeuge auf den Zahlen. Was zu hören ist, rückt dafür auf Q, W und E
const NUENDO = { toolPick: "1", toolSlide: "2", toolCut: "3", toolGlue: "4", toolFade: "5", earNew: "q", earRef: "w", earAdj: "e" };
const ownKeys = () => { let o = {}; try { o = JSON.parse(localStorage.getItem("keys")) || {}; } catch { /* unlesbar: Vorgabe */ } return Object.fromEntries(Object.entries(KEYS).map(([k, [d]]) => [k, typeof o[k] === "string" && o[k].length === 1 ? o[k] : d])); };
const keyFor = e => { const now = ownKeys(), c = e.key.length === 1 ? e.key.toLowerCase() : e.key; return Object.keys(now).find(k => now[k] === c); };
// Geordnet, wie man sie braucht. Dahinter die festen Tasten, die sich nicht ändern lassen
const CMD = /Mac/.test(navigator.platform) ? "⌘" : "Strg ", SHIFT = "⇧";
const KEYGROUPS = [["Abspielen und hören", ["play", "loop", "slow", "earNew", "earRef", "earAdj", "was", "split2", "meter"], [["Fünf Sekunden zurück, vor", "← →"]]],
  ["Springen", ["back", "ahead", "prev", "next", "time", "note"], [["Voriger, nächster Schnitt", "↑ ↓"]]],
  ["Zoom", ["out", "in", "near", "mid", "far", "all", "fit"], []],
  ["Werkzeuge", ["toolPick", "toolCut", "toolGlue", "toolSlide", "toolFade", "toolStretch", "toolExtend", "split", "fetch"], []],
  ["Stück ändern", ["dub", "ref", "hush"], [["Ton ein Bild früher, später", `${SHIFT}← ${SHIFT}→`], ["Kopieren", CMD + "C"], ["Einfügen", CMD + "V"], ["Dazumischen", SHIFT + CMD + "V"], ["Ton des Stücks löschen", "Entf"], ["Bild und Ton herausschneiden", SHIFT + "Entf"], ["Block dazunehmen", CMD + "Klick"]]],
  ["Zurück", [], [["Rückgängig", CMD + "Z"], ["Wiederholen", CMD === "⌘" ? SHIFT + CMD + "Z" : CMD + "Y"], ["Zum Werkzeug Auswahl", "Esc"]]]];
function keyBox() {
  const list = h("div", { className: "keylist" }), said = h("p", { className: "soft", role: "status" }); let wait = null;
  const save = o => { localStorage.setItem("keys", JSON.stringify(o)); draw(); };
  const draw = () => { document.dispatchEvent(new Event("keyschanged")); const now = ownKeys(); wait = null; const one = ([k, [, name]]) => { const b = h("button", { type: "button", "aria-label": `Taste ändern: ${name}`, onclick: () => { draw(); const me = list.querySelector(`[data-key="${k}"]`); me.textContent = "Taste drücken"; me.focus(); wait = k; said.textContent = ""; } }, { " ": "Leertaste", ",": "Komma", ".": "Punkt", "-": "−" }[now[k]] || now[k].toUpperCase()); b.dataset.key = k; return h("div", { className: "row" }, h("span", {}, name), b); };
    const placed = KEYGROUPS.flatMap(g => g[1]), rest = Object.keys(KEYS).filter(k => !placed.includes(k)), groups = rest.length ? [...KEYGROUPS, ["Weitere", rest, []]] : KEYGROUPS;
    list.replaceChildren(...groups.map(([title, ks, fixed]) => h("section", {}, h("h4", {}, title), ...ks.map(k => one([k, KEYS[k]])), ...fixed.map(([name, key]) => h("div", { className: "row" }, h("span", {}, name), h("kbd", {}, key)))))); };
  list.addEventListener("keydown", e => {
    if (!wait || /^Tab$/.test(e.key)) return; e.preventDefault(); e.stopPropagation(); const k = wait;
    if (e.key === "Escape") { draw(); return; }
    if (/^(Shift|Alt|AltGraph|Control|Meta|CapsLock|Dead)$/.test(e.key)) return;
    if (e.key.length !== 1 || e.metaKey || e.ctrlKey || e.key === "?") { said.textContent = "Es gehen Buchstaben, Ziffern, Zeichen und die Leertaste, ohne Strg und Cmd."; return; }
    const now = ownKeys(), c = e.key.toLowerCase(), other = Object.keys(now).find(x => x !== k && now[x] === c);
    if (other) { now[other] = now[k]; said.textContent = `Getauscht mit „${KEYS[other][1]}“.`; } now[k] = c; save(now); list.querySelector(`[data-key="${k}"]`).focus();
  });
  list.addEventListener("focusout", e => { if (wait && !list.contains(e.relatedTarget)) draw(); });
  draw();
  return h("section", { className: "keybox" }, h("h3", {}, "Tastenkürzel"), h("p", { className: "soft" }, "Zum Ändern auf eine Taste klicken und die neue drücken. Grau hinterlegte sind fest."), list, said, h("div", { className: "row" }, h("button", { type: "button", onclick: () => { save({ ...Object.fromEntries(Object.entries(KEYS).map(([k, [d]]) => [k, d])), ...NUENDO }); said.textContent = "Werkzeuge liegen auf 1 bis 5, Hören auf Q, W und E."; } }, "Wie in Nuendo und Cubase"), h("button", { type: "button", className: "quiet", onclick: () => { localStorage.removeItem("keys"); said.textContent = ""; draw(); } }, "Vorgabe wiederherstellen")));
}
// Pegelanzeige neben dem Bild: links und rechts, schneller Anstieg, langsamer Abfall, Spitzenwert darunter. Alle teilen sich einen AudioContext, mehr als ein paar erlaubt der Browser nicht
let vuCtx = null;
const VU_PLAY = .9, VU_LOW = -60, vuAt = db => Math.max(0, Math.min(1, 1 - db / VU_LOW)), vuDb = x => x > 0 ? 20 * Math.log10(x) : -Infinity;
function vuMeter(video) {
  const c = h("canvas", { "aria-hidden": "true" }), top = h("button", { type: "button", className: "vu-top", title: "Höchster Wert seit dem Start in dB. Klick setzt zurück", "aria-label": "Spitzenwert zurücksetzen", onclick: () => { most = -Infinity; tell(); } });
  const box = h("div", { className: "vu", title: "Pegel der Spur, die gerade zu hören ist, links und rechts. Rot heißt übersteuert" }, c, top);
  let taps = null, most = -Infinity, run = 0, last = 0, wire = false; const now = [VU_LOW, VU_LOW], held = [VU_LOW, VU_LOW], since = [0, 0], data = new Float32Array(2048);
  const tell = () => { top.textContent = most === -Infinity ? "–" : (most > -.05 && most < .05 ? "0,0" : most.toFixed(1).replace(".", ENGLISH ? "." : ",").replace("-", "−")); top.classList.toggle("over", most >= 0); };
  // Der Griff schiebt die Anzeige heraus oder hinein, der Platz geht an das Bild. Gemerkt für das nächste Mal
  const pull = h("button", { type: "button", className: "vu-pull", title: "Pegelanzeige ein- oder ausblenden: klicken oder ziehen", "aria-label": "Pegelanzeige ein- oder ausblenden" }, h("i", {})), off = () => document.body.classList.contains("novu");
  const show = on => { document.body.classList.toggle("novu", !on); pull.setAttribute("aria-expanded", String(on)); localStorage.setItem("novu", on ? "" : "1"); if (on) go(); };
  let from = null, moved = false;
  pull.addEventListener("pointerdown", e => { from = e.clientX; moved = false; pull.setPointerCapture(e.pointerId); });
  pull.addEventListener("pointermove", e => { if (from === null || Math.abs(e.clientX - from) < 10) return; show(e.clientX > from); moved = true; from = e.clientX; });
  for (const x of ["pointerup", "pointercancel"]) pull.addEventListener(x, () => { from = null; });
  pull.addEventListener("click", () => { if (!moved) show(off()); moved = false; });
  // clearsound.PREVIEW: Zum Anhören läuft der Ton um diesen Faktor leiser, gezeigt wird der Pegel im Film
  // Erst anschließen, wenn der Browser Ton erlaubt: Sonst bliebe der Film stumm
  const plug = async () => {
    if (!window.AudioContext) return box.remove();
    vuCtx ||= new AudioContext(); if (vuCtx.state !== "running") await vuCtx.resume(); if (taps || wire || vuCtx.state !== "running") return;
    wire = true; const from = vuCtx.createMediaElementSource(video), split = vuCtx.createChannelSplitter(2), both = vuCtx.createGain();
    both.channelCount = 2; both.channelCountMode = "explicit"; from.connect(vuCtx.destination); from.connect(both); both.connect(split);
    taps = [0, 1].map(i => { const a = vuCtx.createAnalyser(); a.fftSize = 2048; split.connect(a, i); return a; });
  };
  const draw = () => {
    const w = c.clientWidth, H = c.clientHeight, k = devicePixelRatio || 1; if (!w || !H) return;
    if (c.width !== Math.round(w * k) || c.height !== Math.round(H * k)) { c.width = Math.round(w * k); c.height = Math.round(H * k); }
    const g = c.getContext("2d"), css = getComputedStyle(box), y = db => 6 + (H - 12) * (1 - vuAt(db)); g.setTransform(k, 0, 0, k, 0, 0); g.clearRect(0, 0, w, H);
    g.font = `500 9px ${css.fontFamily}`; g.textAlign = "right"; g.textBaseline = "middle"; g.fillStyle = css.color;
    for (const db of H > 220 ? [0, -6, -12, -18, -24, -36, -48, -60] : [0, -12, -24, -48]) { g.fillText(String(-db), w - 21, y(db)); g.fillRect(w - 18, Math.round(y(db)), 2, 1); }
    for (const i of [0, 1]) {
      const x = w - 15 + i * 8; g.fillStyle = css.getPropertyValue("--idle"); g.fillRect(x, y(0), 7, y(VU_LOW) - y(0));
      for (const [a, b, col] of [[VU_LOW, -12, "#4caf50"], [-12, -3, "#f2c230"], [-3, 0, "#d63a3a"]]) if (now[i] > a) { const t = y(Math.min(b, now[i])); g.fillStyle = col; g.fillRect(x, t, 7, y(a) - t); }
      if (held[i] > VU_LOW) { g.fillStyle = css.getPropertyValue("--ink"); g.fillRect(x, y(Math.min(0, held[i])) - 1, 7, 2); }
    }
  };
  const step = t => {
    run = 0; if (!box.isConnected || off()) return; const gone = Math.min(.2, (t - last) / 1000 || 0), on = taps && !video.paused; last = t;
    for (const i of [0, 1]) {
      let p = -Infinity; if (on) { taps[i].getFloatTimeDomainData(data); let m = 0; for (const x of data) { const v = Math.abs(x); if (v > m) m = v; } p = vuDb(m / VU_PLAY); }
      now[i] = Math.max(VU_LOW, p, now[i] - 24 * gone); if (p >= held[i]) { held[i] = p; since[i] = t; } else if (t - since[i] > 1500) held[i] = Math.max(VU_LOW, held[i] - 24 * gone);
      if (p > most) { most = p; tell(); }
    }
    draw(); if (!video.paused || now.some(x => x > VU_LOW) || held.some(x => x > VU_LOW)) run = requestAnimationFrame(step);
  };
  const go = () => { if (off()) return; if (!video.paused) plug().catch(() => {}); if (!run) { last = performance.now(); run = requestAnimationFrame(step); } };
  video.addEventListener("play", go); show(localStorage.getItem("novu") !== "1");
  if (window.ResizeObserver) new ResizeObserver(draw).observe(c); addEventListener("theme", draw); tell();
  return { box, pull, reset: () => { most = -Infinity; tell(); } };
}
function timeline(p, studio) {
  let v = p.view; const W = 1000, el = (n, a) => { const e = document.createElementNS(NS, n); for (const k in a) e.setAttribute(k, a[k]); return e; };
  tl ||= { a: 0, b: v.dur, sel: null, at: 0 };
  let no = 0, wait = 0;
  const svg = el("svg", { viewBox: `0 0 ${W} 150`, preserveAspectRatio: "none", class: "tl", "aria-hidden": "true" });
  const X = t => (t - tl.a) / (tl.b - tl.a) * W, T = e => { const r = svg.getBoundingClientRect(); return Math.max(tl.a, Math.min(tl.b, tl.a + (e.clientX - r.left) / r.width * (tl.b - tl.a))); };
  let busy = false;                             // gerade wird gezogen
  // Bilder der Referenz, gezählt ab 1. Eine Zeit mitten im Bild gehört zu ihm
  const fps = v.fps || 25, frameNo = t => Math.floor(t * fps + .02) + 1, frameTime = n => Math.max(0, (n - 1) / fps), frames = frameNo(Math.max(0, v.dur - 1 / fps)), picNo = h("span", { className: "pic-no", title: "Bild der Referenz. Im Zeitfeld springt #7631 zu einem Bild" }), whereNow = () => { if (!studio) return `Stelle ${clock(tl.at, true)}`; picNo.textContent = `Bild ${frameNo(tl.at)} / ${frames}`; return ""; };
  const EDGE = 36;                              // Punkte am Rand der Zeitleiste, ab denen sie beim Ziehen mitläuft
  // Weg der Maus in Sekunden. Mit Strg oder Cmd ist ein Bildpunkt eine Tausendstelsekunde, beim Drücken und Loslassen springt nichts
  const pace = (e, t) => { let x = e.clientX; return e => { t += (e.clientX - x) * (e.ctrlKey || e.metaKey ? .001 : (tl.b - tl.a) / svg.getBoundingClientRect().width); x = e.clientX; return t; }; };
  const act = (path, q, at) => { if (tl.ear === "old") tl.ear = "new"; return act2(path, q, at); }, act2 = (path, q, at) => edited(p, path, q).then(ok => { if (ok && at !== undefined) heard(at); });
  const waves = el("g", {}), over = el("g", {}), shots = h("div", { className: "shots" }), range = h("p", { className: "soft", role: "status" });
  svg.append(waves, over);
  const ticks = h("div", { className: "ticks", "aria-hidden": "true" }), here = h("output", { className: "tl-now" });
  // Editor: Zeile „Ergebnis“ in den Farben der Quellen, darunter, wie sicher das ist. Alle Zeilen haben dasselbe Zeitmaß
  const RH = 60, res = el("svg", { viewBox: `0 0 ${W} ${RH}`, preserveAspectRatio: "none", class: "tl tl-res", "aria-hidden": "true" }), resBack = el("g", {}), ownBack = el("g", {}), resWave = el("g", {}), resOver = el("g", {}), pins = h("div", { className: "tl-pins", "aria-hidden": "true" }), outs = h("div", { className: "tl-outs", "aria-hidden": "true" }), lost = h("div", { className: "tl-lost", "aria-hidden": "true" });
  const safe = el("svg", { viewBox: `0 0 ${W} 10`, preserveAspectRatio: "none", class: "tl tl-safe", "aria-hidden": "true" }); res.append(resBack, ownBack, resWave, resOver);
  // Grün: gemessen oder von dir gelegt. Gelb: nur geschätzt oder nach dem Bild. Rot: hier ist noch eine Frage offen. Ampel wie bei DubSync
  const doubts = () => questions(p).filter(q => !decision(p, q)), sureOf = (s, t) => doubts().some(q => t >= q.a - .5 && t <= Math.max(q.b, q.a) + .5) ? "low" : s.src !== "de" || ["sound", "sentence", "own"].includes(s.trust) ? "high" : "mid";
  const drawResult = () => {
    const seen = v.pieces.filter(s => s.b > tl.a && s.a < tl.b), box = s => ({ x: X(Math.max(s.a, tl.a)), width: Math.max(.8, X(Math.min(s.b, tl.b)) - X(Math.max(s.a, tl.a))) });
    resBack.replaceChildren(...seen.map(s => el("rect", { ...box(s), y: 0, height: RH, class: `tl-part p-${s.src}${s.own ? " mine" : ""}` })));
    resOver.replaceChildren(); safe.replaceChildren(...seen.map(s => el("rect", { ...box(s), y: 0, height: 10, class: "safe-" + sureOf(s, -9) })), ...doubts().filter(q => q.b > tl.a && q.a < tl.b).map(q => el("rect", { x: X(Math.max(q.a, tl.a)), width: Math.max(3, X(Math.min(Math.max(q.b, q.a), tl.b)) - X(Math.max(q.a, tl.a))), y: 0, height: 10, class: "safe-low" })), ...(v.apart || []).filter(q => q.b > tl.a && q.a < tl.b).map(q => el("rect", { x: X(Math.max(q.a, tl.a)), width: Math.max(3, X(Math.min(q.b, tl.b)) - X(Math.max(q.a, tl.a))), y: 6.5, height: 3.5, class: "safe-apart" })));
    for (const x of picked()) resOver.append(el("rect", { x: X(x[0]), width: Math.max(1, X(x[1]) - X(x[0])), y: 1.2, height: RH - 2.4, class: "tl-frame" }));
    outs.replaceChildren(...(v.gone || []).filter(x => x[1] > tl.a && x[0] < tl.b).map(([a, b]) => { const u = Math.max(a, tl.a), w = Math.min(b, tl.b), n = (w - u) / (tl.b - tl.a) * 100; return h("i", { style: `left:${(u - tl.a) / (tl.b - tl.a) * 100}%;width:${n}%` }, n > 14 ? h("b", {}, `${secs(b - a)} herausgeschnitten`) : n > 5 ? h("b", {}, secs(b - a)) : null); }));
    lost.replaceChildren(...[...outs.children].map(x => h("i", { style: x.getAttribute("style") })));
    resOver.append(el("line", { x1: X(tl.at), x2: X(tl.at), y1: 0, y2: RH, class: "tl-at" }));
    const cuts = v.cuts.filter(c => c.t > tl.a && c.t < tl.b), wide = res.getBoundingClientRect().width || 900;
    const loudly = c => Math.abs(c.jump || 0) >= 8 && tl.b - tl.a <= 1800, pinAt = c => (c.t - tl.a) / (tl.b - tl.a) * wide, told = new Set();          // der größere Sprung zuerst, daneben nur, was Platz hat
    for (const c of cuts.filter(loudly).sort((x, y) => Math.abs(y.jump) - Math.abs(x.jump))) if ([...told].every(o => Math.abs(pinAt(o) - pinAt(c)) > 52)) told.add(c);
    pins.replaceChildren(...cuts.length > wide / 9 ? [] : cuts.map(c => { const loud = told.has(c); return h("i", { title: loudly(c) ? `Pegelsprung ${dB(c.jump)}` : "", className: rv?.marks.some(t => Math.abs(t - c.t) < .5) ? "kept" : "", style: `left:${(c.t - tl.a) / (tl.b - tl.a) * 100}%` }, loud ? h("b", {}, `${c.jump > 0 ? "+" : "−"}${Math.abs(Math.round(c.jump))} dB`) : null); }));
  };
  svg.addEventListener("pointermove", e => { here.textContent = clock(T(e), true); });
  svg.addEventListener("pointerleave", () => { if (!pulled) here.textContent = whereNow(); });
  const from = h("input", { type: "text", size: 9, "aria-label": "Bereich von" }), to = h("input", { type: "text", size: 9, "aria-label": "Bereich bis" });
  // Lautstärke der eingesetzten Stücke als Linie zum Ziehen. Die Mitte ist, was für diesen Film üblich ist
  let inset, usual;
  const levels = () => { inset = v.pieces.filter(s => s.src === "en").reduce((l, s) => { const n = l.at(-1); if (n && s.a - n.b < .02 && n.gain === s.gain) n.b = s.b; else l.push({ a: s.a, b: s.b, gain: s.gain }); return l; }, []);
    usual = (g => g.length ? g[g.length >> 1] : 0)(inset.map(s => s.gain).sort((a, b) => a - b)); };
  levels();
  const level = t => 10 ** (((inset.find(s => s.a <= t && t < s.b) || { gain: usual }).gain - usual) / 20), Y = db => 38 - Math.max(-15, Math.min(15, db)) * 2.2;
  const dB = x => `${x > 0 ? "+" : x < 0 ? "−" : ""}${Math.abs(x).toFixed(1).replace(".", ",")} dB`;
  const drawLevels = () => { for (const s of inset) if (s.b > tl.a && s.a < tl.b && s.b - s.a >= .2) {
    const x1 = X(Math.max(s.a, tl.a)), x2 = Math.max(x1 + 2, X(Math.min(s.b, tl.b))), seen = el("line", { x1, x2, y1: Y(s.gain - usual), y2: Y(s.gain - usual), class: "tl-level" }), grab = el("line", { x1, x2, y1: Y(s.gain - usual), y2: Y(s.gain - usual), class: "tl-grab" });
    let from = null, by = 0;
    const put = () => { for (const q of [seen, grab]) for (const k of ["y1", "y2"]) q.setAttribute(k, Y(s.gain - usual + by)); here.textContent = `Ab ${clock(s.a, true)}: ${dB(by)}`; };
    grab.addEventListener("pointerdown", e => { e.stopPropagation(); from = e.clientY; by = 0; grab.setPointerCapture(e.pointerId); put(); });
    grab.addEventListener("pointermove", e => { e.stopPropagation(); if (from === null) { here.textContent = `Ab ${clock(s.a, true)}: hoch oder runter ziehen`; return; }
      by = Math.max(-15, Math.min(15, Math.round((from - e.clientY) / svg.getBoundingClientRect().height * 150 / 2.2 * 2) / 2)); put(); });
    const end = keep => attempt(async e => { e.stopPropagation(); if (from === null) return; from = null; const db = by; by = 0;
      if (!keep || !db) { put(); mark(); return; }
      act("edit", { a: s.a, b: s.b, what: "gain", db }, s.a); });
    grab.addEventListener("pointerup", end(true)); grab.addEventListener("pointercancel", end(false));
    over.append(seen, grab);
  } };
  // Eine Schnittkante ziehen. Am Rand läuft die Zeitleiste mit
  let pulled = null;
  const outside = x => { const r = ticks.getBoundingClientRect(), u = x - r.left; return u > r.width - EDGE ? u - r.width + EDGE : u < EDGE ? u - EDGE : 0; };
  const speed = out => Math.sign(out) * (.15 + 1.5 * Math.min(1, Math.abs(out) / 100) ** 1.5);
  const pullCut = (e, c) => {
    const move = pace(e, c.t), me = pulled = { c, at: c.t, raw: c.t, calm: null, x: e.clientX, alt: false, moved: false, t: performance.now(), loaded: 0, put: () => {}, lines: [] }; busy = true;
    get("pauses", { cut: c.i }).then(r => { me.calm = r.spans; }, () => {});
    // In Sprechpausen rastet die Kante ein. Mit Alt nicht, mit Strg oder Cmd geht es in Tausendsteln
    const snap = t => { if (!me.calm || me.calm.some(([a, b]) => t >= a && t <= b)) return t; const near = Math.min(.3, (tl.b - tl.a) / 60), to = me.calm.flatMap(([a, b]) => [Math.min(b, a + .04), Math.max(a, b - .04)]).sort((x, y) => Math.abs(x - t) - Math.abs(y - t))[0]; return to !== undefined && Math.abs(to - t) <= near ? to : t; };
    // Neben einer Lücke rastet sie am anderen Ende ein: Dann ist die Lücke zu
    const shut = v.pieces.filter(s => s.src === "sil").flatMap(s => Math.abs(s.a - c.t) < .02 ? [s.b] : Math.abs(s.b - c.t) < .02 ? [s.a] : []).filter(t => t > .05 && t < v.dur - .05);
    const place = () => { const raw = Math.max(c.least, Math.min(c.most, me.raw)), end = me.alt ? undefined : shut.find(t => Math.abs(X(t) - X(raw)) < 12 && t >= c.least - .01 && t <= c.most + .01); me.at = end ?? (me.alt ? raw : Math.max(c.least, Math.min(c.most, snap(raw)))); me.put(me.at); if (end !== undefined) here.textContent = "Lücke geschlossen"; for (const x of me.lines) x.classList.toggle("snapped", me.at !== raw); };
    const onMove = e => { me.raw = move(e); me.x = e.clientX; me.alt = e.altKey || e.ctrlKey || e.metaKey; me.moved = true; place(); };
    const run = setInterval(() => { const now = performance.now(), dt = Math.min(.2, (now - me.t) / 1000), out = outside(me.x), n = tl.b - tl.a; me.t = now; if (!svg.isConnected) return done(false);
      if (!out || !me.moved || me.at <= c.least && out < 0 || me.at >= c.most && out > 0) return; const a = Math.max(0, Math.min(v.dur - n, tl.a + speed(out) * n * dt)); if (a === tl.a) return;
      me.raw += a - tl.a; tl.a = a; tl.b = a + n; mark(); place(); want(); }, 33);
    const done = keep => { clearInterval(run); removeEventListener("pointermove", onMove, true); removeEventListener("pointerup", up, true); removeEventListener("pointercancel", drop, true); const t = me.at; pulled = null; busy = false;
      if (!keep || Math.abs(t - c.t) < .002) { tl.at = Math.max(tl.a, Math.min(tl.b, c.t)); mark(); return look(); } tl.sel = null; act("move", { cut: c.i, at: c.t, t }, t); };
    const up = e => { e.stopPropagation(); done(true); }, drop = () => done(false);
    addEventListener("pointermove", onMove, true); addEventListener("pointerup", up, true); addEventListener("pointercancel", drop, true); mark();
  };
  // Stücke mit ihren Grenzen. Eine Grenze lässt sich ziehen, der Nachbar passt sich an
  // Nummerierte Fähnchen: Wo ist etwas offen? Dieselben Nummern stehen bei „Stelle 5 von 18“. Was zu dicht liegt, wird zu einem Fähnchen
  const flags = h("div", { className: "qflags" }); let flagsOf = "";
  const questionAt = (s = pieceAt(v, tl.at)) => { const far = x => Math.abs(x.t - tl.at) + (decision(p, x) ? .3 : 0); return questions(p).reduce((n, x, i, all) => x.t < s.a - 1 || x.t > s.b + 1 || n >= 0 && far(all[n]) <= far(x) ? n : i, -1); };
  const drawFlags = () => {
    const all = questions(p), wide = flags.getBoundingClientRect().width || 1100, here = questionAt(), said = all.map(q => !!decision(p, q)), key = [tl.a, tl.b, Math.round(wide), here, said.join(""), all.length, rv.marks.join("/")].join(); if (studio) { const on = markHere(); bookmark.setAttribute("aria-pressed", String(on)); bookmark.title = on ? "Lesezeichen entfernen (M)" : "Lesezeichen setzen (M): für später merken. Alle stehen unter „Änderungen“"; bookmark.setAttribute("aria-label", on ? "Lesezeichen entfernen" : "Lesezeichen setzen"); } if (key === flagsOf) return; flagsOf = key;
    const groups = []; all.forEach((q, i) => { const x = (q.t - tl.a) / (tl.b - tl.a) * wide; if (x < -1 || x > wide + 1) return; const g = groups.at(-1); if (g && x - g.end < (g.list.length > 1 ? 34 : 27)) { g.list.push(i); g.end = x; } else groups.push({ x, end: x, list: [i] }); });
    flags.replaceChildren(...groups.map(g => { const open = g.list.filter(i => !said[i]), now = g.list.includes(here), one = g.list.length === 1, a = g.list[0] + 1, b = g.list.at(-1) + 1, go = open.length ? open[0] : g.list[0];
      const name = q => q.title.split(". ").map(t => easy(v, t, q.text || "")[0]).join(", ");
      const f = h("button", { type: "button", className: now ? "now" : open.length ? "" : "done", title: g.list.slice(0, 8).map(i => `${i + 1}: ${name(all[i])}${said[i] ? ` (${decision(p, all[i])})` : ""}`).join("\n") + (g.list.length > 8 ? "\n…" : ""), onclick: () => jumpTo(all[go].t) }, one ? String(a) : `${a}–${b}`);
      f.setAttribute("aria-label", one ? `Stelle ${a}` : `Stellen ${a} bis ${b}`); f.style.left = `${Math.max(12, Math.min(wide - 12, (g.x + g.end) / 2)) / wide * 100}%`; return f; }),
      ...rv.marks.filter(t => t >= tl.a && t <= tl.b).map(t => { const b = h("button", { type: "button", className: "ribbon", title: `Lesezeichen bei ${clock(t, true)}`, onclick: () => jumpTo(t) }, ico("ribbon")); b.setAttribute("aria-label", "Lesezeichen"); b.style.left = `${(t - tl.a) / (tl.b - tl.a) * 100}%`; return b; }));
  };
  const drawPieces = () => { drawEdges(); drawFlags(); resOver.append(grips); if (blend) resOver.append(blend.shape); };
  let splitHeld = null;                        // Teilung, die gerade gezogen wird: { t, at, hold }
  const drawEdges = () => {
    drawResult(); drawFades();
    for (const c of v.splits || []) if (c.t > tl.a && c.t < tl.b) {
      const now = splitHeld?.t === c.t ? splitHeld.at : c.t, seen = el("line", { x1: X(now), x2: X(now), y1: 0, y2: RH, class: "tl-split" }), grab = el("line", { x1: X(now), x2: X(now), y1: 0, y2: RH, class: "tl-hold" });
      grab.addEventListener("pointerdown", e => { if (e.button) return; e.stopPropagation(); const me = splitHeld = { t: c.t, at: c.t, hold: pace(e, c.t) }; busy = true;
        const move = e => { me.at = Math.max(c.least, Math.min(c.most, me.hold(e))); drawPieces(); here.textContent = `Teilung ${clock(me.at, true)}`; };
        const end = keep => e => { e.stopPropagation(); removeEventListener("pointermove", move, true); removeEventListener("pointerup", up, true); removeEventListener("pointercancel", off, true); splitHeld = null; busy = false; const t = Math.round(me.at * 1000) / 1000; if (!keep || Math.abs(t - c.t) < .01) return mark(); edited(p, "edit", { what: "join", t: c.t }).then(ok => ok && edited(p, "edit", { what: "split", t })); };
        const up = end(true), off = end(false); addEventListener("pointermove", move, true); addEventListener("pointerup", up, true); addEventListener("pointercancel", off, true); });
      grab.addEventListener("pointermove", () => { if (!busy) here.textContent = `Geteilt bei ${clock(c.t, true)}`; });
      resOver.append(seen, grab);
    }
    if (tl.b - tl.a > 900) return;
    const names = { de: v.adj_name, alt: v.adj_name, en: v.ref_name, sil: "Stille" }, near = 9 * W / Math.max(300, svg.getBoundingClientRect().width || 900);
    v.cuts.forEach((c, n) => { if (!(c.t > tl.a && c.t < tl.b) && pulled?.c.i !== c.i) return;
      const line = (H, k) => el("line", { x1: X(c.t), x2: X(c.t), y1: 0, y2: H, class: k }), seen = line(150, "tl-edge"), seen2 = line(RH, "tl-edge"), grab = line(150, "tl-hold"), grab2 = line(RH, "tl-hold"), gone = el("rect", { y: 0, height: 150, width: 0, class: "tl-moved" });
      // Liegen Schnitte zu dicht, trifft sie niemand: erst näher heran
      if ([v.cuts[n - 1], v.cuts[n + 1]].some(o => o && Math.abs(X(o.t) - X(c.t)) < near)) { over.append(seen); resOver.append(seen2); return; }
      const put = t => { for (const q of [seen, grab, seen2, grab2]) for (const k of ["x1", "x2"]) q.setAttribute(k, X(t)); const by = t - c.t, len = Math.abs(by).toFixed(2).replace(".", ",");
        gone.setAttribute("x", X(Math.min(t, c.t))); gone.setAttribute("width", Math.abs(X(t) - X(c.t))); here.textContent = Math.abs(by) < .001 ? `Schnitt ${clock(t, true)}` : `Schnitt ${clock(t, true)}: ${names[by > 0 ? c.left : c.right]} ${len} s länger`; };
      // Gezogen wird über das ganze Fenster: Läuft die Zeitleiste am Rand mit, zeichnet sie sich neu, und der Griff ist ein anderer
      for (const g of [grab, grab2]) { g.addEventListener("pointerdown", e => { if (e.button) return; e.stopPropagation(); e.preventDefault(); pullCut(e, c); }); g.addEventListener("pointermove", () => { if (!pulled) here.textContent = `Schnitt ${clock(c.t, true)}, zum Ziehen`; }); }
      if (pulled?.c.i === c.i) { pulled.put = put; pulled.lines = [seen, seen2]; put(pulled.at); }
      over.append(gone, seen, grab); resOver.append(seen2, grab2);
    });
  };
  // Eigene Lautstärkekurve: Doppelklick setzt einen Punkt, Ziehen ändert ihn, Doppelklick auf einen Punkt nimmt ihn weg
  let draws = false; const VY = db => db <= -30 ? 148 : 75 - Math.max(-30, Math.min(12, db)) * (db < 0 ? 2.3 : 5.5), VD = y => y >= 146 ? -60 : Math.round(Math.max(-30, Math.min(12, (75 - y) / (y > 75 ? 2.3 : 5.5))) * 2) / 2;
  const curveAt = (c, t) => { if (!c.length || t < c[0][0] || t > c.at(-1)[0]) return 0; const i = c.findIndex(x => x[0] >= t); if (i <= 0) return c[0][1]; const [t0, a] = c[i - 1], [t1, b] = c[i]; return a + (b - a) * (t - t0) / Math.max(1e-6, t1 - t0); };
  const saveCurve = c => act("curve", { points: c });
  const drawCurve = () => {
    const c = v.curve || []; if (!draws && !c.length) return;
    const pts = [[tl.a, curveAt(c, tl.a)], ...c.filter(x => x[0] > tl.a && x[0] < tl.b), [tl.b, curveAt(c, tl.b)]], line = el("polyline", { points: pts.map(([t, d]) => `${X(t)},${VY(d)}`).join(" "), class: "tl-curve" });
    over.append(line); if (!draws) return;
    const w = 11 * W / Math.max(300, svg.getBoundingClientRect().width || 900);
    c.forEach((x, i) => { if (x[0] < tl.a || x[0] > tl.b) return;
      const dot = el("rect", { x: X(x[0]) - w / 2, y: VY(x[1]) - 5.5, width: w, height: 11, class: "tl-dot" }); let now = null;
      const put = e => { const r = svg.getBoundingClientRect(), lo = i ? c[i - 1][0] + .02 : 0, hi = i < c.length - 1 ? c[i + 1][0] - .02 : v.dur; now = [Math.max(lo, Math.min(hi, T(e))), VD((e.clientY - r.top) / r.height * 150)]; dot.setAttribute("x", X(now[0]) - w / 2); dot.setAttribute("y", VY(now[1]) - 5.5); here.textContent = `${clock(now[0], true)}: ${now[1] <= -60 ? "Ruhe" : dB(now[1])}`; };
      dot.addEventListener("pointerdown", e => { if (e.button) return; e.stopPropagation(); now = [...x]; dot.setPointerCapture(e.pointerId); });
      dot.addEventListener("pointermove", e => { e.stopPropagation(); if (now) put(e); });
      dot.addEventListener("pointerup", e => { e.stopPropagation(); if (!now) return; const n = now; now = null; if (Math.abs(n[0] - x[0]) > .005 || n[1] !== x[1]) saveCurve(c.map((y, k) => k === i ? n : y)); });
      dot.addEventListener("pointercancel", () => { now = null; mark(); });
      dot.addEventListener("dblclick", e => { e.stopPropagation(); saveCurve(c.filter((_, k) => k !== i)); });
      over.append(dot); });
  };
  // Den Doppelklick erkennt pointerup: Der erste Klick zeichnet neu, danach meldet der Browser keinen mehr
  let tapped = [0, 0]; const bendHere = e => {
    const c = v.curve || [], t = T(e), r = svg.getBoundingClientRect(), db = VD((e.clientY - r.top) / r.height * 150), wide = (tl.b - tl.a) / 20;
    // Der erste Punkt weit und breit bekommt links und rechts einen Halt, damit er nur hier wirkt
    const inside = c.length && t > c[0][0] && t < c.at(-1)[0], hold = inside ? [] : [[t - wide, 0], [t + wide, 0]].filter(x => x[0] >= 0 && x[0] <= v.dur && !c.some(y => Math.abs(y[0] - x[0]) < wide));
    saveCurve([...c, ...hold, [t, db]].sort((a, b) => a[0] - b[0]));
  };
  // Belege: Wo bestätigen gemeinsame Geräusche den Ton? Gemessen wird häppchenweise, dabei bleibt alles bedienbar
  let proof = null, proofNo = 0; const proofSaid = h("span", { className: "soft", role: "status" });
  const toBare = () => { const o = proof?.open || []; if (!o.length) return; const x = o.find(x => x[0] > tl.at + .05) || o[0]; tl.at = x[0]; tl.sel = [x[0], x[1]]; view(x[0] - 5, x[1] + 5); mark(); look(); };
  const bare = h("button", { type: "button", hidden: true, onclick: toBare }, "Nächste Stelle ohne Beleg");
  const measureProof = async () => { const my = ++proofNo; bare.hidden = true;
    try { do { const r = await get("evidence"); if (my !== proofNo || !proof || !svg.isConnected) return; proof = r; mark(); proofSaid.textContent = r.done < .999 ? `Belege werden gemessen: ${Math.round(r.done * 100)} %` : r.open.length ? "" : "Überall, wo gesprochen wird, gibt es Belege in der Nähe."; } while (proof.done < .999); bare.hidden = !proof.open.length; bare.textContent = proof.open.length === 1 ? "Eine Stelle ohne Beleg" : `Nächste von ${proof.open.length} Stellen ohne Beleg`; }
    catch (e) { proofSaid.textContent = e.message; } };
  const drawProof = () => { if (!proof) return; for (const x_ of proof.good) { const [a, b] = x_; if (b > tl.a && a < tl.b) over.append(el("rect", { x: X(a), width: Math.max(1, X(b) - X(a)), y: 137, height: 6, class: x_[2] === "p" ? "tl-proof seen" : "tl-proof" })); }
    for (const [a, b] of proof.open) if (b > tl.a && a < tl.b) over.append(el("rect", { x: X(a), width: Math.max(2, X(b) - X(a)), y: 137, height: 6, class: "tl-bare" })); };
  // Ton im gewählten Stück verschieben, ohne die Schnitte zu ändern
  // Mehrere Blöcke wählen: Cmd oder Strg und Klick nimmt einen dazu oder wieder weg. Gilt, solange einer davon der gewählte ist
  const picked = () => !tl.sel ? [] : tl.picks?.length > 1 && tl.picks.some(x => x[0] === tl.sel[0] && x[1] === tl.sel[1]) ? tl.picks : [tl.sel], several = () => picked().length > 1 ? { spans: picked() } : {};
  const pickMore = s => { const all = picked(), on = all.some(x => x[0] === s.a && x[1] === s.b); tl.picks = on && all.length > 1 ? all.filter(x => x[0] !== s.a || x[1] !== s.b) : on ? all : [...all, [s.a, s.b]].sort((x, y) => x[0] - y[0]); tl.sel = on ? tl.picks.at(-1) : [s.a, s.b]; };
  const goneAt = t => (v.gone || []).find(x => t >= x[0] && t < x[1]);
  const slipOf = () => { if (!tl.sel || picked().length > 1) return null; const s = pieceAt(v, (tl.sel[0] + tl.sel[1]) / 2), a = Math.max(s.a, tl.sel[0]), b = Math.min(s.b, tl.sel[1]); return s.src === "de" && b - a >= .2 ? { a, b, d: s.d } : null; };
  // Mehrere gewählte Blöcke rücken zusammen, wenn in allen die anzupassende Fassung läuft
  const group = () => { const all = picked(); return all.length > 1 && all.every(([a, b]) => pieceAt(v, (a + b) / 2).src === "de") ? all : null; };
  const slip = by => { const many = group(), x = slipOf(); if (many) act("edit", { what: "slip", a: many[0][0], b: many[0][1], spans: many, by }, many[0][0]).then(ok => { if (ok !== false) { tl.picks = many; mark(); } }); else if (x) act("edit", { what: "slip", a: x.a, b: x.b, by }, x.a <= tl.at && tl.at < x.b ? tl.at : x.a); };
  // Beim Ziehen läuft die Welle mit. Was von außen hereinkommt, wird gleich beim Anfassen geholt
  let ghost = null;
  const lift = x => {
    const clip = `c${Math.random().toString(36).slice(2)}`, g = el("g", { class: "tl-lift" }), move = el("g", {}), u = Math.max(tl.a, x.a), w = Math.min(tl.b, x.b), box = el("clipPath", { id: clip });
    box.append(el("rect", { x: X(u), width: Math.max(1, X(w) - X(u)), y: 76, height: 62 })); g.setAttribute("clip-path", `url(#${clip})`); g.append(el("rect", { x: X(u), width: Math.max(1, X(w) - X(u)), y: 76, height: 62, class: "tl-lifted" }), move);
    const still = el("g", { transform: waves.getAttribute("transform") || "matrix(1 0 0 1 0 0)" }); still.append(...[...waves.querySelectorAll(".w-de")].map(r => r.cloneNode())); move.append(still);
    over.append(box, g); ghost = { move, g }; const mine = ghost, half = (tl.b - tl.a) / 2, a = Math.max(0, tl.a - half), b = Math.min(v.dur, tl.b + half);
    get("lane", { a, b, d: x.d }).then(r => { if (ghost !== mine) return; const w = (X(b) - X(a)) / 500; move.replaceChildren(...r.adj.map((y, i) => el("rect", { x: X(a) + i * w, width: w * .85, y: 112 - Math.max(.6, y * 33), height: Math.max(1.2, y * 66), class: "w-de" }))); }, () => {});
  };
  const mark = () => {
    if (studio && !tl.sel) { const s = pieceAt(v, tl.at); tl.sel = [s.a, s.b]; }          // im Editor ist immer ein Stück gewählt
    over.replaceChildren();
    if (!studio) for (const s of v.pieces) if (["near", "picture"].includes(s.trust) && s.b > tl.a && s.a < tl.b) over.append(el("rect", { x: X(s.a), width: Math.max(1, X(s.b) - X(s.a)), y: 72, height: s.trust === "near" ? 7 : 4, class: "tl-" + s.trust }));
    if (!studio) for (const c of v.checks) if (c.b > tl.a && c.a < tl.b) over.append(el("rect", { x: X(c.a), width: Math.max(3, X(c.b) - X(c.a)), y: 1, height: 148, class: "tl-check" }));
    for (const k of v.anchors) if (k.b > tl.a && k.a < tl.b) over.append(el("rect", { x: X(k.a), width: Math.max(3, X(k.b) - X(k.a)), y: 145, height: 5, class: "tl-own" }));
    ghost = null; ride();
    if (studio) { drawPieces(); drawMap(); }
    if (!draws) drawLevels();
    if (tl.sel) over.append(el("rect", { x: X(tl.sel[0]), width: Math.max(1, X(tl.sel[1]) - X(tl.sel[0])), y: 0, height: 150, class: "tl-sel" }));
    over.append(el("line", { x1: X(tl.at), x2: X(tl.at), y1: 0, y2: 150, class: "tl-at" }));
    if (studio) { drawProof(); drawCurve(); }
    range.textContent = `Gezeigt: ${clock(tl.a, true)} bis ${clock(tl.b, true)}`;
    if (!pulled) here.textContent = whereNow();
    scale(ticks, tl.a, tl.b);
    from.value = tl.sel ? clock(tl.sel[0], true) : ""; to.value = tl.sel ? clock(tl.sel[1], true) : "";
    for (const b of studio ? acts : [...acts, other]) b.disabled = !tl.sel;
    about.textContent = pieceText(p, tl.sel ? (tl.sel[0] + tl.sel[1]) / 2 : tl.at);
    place.textContent = studio ? clockFine(tl.at) : `Stelle ${clock(tl.at, true)}`;
    if (empty) { empty.hidden = !!tl.sel; chosen.hidden = !tl.sel; }
    const now = tl.sel && pieceAt(v, (tl.sel[0] + tl.sel[1]) / 2).src;
    const soft = tl.sel && pieceAt(v, (tl.sel[0] + tl.sel[1]) / 2).calm;
    ["en", "de", "sil"].forEach((k, i) => acts[i].setAttribute("aria-pressed", String(now === k && !(k === "en" && soft))));
    calm.disabled = !tl.sel; calm.setAttribute("aria-pressed", String(!!soft));
    if (studio) { for (const [side, i] of [["in", fadeIn], ["out", fadeOut]]) if (document.activeElement !== i) { const s = pieceAt(v, (tl.sel[0] + tl.sel[1]) / 2), n = fadeOf(s, side); i.value = n ? String(n).replace(".", ",") : ""; } const box = ticks.closest(".lanes"); if (box) { const x = (tl.at - tl.a) / (tl.b - tl.a) * 100; box.style.setProperty("--at", x + "%"); box.classList.toggle("away", x < 0 || x > 100); box.style.setProperty("--whole", tl.at / v.dur * 100 + "%"); } drawOwn(); drawFacts2(); drawCaps(); if (flow.hidden || flow.paused) memoAt(); const can = !!slipOf() || !!group(); for (const b of [...slips, slipIn]) b.disabled = !can; if ((outBtn.firstChild.data = outNow() ? "Zurückholen" : "Herausschneiden", outBtn.setAttribute("aria-label", outNow() ? "Die Stelle kommt wieder in den Film" : "Nimmt Bild und Ton ganz aus dem Film, zum Beispiel ein Intro oder Werbung"), gainIn.disabled = fadeIn.disabled = fadeOut.disabled = picked().length > 1, tl.sel) && document.activeElement !== gainIn) { gainIn.value = dB(gainNow()); gainIn.removeAttribute("aria-invalid"); if (document.activeElement !== volume || !volume.matches(":active")) volume.value = gainNow(); volume.disabled = now === "sil"; } const q = openAt(), past = q ? null : near(true), was = past && `told ${past.key} ${decision(p, past)}`; asked.hidden = !q && !past; asked.classList.toggle("told", !!past); if (past && asked.dataset.q !== was) { asked.dataset.q = was; drawTold(past); } const askKey = q && [q.key, q.title, q.check?.choice, v.cuts.find(c => Math.abs(c.t - q.t) < .05)?.jump, rv.last?.key, questions(p).filter(x => !decision(p, x)).length].join(); if (q && asked.dataset.q !== askKey) { asked.dataset.q = askKey; fillChoices(q); drawAsk(q); snug(); } }
  };
  // Wellen und Bilder sind je einen Ausschnitt weiter nach links und rechts gezeichnet, als zu sehen ist. Beim Schieben wandern sie sofort mit, der Server muss dafür nichts liefern
  let laid = null, pics = null, inflight = false;
  const ride = () => { const n = tl.b - tl.a;
    if (laid) for (const g of [waves, resWave]) g.setAttribute("transform", `matrix(${(laid.b - laid.a) / n} 0 0 1 ${(laid.a - tl.a) / n * W} 0)`);
    if (pics) for (const k of ["ref", "adj"]) { const e = strips[k].firstChild; if (e) { e.style.left = `${(pics.a - tl.a) / n * 100}%`; e.style.width = `${(pics.b - pics.a) / n * 100}%`; } } };
  const short = () => { const n = tl.b - tl.a; return !laid || Math.abs(laid.n / n - 1) > .02 || laid.a > 0 && tl.a < laid.a + n * .3 || laid.b < v.dur && tl.b > laid.b - n * .3; };
  // Balken einer Welle als ein einziger Pfad: Tausende einzelne Rechtecke machten jedes Verschieben schwer
  const bars = (rows, cls) => { const by = new Map(); for (const [x, w, y, h_, c] of rows) by.set(c, (by.get(c) || "") + `M${x.toFixed(2)} ${y.toFixed(2)}h${w.toFixed(2)}v${h_.toFixed(2)}h-${w.toFixed(2)}z`); return [...by].map(([c, d]) => el("path", { d, class: cls + c })); };
  const load = async () => {
    const n = tl.b - tl.a, a = Math.max(0, tl.a - n), b = Math.min(v.dur, tl.b + n), my = ++no; let r;
    inflight = true; try { r = await get("lane", { a, b, n: Math.max(100, Math.round(500 * (b - a) / n)) }); } finally { if (my === no) inflight = false; }
    if (my !== no) return;
    // kräftig ist, was zu hören sein wird
    const N = r.ref.length, used = v.segs.filter(s => s.b > a && s.a < b), step = W / N, wide = step * .85; let at = 0;
    const src = [...Array(N)].map((_, i) => { const t = a + (i + .5) / N * (b - a); while (at < used.length - 1 && used[at].b <= t) at++; const s = used[at]; return s && s.a <= t && t < s.b ? s.src : undefined; }), rows = [];
    for (const [k, y, mid] of [["ref", "en", 38], ["adj", "de", 112]]) r[k].forEach((x, i) => { const s = src[i], up = s === y && k === "ref" ? Math.min(36, x * 33 * level(a + (i + .5) / N * (b - a))) : x * 33;
      rows.push([i * step, wide, mid - Math.max(.6, up), Math.max(1.2, up * 2), `w-${y}` + (s === y || y === "de" && s === "alt" ? "" : " off")]); });
    waves.replaceChildren(...bars(rows, ""));
    if (studio) resWave.replaceChildren(...n > 600 ? [] : bars(r.ref.map((x, i) => { const s = src[i], q = r.own?.[i] != null ? r.own[i] : s === "en" ? x : s === "de" || s === "alt" ? r.adj[i] : 0; return [i * step, wide, RH / 2 - Math.max(.4, q * 24), Math.max(.8, q * 48), "tl-loud"]; }), ""));
    laid = { a, b, n }; mark(); reel(my);
    if (short()) want();
  };
  // Neues holen, sobald der Vorrat knapp wird. Während eine Antwort unterwegs ist, wartet der nächste Wunsch: Sonst käme beim zügigen Schieben nie eine an
  const want = () => { if (!short() || inflight) return; attempt(load)(); };
  // Bilder beider Fassungen über und unter ihrem Ton, im selben Zeitmaß. Sie liegen auf einem festen Raster, damit beim Schieben dieselben wieder passen
  const strips = { ref: h("div", { className: "tl-pics", "aria-hidden": "true" }), adj: h("div", { className: "tl-pics", "aria-hidden": "true" }) };
  const reel = async my => {
    const n = Math.max(5, Math.min(18, Math.floor((svg.getBoundingClientRect().width || 900) / 104))), step = (tl.b - tl.a) / n, i0 = Math.floor(laid.a / step), i1 = Math.ceil(laid.b / step), sides = ["ref", "adj"].filter(k => v.frames[k]);
    const key = (side, i) => side + Math.round(Math.min(v.dur - .1, (i + .5) * step) * 5) / 5, cells = {}, all = [...Array(i1 - i0)].map((_, k) => i0 + k), put = (side, i, u) => cells[side][i - i0].replaceChildren(h("img", { src: u, alt: "" }));
    for (const side of sides) { cells[side] = all.map(() => h("span", {})); for (const i of all) { const u = shotCache.get(key(side, i))?.url; if (u) put(side, i, u); } strips[side].replaceChildren(h("div", {}, ...cells[side])); }
    pics = { a: i0 * step, b: i1 * step }; ride();
    const one = async (side, i) => { const k = key(side, i); let q = shotCache.get(k); if (q?.url) { if (my === no && !cells[side][i - i0].firstChild) put(side, i, q.url); return; } if (!q) { q = get("frame", { side, t: k.slice(3) }).then(b => URL.createObjectURL(b)); shotCache.set(k, q); const mine = q; q.then(u => { mine.url = u; }, () => { if (shotCache.get(k) === mine) shotCache.delete(k); }); } const u = await q.catch(() => null); if (u) q.url = u; if (my === no && u) put(side, i, u); };
    // erst was zu sehen ist, von der Mitte nach außen, dann der Vorrat daneben. Drei zugleich
    const mid = (tl.a + tl.b) / 2 / step - .5, todo = [...all].sort((x, y) => Math.abs(x - mid) - Math.abs(y - mid)).flatMap(i => sides.map(s => [s, i]));
    await Promise.all([0, 1, 2].map(async () => { while (todo.length && my === no && svg.isConnected) await one(...todo.shift()); }));
  };
  const view = (a, b) => {
    const n = Math.max(studio ? 1.5 : 4, Math.min(v.dur, b - a)), x = Math.max(0, Math.min(v.dur - n, a)), same = laid && Math.abs(laid.n / n - 1) <= .02;
    tl.a = x; tl.b = x + n; mark(); clearTimeout(wait); if (same) want(); else wait = setTimeout(want, 120);
  };
  const zoom = (f, t = tl.sel ? (tl.sel[0] + tl.sel[1]) / 2 : tl.at >= tl.a && tl.at <= tl.b ? tl.at : (tl.a + tl.b) / 2) => { const n = (tl.b - tl.a) * f; view(t - (t - tl.a) * f, t - (t - tl.a) * f + n); };
  const look = () => { shots.hidden = !film.hidden || !flow.hidden && !flow.paused; if (!flow.hidden && !flow.paused) return st.start(tl.at); flow.hidden = true; st.stop(); shots.hidden = false; shots.replaceChildren(...split() ? [shot("pair", tl.at, `${v.ref_name} und ${v.adj_name}`)] : [v.frames.ref ? shot("ref", tl.at, v.ref_name) : null, v.frames.adj && !(studio && v.frames.ref) ? shot("adj", tl.at, v.adj_name) : null].filter(Boolean)); if (studio) screenStill(shots.querySelector("img")); };
  let down = null;
  // Rechtsklick: Das Stück unter dem Zeiger, oder der gewählte Bereich, und was sich damit tun lässt
  let menu = null;
  const shut = () => { menu?.remove(); menu = null; };
  const offer = e => {
    e.preventDefault(); shut(); const t = T(e), s = pieceAt(v, t);
    if (!tl.sel || t < tl.sel[0] || t > tl.sel[1]) { tl.sel = [s.a, s.b]; tl.at = t; mark(); look(); }
    const src = pieceAt(v, (tl.sel[0] + tl.sel[1]) / 2).src, set = k => () => { shut(); act("edit", { a: tl.sel[0], b: tl.sel[1], what: "src", src: k, ...several() }, tl.sel[0]); };
    const item = (icon, name, fn, on) => h("button", { type: "button", role: "menuitem", disabled: !!on, onclick: fn }, ico(icon), h("span", {}, name), on ? h("small", {}, "läuft hier") : null);
    menu = h("div", { className: "tl-menu", role: "menu", "aria-label": "Dieses Stück" }, h("p", { className: "soft" }, `${clock(tl.sel[0], true)} bis ${clock(tl.sel[1], true)}`),
      item("speaker", `${v.adj_name} nehmen`, set("de"), src === "de" || src === "alt"), item("speaker", `${v.ref_name} nehmen`, set("en"), src === "en"), item("block", studio ? "Ton löschen" : "Stille", set("sil"), src === "sil"), ...studio ? gapWays(s).map(([name, , fn]) => item("link", `Lücke: ${name}`, () => { shut(); tl.sel = null; fn(); })) : [], h("hr", {}), studio ? item("copy", "Kopieren", () => { shut(); copyIt(); }) : null, studio && tl.copied ? item("paste", "Hier einfügen", () => { shut(); tl.at = t; pasteIt(false); }) : null, studio && tl.copied ? item("paste", "Hier dazumischen", () => { shut(); tl.at = t; pasteIt(true); }) : null, studio ? h("hr", {}) : null, studio && v.gone ? item("scissors", outNow() ? "Zurückholen" : "Herausschneiden, Bild und Ton", () => { shut(); cutOut(); }) : null,  studio ? item("scissors", "Hier teilen", () => { shut(); splitAt(Math.round(t * 1000) / 1000); }) : null,
      go ? item("play", "Ab hier abspielen", () => { shut(); tl.at = tl.sel[0]; mark(); go.click(); }) : null, item("sound", "Nur Ton anhören", () => { shut(); hear.click(); }),
      v.can_anchor ? item("clock", `Andere Stelle von ${v.adj_name} suchen`, attempt(() => { shut(); const [a, b] = tl.sel; return openAnchor(p, a, Math.min(b, a + 60)); })) : null);
    document.body.append(menu); const r = menu.getBoundingClientRect();
    menu.style.left = `${Math.max(8, Math.min(e.clientX, innerWidth - r.width - 8))}px`; menu.style.top = `${Math.max(8, Math.min(e.clientY, innerHeight - r.height - 8))}px`;
    const all = [...menu.querySelectorAll("button:not(:disabled)")]; all[0]?.focus();
    menu.addEventListener("keydown", k => { const i = all.indexOf(document.activeElement); if (k.key === "Escape") shut(); else if (k.key === "ArrowDown") all[(i + 1) % all.length].focus(); else if (k.key === "ArrowUp") all[(i - 1 + all.length) % all.length].focus(); else return; k.preventDefault(); });
    setTimeout(() => { addEventListener("pointerdown", function off(x) { if (!menu?.contains(x.target)) { shut(); removeEventListener("pointerdown", off, true); } }, true); addEventListener("scroll", shut, { once: true, capture: true }); });
  };
  for (const e of [svg, res, strips.ref, strips.adj]) e.addEventListener("contextmenu", offer);
  let pull = null, held = null;
  const dragTone = (e, t) => { pull = held(e); if (!ghost && Math.abs(X(t) - X(down)) > 3) lift(slipOf()); ghost?.move.setAttribute("transform", `translate(${X(tl.a + pull)} 0)`); const n = Math.abs(pull).toFixed(e.ctrlKey || e.metaKey ? 3 : 2).replace(".", ","); here.textContent = pull < 0 ? `Ton ${n} s früher` : `Ton ${n} s später`; };
  const onDub = e => { const r = svg.getBoundingClientRect(), y = (e.clientY - r.top) / r.height * 150, t = T(e), x = slipOf(); return y > 76 && y < 140 && x && t >= x.a && t <= x.b; };
  svg.addEventListener("pointerdown", e => { if (e.button) return; svg.setPointerCapture(e.pointerId); if (tool() !== "pick" && !draws) { down = null; toolDown(e); return; } down = T(e);
    if (studio && e.shiftKey && !slipOf() | (tl.sel && (down < tl.sel[0] || down > tl.sel[1]))) { const s = pieceAt(v, down); tl.sel = [s.a, s.b]; mark(); }
    if (studio && !draws && (e.shiftKey || onDub(e))) { if (slipOf()) { pull = 0; held = pace(e, 0); busy = true; } else here.textContent = `Hier läuft nicht ${v.adj_name}, da gibt es nichts zu verschieben`; } });
  svg.addEventListener("pointermove", e => { if (studio && toolMove(e)) return; if (down === null) { if (studio) svg.style.cursor = !draws && (e.shiftKey || onDub(e)) ? "ew-resize" : ""; return; } const t = T(e);
    if (pull !== null) return void dragTone(e, t);
    if (e.shiftKey && studio) return; if (Math.abs(X(t) - X(down)) > 6) { tl.sel = [Math.min(t, down), Math.max(t, down)]; mark(); } });
  svg.addEventListener("pointerup", e => { if (studio && toolUp()) return; if (down === null) return; const t = T(e), click = Math.abs(X(t) - X(down)) <= 6;
    if (pull !== null) { const by = pull, moved = !!ghost; pull = down = null; busy = false; if (moved && Math.abs(by) >= .001) return slip(by); if (moved || e.shiftKey) return mark(); down = t; }
    if (e.shiftKey && studio) { down = null; return; }
    if (click && draws) { const twice = e.timeStamp - tapped[0] < 450 && Math.abs(e.clientX - tapped[1]) < 6; tapped = twice ? [0, 0] : [e.timeStamp, e.clientX]; clearTimeout(tapped.wait); down = null; if (twice) return bendHere(e); tl.at = t; mark(); tapped.wait = setTimeout(look, 480); return; }
    tl.at = click ? t : tl.sel[0]; if (click) { const s = studio && pieceAt(v, t); tl.sel = s ? [s.a, s.b] : null; } down = null; if (studio && click) { const r = svg.getBoundingClientRect(); return hearing2((e.clientY - r.top) / r.height < .5 ? "ref" : "adj"); } mark(); look(); });
  svg.addEventListener("pointercancel", () => { down = pull = null; busy = false; mark(); });
  // Oben an der Zeitskala oder an den Bildern ziehen bewegt die Abspielstelle, wie in jedem Schnittprogramm. Das Bild läuft mit
  // Am linken und rechten Rand läuft die Zeitleiste mit, je weiter hinaus, desto schneller
  let scrub = null, peekAt = 0;
  const scrubTo = last => { const r = ticks.getBoundingClientRect(); tl.at = Math.max(tl.a, Math.min(tl.b, v.dur - .1, tl.a + (scrub.x - r.left) / r.width * (tl.b - tl.a))); const s = pieceAt(v, tl.at); tl.sel = [s.a, s.b]; mark();
    if (last || performance.now() - peekAt > 140) { peekAt = performance.now(); look(); } };
  const glide = () => { const now = performance.now(), dt = Math.min(.2, (now - scrub.t) / 1000), out = outside(scrub.x), n = tl.b - tl.a; scrub.t = now;
    if (!svg.isConnected) return clearInterval(scrub.run);
    if (!out || !scrub.moved) return;
    const a = Math.max(0, Math.min(v.dur - n, tl.a + speed(out) * n * dt)); if (a === tl.a) return;
    tl.a = a; tl.b = a + n; scrubTo(); want(); };
  if (studio) for (const box of [ticks, strips.ref]) {
    box.addEventListener("pointerdown", e => { if (e.button) return; e.preventDefault(); box.setPointerCapture(e.pointerId); busy = true; if (!flow.paused) flow.pause(); scrub = { x: e.clientX, from: e.clientX, moved: false, t: performance.now(), run: setInterval(glide, 33) }; scrubTo(); });
    box.addEventListener("pointermove", e => { if (!scrub) return; scrub.x = e.clientX; scrub.moved ||= Math.abs(e.clientX - scrub.from) > 5; scrubTo(); });
    for (const n of ["pointerup", "pointercancel"]) box.addEventListener(n, e => { if (!scrub) return; clearInterval(scrub.run); scrub.x = e.clientX || scrub.x; scrubTo(true); scrub = null; busy = false; view(tl.a, tl.b); });
  }
  // Werkzeuge: Was ein Klick oder Ziehen auf einem Stück tut
  const TOOLS = { pick: ["Auswahl", "pointer", "Stück wählen, Kanten ziehen, Fades an den oberen Ecken ziehen"], cut: ["Schere", "scissors", "Klick teilt das Stück an dieser Stelle"], glue: ["Kleben", "link", "Klick auf eine Grenze verbindet die zwei Stücke wieder"], slide: ["Verschieben", "slide", `Im Ergebnis ziehen verschiebt den ganzen Block, unten in der Spur nur seinen Ton. Mit ${CMD === "⌘" ? "⌘" : "Strg"} fein und ohne Einrasten`], fade: ["Fade", "fade", "In der linken Hälfte ziehen blendet ein, in der rechten aus"], stretch: ["Dehnen", "stretch", "Kante ziehen dehnt oder staucht das Stück, die Tonhöhe bleibt"], extend: ["Verlängern", "extend", "Über die Kante hinausziehen füllt mit Wiederholungen des Stücks"] };
  const tool = () => studio ? tl.tool || "pick" : "pick", toolBtns = Object.entries(TOOLS).map(([k, [name, sign, why]]) => { const b = h("button", { type: "button", title: why, onclick: () => setTool(k) }, ico(sign), h("span", {}, name)); b.dataset.tool = k; return b; }), toolSays = h("span", { className: "soft" });
  let goes = [], zoomKeys = null;
  const setTool = k => { tl.tool = k; aimOff(); const keys = ownKeys(); ears.forEach((b, i) => { b.dataset.key = keys[["earNew", "earRef", "earAdj", "was"][i]].toUpperCase(); }); again.dataset.key = keys.loop.toUpperCase(); zoomKeys?.(keys); bookmark.dataset.key = keys.note.toUpperCase(); if (studio) other.dataset.key = keys.wrong.toUpperCase(); goes.forEach((b, i) => { b.dataset.key = keys[i ? "next" : "prev"].toUpperCase(); }); for (const b of toolBtns) { const on = b.dataset.tool === k; b.setAttribute("aria-pressed", String(on)); b.dataset.key = keys["tool" + b.dataset.tool[0].toUpperCase() + b.dataset.tool.slice(1)].toUpperCase(); } toolSays.textContent = TOOLS[k][2]; for (const x of [res, svg]) x.dataset.tool = k; };
  // Alle Grenzen, die zu sehen sind: echte Schnitte und Teilungen, an denen noch nichts geändert ist
  const edgesOf = () => [...v.cuts.map(c => c.t), ...(v.splits || []).map(x => x.t)].sort((a, b) => a - b);
  const splitAt = t => act("edit", { what: "split", t });
  // Verbinden geht nur, wo dieselbe Aufnahme ohne Sprung weiterläuft
  const gluesOf = () => [...v.cuts.filter(c => c.glue).map(c => c.t), ...(v.splits || []).map(x => x.t)].sort((a, b) => a - b), nearest = (all, t) => { const n = all.length ? all.reduce((a, b) => Math.abs(b - t) < Math.abs(a - t) ? b : a) : null; return n !== null && Math.abs(X(n) - X(t)) <= 25 ? n : null; };
  const noGlue = t => { const c = v.cuts.find(c => c.t === nearest(edgesOf(), t)); return !c ? "Klick auf eine Grenze zwischen zwei Stücken" : c.left !== c.right ? "Hier wechselt die Quelle, verbinden geht nicht" : "Hier springt der Ton, verbinden geht nicht"; };
  const joinAt = t => { const n = nearest(gluesOf(), t); if (n === null) { here.textContent = noGlue(t); return; } act("edit", { what: "join", t: n }); };
  const fadeOf = (s, side) => (v.fades || []).find(f => f[1] === side && Math.abs(f[0] - (side === "in" ? s.a : s.b)) < .02)?.[2] || 0;
  // Verlauf eines Fades: glatt durch einen Zwischenpunkt [Anteil ab dem leisen Rand, Pegel dort]. Gerechnet wie dynamics.py bow, damit das Gezeichnete zu hören ist
  const bendOf = (s, side) => (v.fades || []).find(f => f[1] === side && Math.abs(f[0] - (side === "in" ? s.a : s.b)) < .02)?.[3] || null;
  const bow = (u, b) => { if (!b) return u; const [p, l] = b, h1 = p, h2 = 1 - p, d1 = l / h1, d2 = (1 - l) / h2, w1 = 2 * h2 + h1, w2 = h2 + 2 * h1, m = (w1 + w2) / (w1 / d1 + w2 / d2), end = (ha, hb, da, db) => Math.min(3 * da, Math.max(0, ((2 * ha + hb) * da - ha * db) / (ha + hb)));
    const f = (x, a, z, ma, mz, h) => (2 * x ** 3 - 3 * x ** 2 + 1) * a + (x ** 3 - 2 * x ** 2 + x) * h * ma + (3 * x ** 2 - 2 * x ** 3) * z + (x ** 3 - x ** 2) * h * mz; return Math.max(0, Math.min(1, u <= p ? f(u / h1, 0, l, end(h1, h2, d1, d2), m, h1) : f((u - p) / h2, l, 1, m, end(h2, h1, d2, d1), h2))); };
  const fadeSecs = (s, side, t) => Math.max(0, Math.min(s.b - s.a, side === "in" ? t - s.a : s.b - t));
  const fadeShape = (s, side, n, b = bendOf(s, side)) => { const e = side === "in" ? s.a : s.b, k = side === "in" ? n : -n, at = u => `${X(e + k * u)},${(RH * (1 - bow(u, b))).toFixed(1)}`; return `${X(e)},0 ${b ? Array.from({ length: 25 }, (_, i) => at(1 - i / 24)).join(" ") : `${at(1)} ${at(0)}`}`; };
  const fadeSay = (side, n) => { here.textContent = n < .02 ? (side === "in" ? "Nicht einblenden" : "Nicht ausblenden") : `${side === "in" ? "Einblenden" : "Ausblenden"} ${n.toFixed(2).replace(".", ",")} s`; };
  const setFade = (s, side, n, bend = bendOf(s, side)) => act("edit", { what: "fade", t: side === "in" ? s.a : s.b, side, secs: n < .02 ? 0 : n, bend }, side === "in" ? s.a : Math.max(s.a, s.b - Math.max(1, n)));
  // Zwischenpunkt: Auf der Linie ziehen formt sie, ein Doppelklick macht sie wieder gerade
  let curved = null; const bendGrip = (s, side, n) => { const b = curved?.b || bendOf(s, side) || [.5, .5], one = W / Math.max(300, res.getBoundingClientRect().width || 900), x = X(side === "in" ? s.a + n * b[0] : s.b - n * b[0]);
    const g = el("ellipse", { cx: x, cy: RH * (1 - b[1]), rx: 6 * one, ry: 6 * RH / Math.max(30, res.getBoundingClientRect().height || 60), class: "tl-bend" });
    g.addEventListener("pointerdown", e => { if (e.button) return; e.stopPropagation(); res.setPointerCapture(e.pointerId); curved = { s, side, n, b: bendOf(s, side), was: bendOf(s, side), t: Date.now() }; busy = true; aimOff(); mark(); });
    g.addEventListener("pointermove", e => { if (curved || busy) return; e.stopPropagation(); here.textContent = "Verlauf: ziehen formt ihn, Doppelklick macht ihn gerade"; }); return g; };
  const curveMove = e => { const k = curved, r = res.getBoundingClientRect(), t = T(e), u = Math.max(.05, Math.min(.95, (k.side === "in" ? t - k.s.a : k.s.b - t) / k.n)), l = Math.max(.02, Math.min(.98, 1 - (e.clientY - r.top) / r.height)); k.b = Math.abs(u - l) < .04 ? null : [u, l]; k.moved = true;
    here.textContent = k.b ? `Verlauf: hier ${dB(20 * Math.log10(l))}` : "Gerader Verlauf"; drawPieces(); };
  let bentAt = 0; const curveUp = () => { const { s, side, n, b, was, moved } = curved, twice = !moved && Date.now() - bentAt < 400; bentAt = moved ? 0 : Date.now(); curved = null; busy = false; if (twice && was) setFade(s, side, n, null); else if (moved && JSON.stringify(b) !== JSON.stringify(was)) setFade(s, side, n, b); else mark(); };
  let blend = null; const grips = el("g", {});
  const drawFades = () => { grips.replaceChildren(); for (const s of v.pieces) if (s.b > tl.a && s.a < tl.b) for (const side of ["in", "out"]) {
    const n = fadeOf(s, side), mine = tl.sel && Math.abs(tl.sel[0] - s.a) < .02 && Math.abs(tl.sel[1] - s.b) < .02, wide = X(s.b) - X(s.a) > 26; if (!n && !(mine && wide) || blend && blend.side === side && Math.abs(blend.s.a - s.a) < .02) continue;
    const now = curved && curved.side === side && Math.abs(curved.s.a - s.a) < .02; if (n) resOver.append(el("polygon", { points: now ? fadeShape(s, side, n, curved.b) : fadeShape(s, side, n), class: "tl-fade" })); if (n && mine && tool() === "pick" && (n / (tl.b - tl.a)) * (res.getBoundingClientRect().width || 900) > 34) grips.append(bendGrip(s, side, n)); if (!mine || !wide || tool() !== "pick") continue;
    // Griff an der oberen Ecke, wie in einem Tonstudio. Er liegt über der Schnittkante, darunter lässt sich die Kante weiter fassen.
    // Die Maus hält die ganze Zeile fest: Zeichnet sich inzwischen etwas neu, geht das Ziehen trotzdem weiter
    const w = 13 * W / Math.max(300, res.getBoundingClientRect().width || 900), grip = el("rect", { x: X(side === "in" ? s.a + n : s.b - n) - (side === "in" ? 0 : w), y: 0, width: w, height: 16, class: "tl-grip" });
    grip.addEventListener("pointerdown", e => { if (e.button) return; e.stopPropagation(); res.setPointerCapture(e.pointerId); blend = { s, side, n, was: n, shape: el("polygon", { class: "tl-fade", points: fadeShape(s, side, n) }) }; busy = true; aimOff(); mark(); fadeSay(side, n); });
    grip.addEventListener("pointermove", e => { if (blend || busy) return; e.stopPropagation(); here.textContent = side === "in" ? "Einblenden: nach rechts ziehen" : "Ausblenden: nach links ziehen"; }); grips.append(grip); } };
  // Klick und Ziehen mit einem Werkzeug. Rückgabe: true, wenn es sich darum kümmert
  // Vorschau unter dem Zeiger: wo die Schere schneidet, welche Grenze das Kleben trifft, welches Stück gemeint ist
  const aim = el("g", { class: "tool-aim" });
  const cutPoint = t => Math.abs(X(tl.at) - X(t)) < W * 8 / Math.max(300, res.getBoundingClientRect().width) ? tl.at : t;          // rastet an der Abspielstelle ein
  const aimSay = h("span", { className: "aim-say", hidden: true }), aimOff = () => { aim.replaceChildren(); aimSay.hidden = true; };
  const aimAt = e => { const k = tool(), t = T(e), s = pieceAt(v, t), line = (x, c) => el("line", { x1: X(x), x2: X(x), y1: 0, y2: RH, class: c }), box = (a, b) => el("rect", { x: X(Math.max(a, tl.a)), width: Math.max(1, X(Math.min(b, tl.b)) - X(Math.max(a, tl.a))), y: 0, height: RH, class: "aim-box" });
    if (blend || tug || carry || curved) return; if (k === "pick" || pull !== null || busy) return aimOff(); res.append(aim); const say = (x, t) => { aimSay.hidden = false; aimSay.textContent = t; aimSay.style.left = `${Math.max(4, Math.min(96, X(x) / W * 100))}%`; if (aimSay.parentNode !== res.parentElement) res.parentElement.append(aimSay); };
    if (k === "cut") { const x = cutPoint(t); aim.replaceChildren(line(x, "aim-back"), line(x, "aim-cut")); say(x, x === tl.at ? "An der Abspielstelle teilen" : `Teilen bei ${clock(x, true)}`); }
    else if (k === "glue") { const n = nearest(gluesOf(), t); aim.replaceChildren(...n !== null ? [line(n, "aim-glue")] : []); say(n ?? t, n !== null ? `Verbinden bei ${clock(n, true)}` : noGlue(t)); }
    else if (k === "stretch" || k === "extend") { const x = edgeNear(t); aim.replaceChildren(...x ? [box(x.s.a, x.s.b), line(x.c.t, "aim-glue")] : []); say(x ? x.c.t : t, x ? k === "stretch" ? "Kante ziehen dehnt dieses Stück" : "Kante hinausziehen verlängert dieses Stück" : "Näher an eine Kante gehen"); }
    else if (k === "slide") { aim.replaceChildren(...s.src === "de" ? [box(s.a, s.b)] : []); say(t, s.src === "de" ? e.currentTarget === res ? "Ziehen verschiebt diesen Block" : "Ziehen verschiebt nur den Ton im Block" : `Hier läuft nicht ${v.adj_name}, da gibt es nichts zu verschieben`); }
    else { const m = (s.a + s.b) / 2, first = t < m; aim.replaceChildren(first ? box(s.a, m) : box(m, s.b)); say(t, first ? "Ziehen blendet ein" : "Ziehen blendet aus"); } };
  for (const x of [res, svg]) { x.addEventListener("pointermove", aimAt); x.addEventListener("pointerleave", aimOff); }
  const toolDown = e => { const k = tool(), t = T(e), s = pieceAt(v, t); if (k === "pick") return false;
    aimOff(); if (k === "cut") { splitAt(Math.round(cutPoint(t) * 1000) / 1000); return true; } if (k === "glue") { joinAt(t); return true; }
    if (k === "stretch" || k === "extend") { const x = edgeNear(t); if (!x) return true; tl.sel = [x.s.a, x.s.b]; mark(); tug = { ...x, k, t: x.c.t, move: pace(e, x.c.t) }; busy = true; tugDraw(); return true; }
    const all = k === "slide" && e.currentTarget === res ? group() : null, many = all?.some(x => t >= x[0] && t < x[1]) ? all : null;
    if (!many) { tl.sel = [s.a, s.b]; tl.picks = null; mark(); }
    if (k === "slide" && e.currentTarget === res) { if (s.src !== "de") { here.textContent = `Hier läuft nicht ${v.adj_name}, da gibt es nichts zu verschieben`; return true; }
      carry = { s: many ? { a: many[0][0], b: many.at(-1)[1] } : s, many, by: 0, t, move: pace(e, 0) }; busy = true; carryDraw(); return true; }
    if (k === "slide") { if (slipOf()) { down = t; pull = 0; held = pace(e, 0); busy = true; } else here.textContent = `Hier läuft nicht ${v.adj_name}, da gibt es nichts zu verschieben`; return true; }
    const side = t < (s.a + s.b) / 2 ? "in" : "out"; blend = { s, side, n: fadeSecs(s, side, t), shape: el("polygon", { class: "tl-fade" }) }; busy = true; resOver.append(blend.shape); toolMove(e); return true; };
  // Block verschieben: Er rastet an Grenzen und an der Abspielstelle ein, mit Cmd oder Strg nicht
  let carry = null;
  const carryBy = e => { const { s, move } = carry; let by = Math.max(-s.a, Math.min(v.dur - s.b, move(e))); if (!e.ctrlKey && !e.metaKey) for (const all of [[0, v.dur, ...edgesOf()], flow.paused ? [tl.at] : []]) {          // Kanten zuerst: Neben der Abspielstelle bliebe sonst eine winzige Lücke
    let best = 9, snap = 0; for (const x of all) for (const y of [s.a, s.b]) { const far = Math.abs(X(x) - X(y + by)); if (x !== y && far < best) { best = far; snap = x - y; } } if (best < 9) return snap; } return by; };
  const carryDraw = () => { const { s, by } = carry, a = Math.max(tl.a, s.a + by), b = Math.min(tl.b, s.b + by); res.append(aim); const dx = X(tl.a + by) - X(tl.a), clip = el("clipPath", { id: "carry-clip" }), waves2 = el("g", { "clip-path": "url(#carry-clip)" }), moved = el("g", { transform: `translate(${dx} 0) ${resWave.getAttribute("transform") || ""}` });
    clip.append(el("rect", { x: X(a), width: Math.max(1, X(b) - X(a)), y: 0, height: RH })); moved.append(...[...resWave.children].map(r => r.cloneNode())); waves2.append(clip, moved);
    aim.replaceChildren(el("rect", { x: X(Math.max(tl.a, s.a)), width: Math.max(0, X(Math.min(tl.b, s.b)) - X(Math.max(tl.a, s.a))), y: 0, height: RH, class: "carry-gap" }), el("rect", { x: X(a), width: Math.max(1, X(b) - X(a)), y: 0, height: RH, class: "carry-box" }), waves2);
    aimSay.hidden = false; aimSay.textContent = by ? `${by > 0 ? "+" : "−"}${Math.abs(by).toFixed(2).replace(".", ",")} s, ab ${clock(s.a + by, true)}` : "Nach links oder rechts ziehen"; aimSay.style.left = `${Math.max(4, Math.min(96, X((a + b) / 2) / W * 100))}%`; if (aimSay.parentNode !== res.parentElement) res.parentElement.append(aimSay); };
  // Dehnen und Verlängern fassen die Kante des Stücks, über dem der Zeiger steht
  let tug = null;
  const edgeNear = t => { const all = v.cuts, c = all.length ? all.reduce((a, b) => Math.abs(b.t - t) < Math.abs(a.t - t) ? b : a) : null; if (!c || Math.abs(X(c.t) - X(t)) > 40) return null;
    const i = v.pieces.findIndex(x => Math.abs(x.a - c.t) < .05), left = t < c.t, s = v.pieces[left ? i - 1 : i]; return s && s.src !== "sil" ? { c, s, left } : null; };
  const tugSay = () => { const { k, s, c, left, t } = tug, was = s.b - s.a, now = left ? t - s.a : s.b - t, more = left ? t - c.t : c.t - t;
    return k === "stretch" ? now / was < .5 || now / was > 2 ? "Geht von der Hälfte bis zum Doppelten" : `${now >= was ? "Dehnen" : "Stauchen"} auf ${Math.round(now / was * 100)} %` : more > 0 ? `Um ${more.toFixed(1).replace(".", ",")} s verlängern` : "Über die Kante hinausziehen"; };
  const tugDraw = () => { const { k, s, c, left, t } = tug, [a, b] = k === "stretch" ? left ? [s.a, t] : [t, s.b] : left ? [c.t, Math.max(c.t, t)] : [Math.min(c.t, t), c.t], u = Math.max(tl.a, a), w = Math.min(tl.b, b); res.append(aim);
    aim.replaceChildren(el("rect", { x: X(u), width: Math.max(1, X(w) - X(u)), y: 0, height: RH, class: "aim-box" })); aimSay.hidden = false; aimSay.textContent = tugSay(); aimSay.style.left = `${Math.max(4, Math.min(96, X(t) / W * 100))}%`; if (aimSay.parentNode !== res.parentElement) res.parentElement.append(aimSay); };
  const toolMove = e => { if (curved) { curveMove(e); return true; } if (carry) { carry.by = carryBy(e); carryDraw(); return true; } if (tug) { tug.t = Math.max(0, Math.min(v.dur, tug.move(e))); tugDraw(); return true; } if (!blend) return false; blend.n = fadeSecs(blend.s, blend.side, T(e)); blend.shape.setAttribute("points", fadeShape(blend.s, blend.side, blend.n)); fadeSay(blend.side, blend.n); return true; };
  const toolUp = () => { if (curved) { curveUp(); return true; } if (carry) { const { s, by, many } = carry; carry = null; busy = false; aimOff(); if (Math.abs(by) >= .02) { const to = Math.round(by * 1000) / 1000; tl.picks = many ? many.map(([a, b]) => [a + to, b + to]) : null; tl.sel = many ? tl.picks.at(-1) : [s.a + by, s.b + by]; act("edit", { what: "move", ...many ? { at: many.map(([a, b]) => (a + b) / 2) } : { t: (s.a + s.b) / 2 }, by: to }, Math.max(0, s.a + by)); } else mark(); return true; } if (tug) { const { k, c, left, t } = tug; tug = null; busy = false; aimOff(); if (Math.abs(t - c.t) >= .05) act("edit", { what: k, t0: c.t, t: Math.round(t * 1000) / 1000, side: left ? "left" : "right" }, Math.min(c.t, t)); else mark(); return true; } if (!blend) return false; const { s, side, n, was } = blend; blend = null; busy = false; if (was !== undefined && Math.abs(n - was) < .01) mark(); else setFade(s, side, n); return true; };
  let pan = null; const wheel = e => svg.dispatchEvent(new WheelEvent("wheel", e));
  res.addEventListener("pointerdown", e => { if (e.button) return; const t = T(e); res.setPointerCapture(e.pointerId); if (toolDown(e)) return; const s = pieceAt(v, t);
    if (e.shiftKey) { tl.sel = [s.a, s.b]; mark(); if (slipOf()) { down = t; pull = 0; held = pace(e, 0); busy = true; } else here.textContent = `Hier läuft nicht ${v.adj_name}, da gibt es nichts zu verschieben`; return; }
    pan = { x: e.clientX, a: tl.a, b: tl.b, moved: false }; });
  res.addEventListener("pointermove", e => { if (toolMove(e)) return; here.textContent = clock(T(e), true);
    if (pull !== null) return void dragTone(e, T(e));
    if (!pan) { res.style.cursor = e.shiftKey ? "ew-resize" : ""; return; }
    const by = (e.clientX - pan.x) / res.getBoundingClientRect().width * (pan.b - pan.a); if (Math.abs(e.clientX - pan.x) > 4) pan.moved = true; if (pan.moved) { res.style.cursor = "grabbing"; view(pan.a - by, pan.b - by); } });
  res.addEventListener("pointerup", e => { if (toolUp()) return; if (pull !== null) { const by = pull, moved = !!ghost; pull = down = null; busy = false; if (moved && Math.abs(by) >= .001) return void slip(by); return mark(); }
    const click = pan && !pan.moved; pan = null; res.style.cursor = ""; if (!click) return; tl.clip = null; const t = T(e), s = pieceAt(v, t); tl.at = t; if (CMD === "⌘" ? e.metaKey : e.ctrlKey) pickMore(s); else { tl.picks = null; tl.sel = [s.a, s.b]; } hearing2("new"); });
  res.addEventListener("pointercancel", () => { pan = pull = down = blend = tug = carry = curved = null; busy = false; aimOff(); mark(); });
  res.addEventListener("wheel", e => { e.preventDefault(); wheel(e); }, { passive: false });
  // Im Editor vergrößert das Mausrad, wie in jedem Schnittprogramm. Seitlich oder mit Umschalt schiebt es den Ausschnitt
  svg.addEventListener("wheel", e => { if (!studio && !e.ctrlKey && !e.metaKey) return; e.preventDefault(); if (busy) return; const unit = e.deltaMode ? 30 : 1, side = e.shiftKey ? e.deltaY || e.deltaX : e.deltaX;
    if (e.shiftKey || Math.abs(e.deltaX) > Math.abs(e.deltaY)) { const by = side * unit / Math.max(300, svg.getBoundingClientRect().width) * (tl.b - tl.a); return view(tl.a + by, tl.b + by); }
    zoom(Math.exp(Math.max(-60, Math.min(60, e.deltaY * unit)) * (e.ctrlKey ? .012 : .004)), T(e)); }, { passive: false });
  // Der ganze Film als schmale Leiste: farbig, was läuft, Striche, wo etwas offen ist. Klicken und Ziehen führt sofort hin
  const map = el("svg", { viewBox: `0 0 ${W} 26`, preserveAspectRatio: "none", class: "tl tl-map", "aria-hidden": "true" }), mapped = el("g", {}), frame = el("rect", { y: 1, height: 24, class: "tl-window" }); let mapOf = null; map.append(mapped, frame);
  const drawMap = () => { const x = t => t / v.dur * W, key = v.no + "/" + rv.marks.join();
    if (mapOf !== v || mapped.dataset.key !== key) { mapOf = v; mapped.dataset.key = key; mapped.replaceChildren(...v.pieces.map(s => el("rect", { x: x(s.a), width: Math.max(.7, x(s.b) - x(s.a)), y: 7, height: 14, class: `p-${s.src}` })), ...questions(p).filter(q => !decision(p, q)).map(q => el("rect", { x: x(q.t) - 1, width: 2, y: 0, height: 6, class: "tl-ask" })), ...rv.marks.map(t => el("rect", { x: x(t) - 2, width: 4, y: 0, height: 26, class: "tl-ribbon" })), ...(v.gone || []).map(g => el("rect", { x: x(g[0]), width: Math.max(1.5, x(g[1]) - x(g[0])), y: 7, height: 14, class: "tl-gone" })), ...v.pieces.filter(s => s.own).map(s => el("rect", { x: x(s.a), width: Math.max(1.5, x(s.b) - x(s.a)), y: 22, height: 4, class: "tl-own" }))); }
    const n = Math.max(16, x(tl.b - tl.a)); frame.setAttribute("x", Math.min(W - n, x((tl.a + tl.b) / 2) - n / 2)); frame.setAttribute("width", n); };
  // Das helle Feld ist der Ausschnitt: anfassen und schieben wie einen Scrollbalken. Ein Klick daneben springt dorthin
  let slide = null; const mapT = e => { const r = map.getBoundingClientRect(); return (e.clientX - r.left) / r.width * v.dur; }, onFrame = e => { const r = frame.getBoundingClientRect(); return e.clientX >= r.left - 3 && e.clientX <= r.right + 3; };
  map.addEventListener("pointerdown", e => { if (e.button) return; map.setPointerCapture(e.pointerId); const n = Math.min(tl.b - tl.a, tl.b - tl.a > v.dur / 2 ? 120 : v.dur), on = onFrame(e) && n === tl.b - tl.a;
    slide = { off: on ? mapT(e) - tl.a : n / 2, n, x: e.clientX, on, moved: false }; if (!on) view(mapT(e) - n / 2, mapT(e) + n / 2); });
  map.addEventListener("pointermove", e => { if (!slide) { map.style.cursor = onFrame(e) ? "grab" : "pointer"; return; } if (Math.abs(e.clientX - slide.x) > 2) slide.moved = true; if (slide.moved) { map.style.cursor = "grabbing"; view(mapT(e) - slide.off, mapT(e) - slide.off + slide.n); } });
  map.addEventListener("pointerup", e => { if (!slide) return; const jump = !slide.moved && !slide.on; slide = null; map.style.cursor = ""; if (jump) { tl.at = Math.max(0, Math.min(v.dur, mapT(e))); tl.sel = null; mark(); look(); } });
  map.addEventListener("pointercancel", () => { slide = null; });
  // Direkt zu einer Zeit springen: Ist gerade der ganze Film zu sehen, wird dabei auf eine Minute vergrößert
  const goto = h("input", { type: "text", size: 9, placeholder: "0:19:33", "aria-label": "Gehe zu Zeit" });
  const jump = attempt(async () => {
    const t = parseClock(goto.value);
    if (!goto.value.trim() || Number.isNaN(t) || t < 0 || t > v.dur) throw new Error(`Gib eine Zeit im Film an, zum Beispiel 0:19:33. Er ist ${clock(v.dur)} lang.`);
    const n = Math.min(tl.b - tl.a, 60);
    tl.sel = null; tl.at = t; view(t - n / 2, t + n / 2); look();
  });
  goto.addEventListener("keydown", e => { if (e.key === "Enter") { e.preventDefault(); jump(); } });
  const typed = attempt(async () => {
    const a = parseClock(from.value), b = parseClock(to.value);
    if (!from.value || !to.value) return;
    if (Number.isNaN(a) || Number.isNaN(b) || b <= a || b > v.dur + 1) throw new Error("Gib den Bereich so an: 0:19:33,5 bis 0:19:36.");
    tl.sel = [a, Math.min(b, v.dur)]; tl.at = a;
    if (a < tl.a || b > tl.b) view(a - 5, b + 5);
    mark(); look();
  });
  from.addEventListener("change", typed); to.addEventListener("change", typed);
  const btn = (t, fn, label) => h("button", { type: "button", onclick: fn, ...label ? { "aria-label": label, title: label } : {} }, t);
  // Den Bereich ändern: andere Quelle, lauter, leiser
  const change = (label, what, told) => btn(label, () => act("edit", { a: tl.sel[0], b: tl.sel[1], ...what, ...several() }, tl.sel[0]), told);
  // Ganz aus dem Film nehmen, Bild und Ton. Geschnitten wird erst beim Schreiben, bis dahin springt nur das Abspielen darüber
  const outNow = () => tl.sel && goneAt((tl.sel[0] + tl.sel[1]) / 2);
  const cutOut = attempt(async more => {
    const back = more ? null : outNow(), q = back ? { what: "back", a: back[0], b: back[1] } : { what: "gone", a: tl.sel[0], b: tl.sel[1], ...several(), ...more }; if (!v.gone) return; outSaid.replaceChildren();
    if (!await edited(p, "edit", q) || back) return; const x = v.took; tl.picks = null; if (!x) return;
    if (x.short > .3) outSaid.replaceChildren(h("span", {}, `Endet ${x.short.toFixed(1).replace(".", ",")} s früher, bei ${clock(x.b, true)}: Nur an bestimmten Bildern geht es ohne Neukodieren weiter.`), " ",
      h("button", { type: "button", className: "quiet", onclick: attempt(async () => { await edited(p, "undo", {}); await cutOut({ ...q, after: 1 }); }) }, "Lieber etwas mehr wegschneiden"));
    else if (x.short < -.3) outSaid.textContent = `Es fehlen jetzt ${(-x.short).toFixed(1).replace(".", ",")} s mehr als gewählt, der Film geht bei ${clock(x.b, true)} weiter.`;
    if (!studio || !go || !auto.checked) return; tl.at = Math.max(0, x.a); mark(); film.pause(); film.hidden = shots.hidden = true; flow.hidden = false; until = Math.min(v.dur, x.b + 4); st.start(x.a > 1 ? Math.max(0, x.a - 3) : x.b);
  });
  // Löschen heißt hier: Der Ton dieses Stücks ist weg, das Bild und alles daneben bleiben, wo sie sind
  const hushIt = () => act("edit", { a: tl.sel[0], b: tl.sel[1], what: "src", src: "sil", ...several() }, tl.sel[0]);
  const hushBtn = btn("Ton löschen", hushIt, "Hier läuft dann nichts. Das Bild und die Stücke daneben bleiben, wo sie sind"); hushBtn.dataset.key = "Entf";
  const outBtn = btn("Herausschneiden", () => cutOut(), "Nimmt Bild und Ton ganz aus dem Film, zum Beispiel ein Intro oder Werbung"), outSaid = h("p", { className: "soft out-said", role: "status" });
  const acts = [change(v.ref_name, { what: "src", src: "en" }), change(v.adj_name, { what: "src", src: "de" }), change("Stille", { what: "src", src: "sil" }), change("−1 dB", { what: "gain", db: -1 }, "1 dB leiser"), change("+1 dB", { what: "gain", db: 1 }, "1 dB lauter"),
    change("−3 dB", { what: "gain", db: -3 }, "3 dB leiser"), change("+3 dB", { what: "gain", db: 3 }, "3 dB lauter")];
  // Original ohne Stimme: Das Modell dafür kommt erst auf den Rechner, wenn es jemand will
  const calm = btn(studio ? "ohne Stimme" : `${v.ref_name} ohne Stimme`, attempt(async e => { if (!await calmReady(v, e?.currentTarget)) return; act("edit", { a: tl.sel[0], b: tl.sel[1], what: "src", src: "calm", ...several() }, tl.sel[0]); }), `${v.ref_name} ohne Stimme: Musik und Geräusche bleiben, die Stimme verschwindet`);
  if (studio) [[acts[1], "de"], [acts[0], "en"], [acts[2], "sil"], [calm, "en"]].forEach(([b, k]) => { b.className = `src-${k}`; });
  const about = h("p", { role: "status" }), place = h("span", {});
  let empty = null, chosen = null;
  let guess; const guesses = () => { guess = v.pieces.filter(s => s.trust === "near").reduce((l, s) => { const n = l.at(-1); if (n && s.a - n.b < 1) n.b = s.b; else l.push({ a: s.a, b: s.b }); return l; }, []).filter(s => s.b - s.a >= 1); };
  guesses();
  const nextGuess = () => { const s = guess.find(s => s.a > tl.at + .01) || guess[0]; tl.sel = null; tl.at = s.a + .01; view(s.a - 10, Math.min(Math.max(s.b, s.a + 20), s.a + 90) + 10); look(); };
  // Im Editor genügt die Abspielstelle. Hat der Nutzer selbst einen Teil eines Stücks gewählt, gilt genau dieser
  const wrongHere = () => { const s = tl.sel && pieceAt(v, tl.at), own = s && tl.at >= tl.sel[0] - .01 && tl.at <= tl.sel[1] + .01 && (Math.abs(tl.sel[0] - s.a) > .05 || Math.abs(tl.sel[1] - s.b) > .05); return openSpot(p, tl.at, own && tl.sel[1] - tl.sel[0] <= 180 ? tl.sel : null); };
  const other = studio ? btn("Hier stimmt’s nicht", attempt(wrongHere), "Misst rund um die Abspielstelle neu und schlägt vor, wo der Ton hingehört") : btn(`Andere Stelle von ${v.adj_name} suchen`, attempt(() => { if (tl.sel[1] - tl.sel[0] > 60) throw new Error("Für die Suche reicht ein Satz: Wähle höchstens eine Minute."); return openAnchor(p, tl.sel[0], tl.sel[1]); }));
  other.hidden = !v.can_anchor;
  const film = h("video", { controls: true, playsInline: true, hidden: true, className: "pairplay" }), told = h("p", { className: "soft", role: "status" });
  // Splitscreen: links die Referenz, rechts die andere Fassung, als ein Bild. So bleiben beide immer gleichauf, auch im eigenen Fenster
  const canSplit = studio && v.frames.ref && v.frames.adj && canStream() && !v.pieces.some(s => s.src === "alt"), split = () => canSplit && localStorage.getItem("split") === "1";
  const splitAt2 = () => { splitBtn.setAttribute("aria-pressed", String(split())); splitNames.hidden = !split(); splitBtn.closest(".studio")?.classList.toggle("split", split()); };
  const splitBtn = h("button", { type: "button", "aria-label": "Splitscreen", title: "Splitscreen: beide Fassungen nebeneinander", onclick: () => { localStorage.setItem("split", split() ? "" : "1"); splitAt2(); film.pause(); film.hidden = true; if (!flow.hidden && !flow.paused) st.start(st.now() ?? tl.at); else look(); } }, ico("split"));
  const splitNames = h("div", { className: "splitnames" }, h("span", {}, v.ref_name), h("span", {}, v.adj_name)); splitAt2();
  const see = !canSplit && v.frames.ref && v.frames.adj ? watcher(v, film, told)(studio ? "Beide Bilder" : "Beide Bilder, 6 Sekunden", () => tl.at) : null;
  // Ab hier laufen lassen: großes Bild der Referenz mit der neuen Tonspur, die Linie auf der Zeitleiste läuft mit
  const flow = h("video", { controls: !studio, playsInline: true, hidden: true, className: "flow", onclick: () => { if (studio) go.click(); } }), st = streamer(flow, v.dur, t => { told.textContent = t; }, () => tl?.ear || "new", () => split() ? "&split=1" : "");
  // „Ergebnis“ klingt wie der fertige Film: Über Herausgeschnittenes springt das Abspielen hinweg, auch wenn man mitten darin beginnt. Wer es noch einmal hören will, stellt auf eine der beiden Fassungen oder wiederholt das Stück
  const skips = () => ["new", "old"].includes(tl.ear || "new") && !(round() && goneAt((tl.sel[0] + tl.sel[1]) / 2));
  let hopSoon = null; const started = st.start; st.start = t => { clearTimeout(hopSoon); hopSoon = null; const x = skips() && (v.gone || []).find(x => t > x[0] - .4 && t < x[1] - .05); if (!x) return started(t);
    if (x[1] >= v.dur - .5) { st.stop(); told.textContent = "Ab hier ist alles herausgeschnitten."; setTimeout(() => { if (flow.paused) told.textContent = ""; }, 3000); return look(); }
    if (until !== null) until = Math.max(until, x[1] + 4); tl.at = x[1]; mark(); return started(x[1]); };
  const hopOut = t => { if (!skips() || hopSoon) return; const x = (v.gone || []).find(x => t < x[1] - .3 && t > x[0] - .4); if (!x) return;
    hopSoon = setTimeout(() => { hopSoon = null; if (flow.paused) return; if (x[1] >= v.dur - .5) flow.pause(); else st.start(x[1]); }, Math.max(0, (x[0] - t) * 1000)); };
  // Nach jeder Änderung ist sie gleich zu hören: ab zwei Sekunden davor, sechs Sekunden lang
  let until = null; const auto = h("input", { type: "checkbox", checked: localStorage.getItem("editorplay") === "on", onchange: () => localStorage.setItem("editorplay", auto.checked ? "on" : "off") });
  const heard = t => { if (studio && go && !auto.checked) { mark(); if (flow.hidden || flow.paused) look(); return; } tl.at = Math.max(0, t); mark(); if (!studio || !go) return look(); film.pause(); film.hidden = shots.hidden = true; flow.hidden = false; until = Math.min(v.dur, t + 4); st.start(round()?.[0] ?? Math.max(0, t - 2)); };
  const ears = [["new", "Ergebnis", "So wird der Film klingen"], ["ref", v.ref_name, "Die ganze Spur, ohne Schnitte"], ["adj", v.adj_name, "Die ganze Spur, so gelegt wie hier"], ...studio ? [["old", "Vorher", "So klang es vor deiner letzten Änderung. Am schnellsten: die Taste gedrückt halten"]] : []].map(([k, name, why]) => { const b = btn(name, () => { tl.ear = k; earAt(); if (!flow.hidden && !flow.paused) st.start(st.now() ?? tl.at); else st.stop(); }, why); b.removeAttribute("aria-label"); b.dataset.ear = k; if (k === "old") b.disabled = !v.undo; return b; });
  // Links steht bei jeder Tonspur ihr Name. Ein Pfeil zeigt, welche zu hören ist, ein Klick schaltet um
  const laneOf = [["new", "Ergebnis", ""], ["ref", v.ref_name, "ganze Spur"], ["adj", v.adj_name, "ganze Spur"]].map(([k, name, more], i) => { const b = h("button", { type: "button", className: "lane-ear", title: "Diese Spur anhören", onclick: () => ears[i].click() }, h("span", {}, name, more ? h("small", {}, more) : null)); b.dataset.lane = k; return b; });
  const vu = studio ? vuMeter(flow) : null;
  const earAt = () => { if (vu && svg.dataset.ear !== (tl.ear || "new")) vu.reset(); for (const x of laneOf) { const on = x.dataset.lane === (tl.ear === "old" ? "new" : tl.ear || "new"); x.classList.toggle("heard", on); x.setAttribute("aria-pressed", String(on)); } const now = tl.ear || "new"; for (const b of ears) { b.setAttribute("aria-pressed", String(now === b.dataset.ear)); if (b.dataset.ear === "old") b.disabled = !v.undo; } svg.dataset.ear = now; };
  const hearing2 = k => { tl.ear = k; earAt(); mark(); look(); };          // Klick in eine Zeile: diese Spur hören, ab hier
  const go = v.frames.ref && canStream() ? h("button", { type: "button", className: "primary flow-go", title: "Leertaste", onclick: () => {
    until = null; if (!flow.hidden && !flow.paused) return flow.pause();
    if (player) player.pause(); film.pause(); film.hidden = true; shots.hidden = true;
    const same = !flow.hidden && Math.abs((st.now() ?? -9) - tl.at) < 1; flow.hidden = false;
    if (round()) return st.start(round()[0]);
    if (same) flow.play(); else st.start(tl.at); } }, "Ab hier abspielen") : null;
  // Schleife um das gewählte Stück, mit etwas Anlauf. Lange Stücke laufen nur bis zur zwanzigsten Sekunde
  const again = h("button", { type: "button", "aria-pressed": "false", "aria-label": "Schleife", title: "Schleife: das gewählte Stück immer wieder abspielen", onclick: () => { const on = again.getAttribute("aria-pressed") !== "true"; again.setAttribute("aria-pressed", String(on)); if (go && (on || !flow.paused)) { flow.pause(); if (on) go.click(); } } }, ico("repeat"));
  const round = () => again.getAttribute("aria-pressed") === "true" && tl.sel ? [Math.max(0, tl.sel[0] - 1), Math.min(v.dur, tl.sel[1] + 1, tl.sel[0] + 20)] : null;
  flow.addEventListener("play", () => { go.textContent = "Anhalten"; const x = document.querySelector(".spotvid"); if (x) { x.pause(); x.hidden = true; } }); flow.addEventListener("pause", () => { go.textContent = "Ab hier abspielen"; });
  flow.addEventListener("timeupdate", () => { const t = st.now(); if (t === null || flow.paused || down !== null) return; if (!flow.isConnected) { flow.pause(); return st.stop(); }
    hopOut(t); const lap = round(); if (lap) { if (t < lap[0] - .5 || t > lap[1] + 1.5) return void st.start(lap[0]); if (t >= lap[1]) { const back = st.now() - lap[0]; flow.currentTime = Math.max(0, flow.currentTime - back); return; } }
    if (until !== null && t >= until && !lap) { until = null; if (tour) return void tourGo(1); flow.pause(); }
    tl.at = Math.min(v.dur, t); if (busy) return; if (tl.at > tl.b - (tl.b - tl.a) * .05 && tl.b < v.dur) view(tl.at - (tl.b - tl.a) * .1, tl.at + (tl.b - tl.a) * .9); else mark(); });
  // Oben die Zeitleiste mit ihrer Navigation, darunter links anhören, rechts ändern. Rechts steht nur, was gerade möglich ist
  const markHere = () => rv.marks.some(t => Math.abs(t - tl.at) < .5), bookmark = btn(studio ? "" : "Lesezeichen setzen", () => { if (markHere()) rv.marks = rv.marks.filter(t => Math.abs(t - tl.at) >= .5); else rv.marks.push(tl.at); rv.marks.sort((a, b) => a - b); keepRv(p); const room = studio && document.querySelector("#attention .studio"); if (!room) return drawAttention(p, true); mark(); besideRoom(p, room); });
  const whole = btn("Ganzes Stück wählen", () => { const s = pieceAt(v, tl.at); if (s) { tl.sel = [s.a, s.b]; mark(); } }), drop = btn("Auswahl aufheben", () => { tl.sel = null; mark(); });
  drop.className = "quiet"; bookmark.className = studio ? "ribbon" : "quiet"; if (studio) bookmark.append(ico("ribbon"));
  empty = h("div", { className: "bench-empty" }, h("p", {}, "Zieh auf der Zeitleiste einen Bereich auf, oder klick mit der rechten Maustaste auf ein Stück."), h("div", { className: "row" }, whole, guess.length ? btn(`Nächste ungemessene Stelle (${guess.length})`, nextGuess) : null));
  // Lautstärke als Regler, in der Mitte unverändert. Der Wert daneben lässt sich auch eintippen
  const volume = h("input", { type: "range", min: -15, max: 15, step: .5, value: 0, className: "volume", "aria-label": "Lautstärke", title: "Links leiser, rechts lauter. Doppelklick stellt auf 0 dB", oninput: () => { gainIn.value = dB(+volume.value); }, onchange: () => setGain(+volume.value), ondblclick: () => setGain(0) });
  const setGain = n => { const db = Math.max(-24, Math.min(24, n - gainNow())); if (Math.abs(db) >= .05) act("edit", { a: tl.sel[0], b: tl.sel[1], what: "gain", db, ...several() }, tl.sel[0]); };
  const line = () => h("hr", {}), uses = h("div", { className: "seg", role: "group", "aria-label": "Hier läuft" }, ...studio ? [acts[1], acts[0], acts[2]] : acts.slice(0, 3), v.editable ? calm : null);
  chosen = studio ? h("div", { className: "bench-form" }, h("span", {}, "Verwenden"), uses, ...v.can_anchor ? [h("span", {}, "Zuordnen"), h("div", { className: "row" }, other)] : [], ...v.gone ? [h("span", {}, "Entfernen"), h("div", { className: "row outrow" }, hushBtn, outBtn, outSaid)] : [], line(),
    h("span", {}, "Lautstärke"), h("div", { className: "volrow" }, volume))
    : h("div", { className: "bench-form" }, h("span", {}, "Bereich"), h("div", { className: "row" }, from, "bis", to), h("span", {}, "Hier läuft"), uses, h("span", {}, "Lautstärke"), h("div", { className: "seg", role: "group", "aria-label": "Lautstärke" }, acts[5], acts[3], acts[4], acts[6]), v.can_anchor ? h("span", {}, "Satz falsch?") : null, h("div", { className: "row" }, other, drop));
  const hear = h("button", { type: "button", onclick: attempt(e => listen(tl.at, e.currentTarget)) }, "Nur Ton");
  const key = (cls, text) => h("li", {}, h("i", { className: cls }), text);
  // Von Stelle zu Stelle: was offen ist, dazu die Lesezeichen
  let stay = null;
  const stops = () => questions(p).map(q => q.t).sort((a, b) => a - b).filter((t, i, all) => !i || t - all[i - 1] > .3), near = done => { const all = questions(p).filter(q => !!decision(p, q) === done), from = tl.sel?.[0];
    // Die nächstgelegene: Zwei Stellen können eine Sekunde auseinander liegen. Beim Anhören läuft der Zeiger weiter, die Frage bleibt dann stehen, bis man ein anderes Stück wählt
    const q = all.filter(q => tl.at >= q.a - 1 && tl.at <= q.b + 1).sort((x, y) => Math.abs(x.t - tl.at) - Math.abs(y.t - tl.at))[0] || (stay && stay.from === from ? all.find(q => q.key === stay.key && tl.at >= q.a - 5 && tl.at <= q.b + 6) : null);
    if (q) stay = { key: q.key, from }; return q; }, openAt = () => near(false);
  const step = by => { tl.clip = null; const all = stops(), t = by > 0 ? all.find(t => t > tl.at + .3) : all.reverse().find(t => t < tl.at - .3); if (t === undefined) { told.textContent = by > 0 ? "Danach kommt keine Stelle mehr." : "Davor gibt es keine Stelle."; setTimeout(() => { if (told.textContent) told.textContent = ""; }, 2500); return; }
    jumpTo(t); };
  const jumpTo = t => { const s = pieceAt(v, t), n = Math.min(60, Math.max(20, tl.b - tl.a)); told.textContent = ""; tl.at = t; tl.sel = [s.a, s.b]; view(t - n / 2, t + n / 2); mark(); look(); };
  // Nach „Passt so“: Ist am selben Ort noch etwas offen, bleibt es hier. Sonst mit „Wichtiges zuerst“ zur wichtigsten offenen Stelle, sonst zur nächsten offenen. Nach der letzten geht es vorn weiter
  const onward = () => { if (openAt()) return mark(); const all = questions(p), n = upcoming(p, all, all.findLastIndex(q => q.t <= tl.at + .3)); if (n < 0) told.textContent = "Alle Stellen sind erledigt. „Film erstellen“ schreibt den Film."; else jumpTo(all[n].t); };
  // Links weniger, rechts mehr, in der Mitte der Wert zum Eintippen. Die Pfeiltasten hoch und runter ändern ihn um einen kleinen Schritt
  const slips = [[-.1, "−0,1 s"], [-1 / fps, "−1 Bild"], [1 / fps, "+1 Bild"], [.1, "+0,1 s"]].map(([by, t]) => btn(t, () => slip(by), by < 0 ? "Ton früher" : "Ton später"));
  const asNumber = x => { const t = x.trim().replace("−", "-").replace(",", "."), n = parseFloat(t); return /^[+-]?\d*\.?\d+\s*(s|db)?$/i.test(t) && Number.isFinite(n) ? n : null; };
  const valueIn = (name, told, set, nudge) => { const i = h("input", { type: "text", inputMode: "decimal", size: 6, "aria-label": name, title: told, onfocus: () => i.select(), onchange: () => { const n = asNumber(i.value); i.toggleAttribute("aria-invalid", n === null); if (n !== null) set(n); } });
    i.addEventListener("keydown", e => { if (e.key === "Enter") setTimeout(() => { if (!i.hasAttribute("aria-invalid")) i.blur(); }); if (e.key === "Escape") { i.removeAttribute("aria-invalid"); i.blur(); mark(); } const d = { ArrowUp: 1, ArrowDown: -1 }[e.key]; if (d) { e.preventDefault(); nudge(d); } }); return i; };
  const gainNow = () => pieceAt(v, (tl.sel[0] + tl.sel[1]) / 2).gain || 0;
  const gainIn = valueIn("Lautstärke in Dezibel", "Wert eintippen, 0 ist unverändert", n => { const db = Math.max(-24, Math.min(24, n)) - gainNow(); if (Math.abs(db) >= .05) act("edit", { a: tl.sel[0], b: tl.sel[1], what: "gain", db: Math.max(-24, Math.min(24, db)) }, tl.sel[0]); }, d => (d > 0 ? acts[4] : acts[3]).click());
  const slipIn = valueIn("Ton verschieben in Sekunden", "Um so viele Sekunden verschieben: 0,25 später, −0,25 früher", n => { slipIn.value = ""; if (n) slip(n); }, d => slip(d / fps)); slipIn.placeholder = "um … s"; if (studio) volume.after(gainIn);
  const fadeInput = (side, name) => h("input", { type: "text", inputMode: "decimal", size: 4, placeholder: "0", "aria-label": name, onchange: e => { const n = parseFloat(e.target.value.replace(",", ".") || "0"); if (!(n >= 0)) return; const s = pieceAt(v, (tl.sel[0] + tl.sel[1]) / 2); setFade(s, side, Math.min(n, s.b - s.a)); } }), fadeIn = fadeInput("in", "Einblenden in Sekunden"), fadeOut = fadeInput("out", "Ausblenden in Sekunden");
  const choices = h("div", { className: "choices" }), asked = h("section", { className: "ask-card", "aria-label": "Offene Frage" });
  // Zu jedem Befund, was er bedeutet. Bei der Lautstärke sagt die Messung auch, welche Seite lauter ist
  const meaning = (text, q, c) => /^Die Lautstärke springt/.test(text) && c?.jump ? [text, c.jump > 0 ? "Ab hier ist der Ton lauter als davor, im Original nicht." : "Ab hier ist der Ton leiser als davor, im Original nicht."] : easy(v, text, q.text || "");
  // Übergang anhören: drei Sekunden davor bis drei danach
  const hearCut = (a, b = a) => { if (!go) return listen(a); film.pause(); film.hidden = shots.hidden = true; flow.hidden = false; until = Math.min(v.dur, b + 3, a + 30); st.start(Math.max(0, a - 3)); };
  // Angeglichen wird das kürzere der beiden Stücke, das längere gibt den Ton an
  const evenOut = c => { const i = v.pieces.findIndex(s => Math.abs(s.a - c.t) < .05), L = v.pieces[i - 1], R = v.pieces[i]; if (!L || !R || !c.jump || Math.abs(c.jump) > 20 || L.src === "sil" || R.src === "sil") return null;
    const x = R.b - R.a <= L.b - L.a ? R : L, db = Math.round((x === R ? -c.jump : c.jump) * 2) / 2, n = String(Math.abs(db)).replace(".", ",");
    return btn(x === R ? db < 0 ? `Danach ${n} dB leiser` : `Danach ${n} dB lauter` : db < 0 ? `Davor ${n} dB leiser` : `Davor ${n} dB lauter`, () => act("edit", { a: x.a, b: x.b, what: "gain", db }, c.t), "Gleicht das kürzere der beiden Stücke an. Rückgängig nimmt es zurück"); };
  // Was dort laufen soll, als eine Leiste in den Farben der Zeitleiste
  const fillChoices = q => { const now = srcAt(v, q.t), kind = { en: "en", base: "de" }, name = { en: v.ref_name, base: v.adj_name };
    const one = (label, cls, on, tip, fn) => h("button", { type: "button", className: cls ? `src-${cls}` : "", "aria-pressed": String(on), title: tip, onclick: attempt(fn) }, label), opts = [...q.check?.opts || []].sort((x, y) => (y.key === "base") - (x.key === "base"));          // Reihenfolge wie bei „Verwenden“
    choices.className = `seg pick3${opts.some(o => !kind[o.key]) ? " long" : ""}`;
    choices.replaceChildren(...opts.length > 1 ? opts.map(o => one(name[o.key] || o.label, kind[o.key], kind[o.key] ? now === kind[o.key] && (o.key !== "base" || q.check.choice === "base") : o.key === q.check.choice, `${o.label}${o.key === q.check.default ? ". Vorschlag von DubSplice" : ""}`, async () => {
      if (o.key !== q.check.choice) p.view = await post("choose", { check: q.check.id, key: o.key }); const want = kind[o.key];
      if (want && v.editable && srcAt(p.view, q.t) !== want) p.view = await post("edit", { a: q.a, b: q.b, what: "src", src: want }); decide(p, q, "check"); })) : [],
      ...q.check && v.editable ? [one("Stille", "sil", now === "sil", "Hier läuft gar kein Ton", async () => { p.view = await post("edit", { a: q.a, b: q.b, what: "src", src: "sil" }); decide(p, q, "sil", { a: q.a, b: q.b }); })] : []); };
  // Dialog zu früh oder zu spät: das Stück um den gemessenen Wert verschieben. Rückgängig öffnet die Stelle wieder
  const lateFix = q => { const m = /^Dialog \(.+\) vermutlich um ([\d,]+) s zu (spät|früh)/.exec(q.title), s = pieceAt(v, q.t); if (!m || !v.editable || s.src !== "de" || s.own) return null; const by = +m[1].replace(",", ".") * (m[2] === "spät" ? -1 : 1);
    return btn(by < 0 ? `${m[1]} s früher` : `${m[1]} s später`, () => { rv.said.set(q.key, { kind: "moved", t: q.t, title: q.title, was: s.d }); keepRv(p); act("edit", { what: "slip", a: s.a, b: s.b, by }, q.t); }, `Verschiebt das ganze Stück, ${(s.b - s.a).toFixed(1).replace(".", ",")} s lang. Rückgängig nimmt es zurück`); };
  const drawAsk = q => { const c = v.cuts.find(c => Math.abs(c.t - q.t) < .05), found = q.check ? [q.title] : q.title.split(". "), loud = found.some(t => /^Die Lautstärke springt/.test(t));
    const quiet = (icon, name, tip, fn) => h("button", { type: "button", className: "quiet", title: tip, onclick: fn }, icon ? ico(icon) : null, name), more = [q.fix?.db && v.editable ? btn(q.fix.db > 0 ? `Bis ${clock(q.fix.b)} ${q.fix.db} dB lauter` : `Bis ${clock(q.fix.b)} ${-q.fix.db} dB leiser`, () => { rv.said.set(q.key, { kind: "level", t: q.t, title: q.title }); keepRv(p); act("edit", { what: "gain", a: q.fix.a, b: q.fix.b, db: q.fix.db }, q.t); }, "So weit reicht die auffällige Stelle. Rückgängig nimmt es zurück") : null, q.fix && !q.fix.db && v.editable ? btn("Wiederholung weglassen", attempt(async () => { p.view = await post("edit", { a: q.fix.a, b: q.fix.b, what: "src", src: "en" }); decide(p, q, "en", { a: q.fix.a, b: q.fix.b, was: "de", skip: true }); }), q.fix.still ? "Im Original spricht dort niemand" : `Dort läuft ${v.ref_name}`) : null, loud && c ? evenOut(c) : null, lateFix(q), !q.check && v.editable && v.can_anchor && /^Im Original wird hier gesprochen/.test(q.title) && srcAt(v, q.t) !== "en" ? btn(`Hier ${v.ref_name} nehmen`, attempt(async () => { await repeatAt(p, q, { key: "en" }); keepRv(p); drawAttention(p, true); }), "Nur für diesen Satz. Rückgängig nimmt es zurück") : null].filter(Boolean);
    asked.replaceChildren(...[...found.map(t => h("div", { className: "ask-find", title: t }, h("strong", {}, noMs(meaning(t, q, c)[0])), meaning(t, q, c)[1] ? h("p", {}, noMs(meaning(t, q, c)[1])) : null)), choices.childElementCount ? choices : null, more.length ? h("div", { className: "ask-more" }, ...more) : null, asBefore(p, q, questions(p)),
      h("div", { className: "ask-acts" }, c ? quiet("play", "Anhören", "Den Übergang: drei Sekunden davor bis drei danach", () => hearCut(c.t)) : quiet("play", "Anhören", "Die Stelle: drei Sekunden davor bis drei danach", () => hearCut(q.a, q.b)), sameOk(p, q), h("button", { type: "button", className: "primary", title: "So lassen und weiter zur nächsten Stelle", onclick: () => { const q = openAt(); if (q) decide(p, q, "ok"); onward(); } }, "Passt so"))].filter(Boolean)); };
  // Schon beantwortet: Was wurde gesagt, und der Weg zurück
  const drawTold = q => asked.replaceChildren(h("div", { className: "ask-find" }, h("strong", {}, q.title.split(". ").map(t => noMs(easy(v, t, q.text || "")[0])).join(", ")), h("p", {}, h("span", {}, "Erledigt:"), " ", h("span", {}, decision(p, q)))),
    h("div", { className: "ask-acts" }, h("button", { type: "button", className: "quiet", onclick: () => hearCut(q.a, q.b) }, ico("play"), "Anhören"), q.w === undefined ? null : h("button", { type: "button", className: "quiet", title: "Die Stelle ist wieder offen. Änderungen am Ton nimmst du mit „Rückgängig“ zurück", onclick: () => { rv.said.delete(q.key); keepRv(p); drawAttention(p, true); } }, "Wieder öffnen")));
  // Reicht die Höhe nicht, geht die Frage den Anzeigen vor: erst weichen sie, dann wird der Block flach, zuletzt fällt er weg. Sonst stünden nur noch die Knöpfe da
  const snug = () => { const box = asked.closest(".inspect"); if (!box) return; box.classList.remove("snug", "tight", "flat"); if (asked.hidden || asked.classList.contains("told")) return; for (const k of ["snug", "tight", "flat"]) if (box.scrollHeight > box.clientHeight + 2) box.classList.add(k); };
  // Notiz zur Stelle, an der man gerade steht
  const memo = h("div", {}), memoAt = () => { if (!memo.contains(document.activeElement)) memo.replaceChildren(placeNote(p, () => tl.at)); };
  // Alles Wichtige zum gewählten Stück, wie es früher rechts stand
  const facts = h("div", { className: "piece-card" }), whichOne = h("span", { className: "soft" });
  const gauge = (value, name, bar, title) => h("div", { className: "gauge3", title: title || "" }, h("span", {}, name), h("strong", {}, value), bar);
  // Balken aus der Mitte: links leiser oder früher, rechts lauter oder später
  const offCentre = (x, most) => { const n = Math.min(50, Math.abs(x) / most * 50), i = h("i", { className: "centre" }, h("b", { style: `left:${x < 0 ? 50 - n : 50}%;width:${n}%` })); return i; };
  // Die Wellenform des Stücks, je Stück einmal geholt
  const shapes = new Map(), shapeOf = s => { const k = [s.a, s.b, s.src, s.d].join(); if (s.src === "sil" || s.b - s.a < .5) return null; if (shapes.has(k)) return shapes.get(k);
    shapes.set(k, null); if (shapes.size > 60) shapes.delete(shapes.keys().next().value);
    get("lane", { a: s.a, b: s.b }).then(r => { const x = r[s.src === "en" ? "ref" : "adj"], n = 100, one = x.length / n; shapes.set(k, [...Array(n)].map((_, i) => { const y = Math.max(.6, Math.max(...x.slice(Math.floor(i * one), Math.ceil((i + 1) * one))) * 19); return `M${i * 2 + .3} ${20 - y}h1.4v${2 * y}h-1.4z`; }).join("")); if (facts.isConnected) drawFacts2(); }).catch(() => {});
    return null; };
  // Wo sich Ton und Bild widersprechen, entscheidet der Mensch: In einer der beiden Dateien laufen sie dort nicht zusammen
  // Eine Lücke schließt, wer den Nachbarn hineinzieht. Mit der Maus an der Kante, oder so mit einem Klick
  const gapWays = s => { if (s.src !== "sil") return []; const i = v.pieces.indexOf(s), cut = t => v.cuts.find(c => Math.abs(c.t - t) < .02), L = v.pieces[i - 1], R = v.pieces[i + 1], a = cut(s.a), b = cut(s.b), on = x => x && (x.src === "de" || x.src === "en");
    return [on(L) && a ? ["Davor verlängern", "Das Stück davor läuft weiter, bis die Lücke zu ist", () => act("move", { cut: a.i, at: a.t, t: s.b }, s.a)] : null, on(R) && b ? ["Danach früher beginnen", "Das Stück danach beginnt schon am Anfang der Lücke", () => act("move", { cut: b.i, at: b.t, t: s.a }, s.a)] : null].filter(Boolean); };
  const gapBox = s => { const ways = gapWays(s); return ways.length ? h("div", { className: "apart" }, h("strong", {}, "Lücke schließen"), h("div", { className: "row" }, ...ways.map(([name, title, fn]) => h("button", { type: "button", title, onclick: () => { tl.sel = null; fn(); } }, name)))) : null; };
  const apartAt = s => s.src === "de" ? (v.apart || []).find(x => { const m = (s.a + s.b) / 2; return x.a <= m && m < x.b; }) : null;
  const apartBox = pieces => { const all = pieces.map(s => [s, apartAt(s)]).filter(x => x[1]); if (!all.length) return null;
    const on = k => all.every(([s, x]) => Math.abs(s.d - x[k]) < .02), one = all[0][1], far = Math.abs(one.picture - one.sound).toFixed(2).replace(".", ","), spans = all.map(([s]) => [s.a, s.b]);
    const pick = (k, name, title) => h("button", { type: "button", "aria-pressed": String(on(k)), title, onclick: () => { if (!on(k)) act("edit", { what: "follow", to: k, spans }, tl.at); } }, name);
    return h("div", { className: "apart", title: "In einer der beiden Dateien laufen Bild und Ton hier nicht zusammen. Welche recht hat, sieht man nur: Achte auf Lippen und Schläge" },
      h("strong", {}, all.length > 1 ? `Ton und Bild widersprechen sich in ${all.length} Blöcken` : `Ton und Bild widersprechen sich um ${far} s`), all.length === 1 && !one.heard ? h("span", { className: "soft" }, "Am Ton ist hier wenig zu messen") : null,
      h("div", { className: "seg", role: "group", "aria-label": "Wonach richten?" }, pick("sound", "Nach dem Ton", `Liegt genau auf den Geräuschen von ${v.ref_name}`), pick("picture", "Nach dem Bild", `Liegt zum Bild wie in der Datei mit ${v.adj_name}`)), all.length === 1 && v.frames.ref && v.frames.adj ? h("button", { type: "button", className: "quiet", title: "Sucht einen deutlichen Schlag und zeigt die Bilder beider Dateien um genau diesen Moment", onclick: () => strikeBox(all[0][0]) }, "Wer hat recht? Ansehen") : null); };
  // Ein Schlag, zwei Bildstreifen: Wo er beim markierten Bild zu sehen ist, passen Bild und Ton dieser Datei zusammen
  const strikeBox = s => { let n = 0; const rows = h("div", { className: "strike" }), said = h("p", { className: "soft", role: "status" }), next = btn("Anderer Schlag", () => { n++; show(); }), url = [];
    const choose = (to, text) => h("button", { type: "button", onclick: () => { box.close(); act("edit", { what: "follow", to, spans: [[s.a, s.b]] }, tl.at); } }, text);
    const box = h("dialog", { className: "send" }, h("div", { className: "row" }, h("h2", {}, "Wo ist der Schlag zu sehen?"), h("button", { type: "button", className: "quiet", onclick: () => box.close() }, "Schließen")),
      h("p", {}, "Beim umrandeten Bild ist das Geräusch zu hören. In welcher Reihe passt es dazu?"), rows, said, h("div", { className: "row" }, next));
    const show = async () => { next.disabled = true; said.textContent = "wird geladen …"; try { const r = await get("strike", { t: (s.a + s.b) / 2, n });
      const line = (name, b64, to, text) => { const u = URL.createObjectURL(new Blob([Uint8Array.from(atob(b64), c => c.charCodeAt(0))], { type: "image/jpeg" })); url.push(u); return h("section", {}, h("div", { className: "row" }, h("strong", {}, name), choose(to, text)), h("div", { className: "hitrow" }, h("img", { src: u, alt: "" }), h("i", { style: `left:${(r.frames - 1) / 2 / r.frames * 100}%;width:${100 / r.frames}%` }))); };
      rows.replaceChildren(line(`Film (${v.ref_name})`, r.ref, "sound", "Hier passt es: nach dem Ton"), line(`Andere Fassung (${v.adj_name})`, r.adj, "picture", "Hier passt es: nach dem Bild")); said.textContent = `Bei ${clock(r.t, true)}, ein Bild je ${String(r.step).replace(".", ",")} s. Ist es in keiner Reihe klar, sieh dir einen anderen Schlag an.`; next.disabled = r.n < 2; } catch (e) { said.textContent = e.message; } };
    box.addEventListener("close", () => { url.forEach(URL.revokeObjectURL); box.remove(); }); box.classList.add("wide"); document.body.append(box); box.showModal(); show(); };
  const tone = x => x ? `t-${x.src === "alt" ? "de" : x.src}${x.own && x.src !== "en" && x.src !== "sil" ? " mine" : ""}` : "t-none";
  const pieceBlock = (s, name, long) => { const i = v.pieces.indexOf(s), wave = el("svg", { viewBox: "0 0 200 40", preserveAspectRatio: "none", "aria-hidden": "true" }), d = shapeOf(s), pos = (tl.at - s.a) / (s.b - s.a) * 100; if (d) wave.append(el("path", { d })); 
    const block = h("div", { className: `piece-block ${tone(s)}`, title: "Klick springt an diese Stelle" }, h("div", { className: "piece-name" }, h("strong", {}, name), s.own ? h("span", {}, "von dir geändert") : null, h("b", {}, long)), wave, h("div", { className: "piece-time" }, h("span", {}, clock(s.a, true)), h("span", {}, clock(s.b, true))), pos >= 0 && pos <= 100 ? h("i", { className: "piece-at", style: `left:${pos}%` }) : null);
    block.addEventListener("click", e => { const r = block.getBoundingClientRect(); tl.at = Math.max(s.a, Math.min(s.b - .02, s.a + (e.clientX - r.left) / r.width * (s.b - s.a))); mark(); look(); });
    return h("div", { className: "piece-row" }, h("i", { className: tone(v.pieces[i - 1]), title: "Das Stück davor" }), block, h("i", { className: tone(v.pieces[i + 1]), title: "Das Stück danach" })); };
  const drawFacts2 = () => {
    const t = tl.sel && (tl.at < tl.sel[0] || tl.at > tl.sel[1]) ? (tl.sel[0] + tl.sel[1]) / 2 : tl.at, s = pieceAt(v, t), c = v.cuts.find(c => Math.abs(c.t - s.a) < .05), next = v.cuts.find(c => Math.abs(c.t - s.b) < .05), q = openAt() || near(true), num = x => x.toFixed(1).replace(".", ",");
    const name = { de: v.adj_name, alt: `${v.adj_name} aus der zweiten Fassung`, en: s.calm ? `${v.ref_name} ohne Stimme` : v.ref_name, sil: "Stille" }[s.src], loud = [["Anfang", c], ["Ende", next]].filter(([, c]) => c && Math.abs(c.jump || 0) >= 4).map(([k, c]) => { const n = `${c.jump > 0 ? "+" : "−"}${Math.abs(Math.round(c.jump))}`; return h("span", {}, k === "Anfang" ? `Pegelsprung am Anfang ${n} dB` : `Pegelsprung am Ende ${n} dB`); });
    const why = [q?.title, c?.why, s.trust ? TRUST[s.trust] : ""].filter(Boolean)[0] || (s.src === "en" ? `Diese Szene fehlt in der Fassung ${v.adj_name}` : "");
    const sure = sureOf(s, t), reason = openAt()?.title === why ? "" : why, said = s.src === "en" ? capAt(tl.at) : null, all = questions(p), at = q && t === tl.at ? all.findIndex(x => x.key === q.key) : questionAt(s);
    const k0 = v.pieces.indexOf(s), prev = v.pieces.slice(0, k0).reverse().find(x => x.d !== null), step0 = s.d !== null && prev ? s.d - prev.d : 0;
    whichOne.textContent = at < 0 ? "" : `Stelle ${at + 1} von ${all.length}`;
    // Oben der Block wie in der Zeitleiste, nur größer. Darunter drei Anzeigen, zuletzt Herkunft, Grund und Text
    const out = goneAt(t), many = picked();
    if (many.length > 1) return void facts.replaceChildren(h("div", { className: "piece-top" }, h("strong", { className: "piece-src is-many" }, `${many.length} Blöcke gewählt`), h("span", { className: "piece-long" }, `${num(many.reduce((n, x) => n + x[1] - x[0], 0))} s`)), h("dl", {}, h("div", { className: "wide" }, h("dt", {}, "Zeit im Film"), h("dd", {}, `${clock(many[0][0], true)} – ${clock(many.at(-1)[1], true)}`))),
      h("p", { className: "soft" }, `Quelle, Lautstärke, Versatz und Herausschneiden gelten für alle, „Verschieben“ bewegt sie zusammen. ${CMD === "⌘" ? "⌘" : "Strg"} und Klick nimmt einen dazu oder weg.`), ...[apartBox(many.map(([a, b]) => pieceAt(v, (a + b) / 2)))].filter(Boolean));
    facts.replaceChildren(...[out ? h("p", { className: "piece-out" }, `Herausgeschnitten: ${clock(out[0], true)} bis ${clock(out[1], true)}. Im fertigen Film fehlt diese Stelle.`) : null, pieceBlock(s, name, secs(s.b - s.a)),
      h("div", { className: "gauges" },
        gauge({ high: "hoch", mid: "mittel", low: "anhören" }[sure], "Sicherheit", h("i", { className: `sure3 ${sure}` }, h("b", {}), h("b", {}), h("b", {})), { high: "Geräusche oder Bild bestätigen, dass der Ton hier sitzt", mid: "Nicht gemessen, von Nachbarstellen übernommen", low: "Hier ist noch eine Stelle offen" }[sure]),
        gauge(s.gain ? dB(s.gain) : "0 dB", "Lautstärke", offCentre(s.gain || 0, 12), s.gain ? "Gegenüber der Aufnahme, ausgeglichen oder von dir geändert" : "Unverändert"),
        gauge(s.d === null ? s.src === "sil" ? "–" : "0 s" : `${s.d < 0 ? "−" : "+"}${Math.abs(s.d).toFixed(2).replace(".", ",")} s`, "Versatz", offCentre(step0, 1), s.d === null ? s.src === "sil" ? "Hier läuft kein Ton" : `${v.ref_name} gehört zum Bild` : `Genau ${s.d.toFixed(3).replace(".", ",").replace("-", "−")} s, in der Quelle ab ${clock(s.a + s.d, true)}.${step0 ? ` Gegenüber dem Stück davor ${step0 > 0 ? "+" : "−"}${Math.abs(step0).toFixed(3).replace(".", ",")} s, das zeigt der Balken` : ""}`)),
      apartBox([s]), gapBox(s), loud.length && !/^Die Lautstärke springt/.test(q?.title || "") ? h("p", { className: "piece-jump" }, ...loud) : null,
      reason ? h("p", { className: `piece-why${easy(v, reason, q?.text)[1] ? "" : " plain"}`, title: reason }, h("strong", {}, noMs(easy(v, reason, q?.text)[0])), " ", noMs(easy(v, reason, q?.text)[1])) : null, said?.was ? h("blockquote", {}, h("p", {}, said.text || said.was), said.text && said.text !== said.was ? h("p", { className: "soft" }, said.was) : null) : null].filter(Boolean));
  };
  // Texte an den Stellen, die im Original laufen. Sie kommen nach und nach, die Stelle beim Zeiger zuerst
  const caps = h("div", { className: "tl-caps" }), capsNow = h("p", { className: "caption", "aria-live": "off" }); let capsNo = 0;
  // Eigene Tonstücke: gedehnt, wiederholt, eingefügt oder dazugemischt. Ziehen verschiebt, der rechte Rand ändert die Länge
  const ownLane = h("div", { className: "own-lane" }), clipBox = h("section", { className: "clip-box", hidden: true, "aria-label": "Eigenes Tonstück" }); let ownRow = [], heldClip = null;
  const clipNow = () => (v.clips || []).find(c => c.id === tl.clip);
  const clipName = c => { const n = c.src === "de" ? v.adj_name : v.ref_name, k = Math.round((c.b - c.a) / (c.y - c.x) * 100); return c.how === "stretch" ? `${n}, ${k} %` : c.how === "loop" ? `${n}, wiederholt` : n; };
  const reclip = (c, x, at) => act("edit", { what: "reclip", id: c.id, ...x }, at);
  const dropClip = c => { tl.clip = null; return act("edit", { what: "unclip", id: c.id }); };
  const drawOwn = () => { const all = v.clips || [], pct = t => (t - tl.a) / (tl.b - tl.a) * 100; ownLane.classList.toggle("empty", !all.length); ownLane.classList.toggle("both", all.some(c => c.under) && all.some(c => !c.under)); if (!heldClip) ownLane.replaceChildren(...all.filter(c => c.b > tl.a && c.a < tl.b).map(c => { const b = h("button", { type: "button", className: `own-clip src-${c.src}${c.under ? " under" : ""}`, "aria-pressed": String(c.id === tl.clip), title: `${clipName(c)}, ${c.under ? "dazugemischt" : "ersetzt, was hier läuft"}`, style: `left:${pct(c.a)}%;width:${Math.max(.3, pct(c.b) - pct(c.a))}%` }, h("span", {}, clipName(c)), h("i", {}));
      b.addEventListener("pointerdown", e => { if (e.button) return; e.preventDefault(); e.stopPropagation(); b.setPointerCapture(e.pointerId); const end = b.getBoundingClientRect().right - e.clientX < 9; heldClip = { c, end, move: pace(e, end ? c.b : c.a), a: c.a, b: c.b, moved: false }; busy = true; });
      b.addEventListener("pointermove", e => { const x = heldClip; if (!x || x.c !== c) return; let t = x.move(e); const near = [tl.at, ...v.cuts.map(k => k.t)].find(k => Math.abs(X(k) - X(t)) < 6); if (near !== undefined && !e.altKey) t = near; if (Math.abs(t - (x.end ? c.b : c.a)) > .01) x.moved = true;
        if (x.end) x.b = Math.max(c.a + .1, Math.min(v.dur, c.how === "once" ? Math.min(c.a + c.y - c.x, t) : c.how === "stretch" ? Math.max(c.a + (c.y - c.x) * .5, Math.min(c.a + (c.y - c.x) * 2, t)) : t)); else { x.a = Math.max(0, Math.min(v.dur - (c.b - c.a), t)); x.b = x.a + c.b - c.a; }
        b.style.left = pct(x.a) + "%"; b.style.width = Math.max(.3, pct(x.b) - pct(x.a)) + "%"; here.textContent = x.end ? `Länge ${(x.b - x.a).toFixed(2).replace(".", ",")} s` : `Ab ${clock(x.a, true)}`; });
      const up = keep => () => { const x = heldClip; if (!x) return; heldClip = null; busy = false; tl.clip = c.id; if (keep && x.moved) return void reclip(c, { a: Math.round(x.a * 1000) / 1000, b: Math.round(x.b * 1000) / 1000 }, x.a); tl.at = c.a; mark(); look(); };
      b.addEventListener("pointerup", up(true)); b.addEventListener("pointercancel", up(false)); return b; }), ...all.length ? [] : [h("span", { className: "own-hint" }, tl.copied ? "Kopiert. „Einfügen“ oder „Dazumischen“ legt es an die Abspielstelle." : "Noch leer. Stück wählen, „Kopieren“, dann hier einfügen.")]);
    // Im Ergebnis ist zu sehen, wo ein eigenes Stück an die Stelle des Tons tritt
    ownBack.replaceChildren(); for (const c of all) if (!c.under && c.b > tl.a && c.a < tl.b) ownBack.append(el("rect", { x: X(Math.max(c.a, tl.a)), width: Math.max(1, X(Math.min(c.b, tl.b)) - X(Math.max(c.a, tl.a))), y: 0, height: RH, class: `own-over p-${c.src}` }));
    const c = clipNow(); clipBox.hidden = !c; chosen.classList.toggle("aside", !!c); if (!c) { clipBox.dataset.for = ""; return; } const key = JSON.stringify(c); if (clipBox.dataset.for === key) return; clipBox.dataset.for = key;
    const num = (name, x, unit, set) => h("label", { className: "row" }, name, h("input", { type: "text", inputMode: "decimal", size: 4, value: String(x).replace(".", ","), onchange: e => { const n = asNumber(e.target.value); if (n === null) { e.target.setAttribute("aria-invalid", "true"); return; } set(n); } }), unit);
    clipBox.replaceChildren(h("header", {}, h("div", {}, h("h3", {}, "Eigenes Stück"), h("span", { className: "soft" }, `${clipName(c)}, ${(c.b - c.a).toFixed(1).replace(".", ",")} s`)), btn("Löschen", () => dropClip(c), "Taste Entf"), btn("Fertig", () => { tl.clip = null; mark(); }, "Zurück zu den Reglern des Stücks")),
      h("div", { className: "clip-form" }, h("div", { className: "seg", role: "group", "aria-label": "Art" }, ...[[false, "Ersetzt"], [true, "Dazu"]].map(([k, t]) => { const b = btn(t, () => reclip(c, { under: k }, c.a), k ? "Läuft zusätzlich zur neuen Spur" : "Läuft anstelle der neuen Spur"); b.setAttribute("aria-pressed", String(c.under === k)); return b; })), num("Lautstärke", c.db, "dB", n => reclip(c, { db: n }, c.a)), num("Ein", c.fi, "s", n => reclip(c, { fi: Math.max(0, n) }, c.a)), num("Aus", c.fo, "s", n => reclip(c, { fo: Math.max(0, n) }, Math.max(c.a, c.b - 2)))));
  };
  const copyIt = () => { tl.copied = [...tl.sel]; drawOwn(); pasteBtns.forEach(b => { b.disabled = false; }); here.textContent = `Kopiert: ${(tl.sel[1] - tl.sel[0]).toFixed(1).replace(".", ",")} s`; };
  // Liegt die Abspielstelle in einer Lücke, füllt das Kopierte sie und endet mit ihr. Sonst deckte ein langes Stück auch den guten Ton dahinter zu
  const pasteIt = under => { if (!tl.copied) return; const [a, b] = tl.copied, s = pieceAt(v, tl.at + .01), room = !under && s && s.src !== "de" && s.src !== "alt" ? s.b - tl.at : Infinity, end = Math.min(b, a + room);
    act("edit", { what: "clip", a, b: end, at: tl.at, under }, tl.at).then(() => { if (end < b - .05) here.textContent = `Auf die Lücke gekürzt: ${(end - a).toFixed(1).replace(".", ",")} s`; }); };
  const pasteBtns = [btn("Einfügen", () => pasteIt(false), "An der Abspielstelle, ersetzt dort den Ton"), btn("Dazumischen", () => pasteIt(true), "An der Abspielstelle, zusätzlich zum Ton, etwa für Atmo")];
  // Die Zeile gibt es erst, wenn jemand die Untertitel einschaltet
  const capsOn = h("button", { type: "button", onclick: () => { localStorage.setItem("captions", "on"); capsGo(); } }, `Zeigen, was ${v.ref_name} gesagt wird`); let capsRow = [];
  const capAt = t => (tl.caps?.rows || []).find(r => t >= r.a - .1 && t <= r.b + .3);
  // Eigene Untertitel: Ziehen verschiebt eine Zeile, an den Rändern ändert es Anfang und Ende. Ein Doppelklick auf freien Platz legt eine an
  let heldCue = null; const cueNow = t => { const all = v.subs?.rows || []; return all.find(r => r.id === cueSel && t >= r.a - .01 && t < r.b) || all.find(r => t >= r.a - .01 && t < r.b); };
  const cueBtn = r => { const x = heldCue?.r.id === r.id ? heldCue : r, now = r.id === cueSel, pct = t => (t - tl.a) / (tl.b - tl.a) * 100;
    const b = h("button", { type: "button", className: `cue-clip${now ? " now" : ""}`, title: r.text || "Noch leer", style: `left:${pct(x.a)}%;width:${Math.max(.25, pct(x.b) - pct(x.a))}%` }, r.text.replace(/<[^>]+>/g, "").replace(/\n/g, " ") || "…");
    const side = e => { const q = b.getBoundingClientRect(); return q.width < 24 ? "" : e.clientX - q.left < 7 ? "a" : q.right - e.clientX < 7 ? "b" : ""; };
    b.addEventListener("pointermove", e => { if (!heldCue) { b.style.cursor = side(e) ? "ew-resize" : "grab"; return; } const k = heldCue; if (k.r.id !== r.id) return; let t = k.move(e); const near = [tl.at, ...v.cuts.map(c => c.t), ...v.subs.rows.filter(o => o.id !== r.id).flatMap(o => [o.a, o.b])].find(u => Math.abs(X(u) - X(t)) < 5); if (near !== undefined && !e.altKey) t = near;
      if (k.side === "a") k.a = Math.max(0, Math.min(k.b - .2, t)); else if (k.side === "b") k.b = Math.min(v.dur, Math.max(k.a + .2, t)); else { const n = r.b - r.a; k.a = Math.max(0, Math.min(v.dur - n, t)); k.b = k.a + n; }
      if (Math.abs(k.a - r.a) + Math.abs(k.b - r.b) > .02) k.moved = true; b.style.left = pct(k.a) + "%"; b.style.width = Math.max(.25, pct(k.b) - pct(k.a)) + "%"; here.textContent = `${clock(k.a, true)} bis ${clock(k.b, true)}, ${(k.b - k.a).toFixed(1).replace(".", ",")} s`; });
    b.addEventListener("pointerdown", e => { if (e.button) return; e.preventDefault(); e.stopPropagation(); const s = side(e); b.setPointerCapture(e.pointerId); heldCue = { r, side: s, move: pace(e, s === "b" ? r.b : r.a), a: r.a, b: r.b, moved: false }; busy = true; });
    const up = keep => () => { const k = heldCue; if (!k) return; heldCue = null; busy = false; cueSel = r.id; if (keep && k.moved) return void attempt(() => cueEdit(p, { what: "cue", id: r.id, a: Math.round(k.a * 1000) / 1000, b: Math.round(k.b * 1000) / 1000 }))(); tl.at = r.a + .01; mark(); look(); if (rv.tool !== "subs" || !rv.extra) rv.show?.("subs"); else cueList?.pick(r.id); };
    b.addEventListener("pointerup", up(true)); b.addEventListener("pointercancel", up(false)); return b; };
  caps.addEventListener("dblclick", e => { if (!v.subs || e.target !== caps) return; const q = caps.getBoundingClientRect(); attempt(() => cueNew(p, tl.a + (e.clientX - q.left) / q.width * (tl.b - tl.a)))(); });
  const drawCaps = () => {
    if (v.subs) { const now = cueNow(tl.at); capsNow.textContent = (now?.text || "").replace(/<[^>]+>/g, ""); capsNow.title = now?.was || ""; screenSay(capsNow.textContent); for (const x of capsRow) x.hidden = false; capsOn.hidden = true; if (heldCue) return;
      const all = v.subs.rows.filter(r => r.b > tl.a && r.a < tl.b), key = [tl.a, tl.b, v.no, cueSel, now?.id].join(); if (caps.dataset.key === key) return; caps.dataset.key = key;
      return void caps.replaceChildren(...all.length > 400 ? [h("span", { className: "tl-wait" }, `${all.length} Zeilen, zum Bearbeiten hineinzoomen`)] : all.map(cueBtn)); }
    caps.dataset.key = "";
    const c = tl.caps, now = capAt(tl.at); capsNow.textContent = now && pieceAt(v, tl.at).src === "en" ? now.text : ""; capsNow.title = now?.was || ""; screenSay(capsNow.textContent);
    for (const x of capsRow) x.hidden = !c; capsOn.hidden = !!c || !v.segs.some(s => s.src === "en"); if (!c) return caps.replaceChildren();
    const wide = (caps.getBoundingClientRect().width || 900) / (tl.b - tl.a);
    caps.replaceChildren(...c.rows.filter(r => r.b > tl.a && r.a < tl.b).map(r => h("button", { type: "button", title: `${r.text}\n${r.was}`, className: r === now ? "now" : "", style: `left:${(r.a - tl.a) / (tl.b - tl.a) * 100}%;width:${Math.max(.25, (r.b - r.a) / (tl.b - tl.a) * 100)}%`, onclick: () => { tl.at = r.a + .05; const s = pieceAt(v, tl.at); tl.sel = [s.a, s.b]; mark(); look(); } }, (r.b - r.a) * wide > 34 ? r.text : "")),
      ...c.done < 1 ? [h("span", { className: "tl-wait" }, `Texte: ${Math.round(c.done * 100)} %`)] : !c.rows.length ? [h("span", { className: "tl-wait" }, c.spans ? `An den Stellen mit ${v.ref_name} wird nicht gesprochen.` : `${v.ref_name} läuft nirgends.`)] : []);
  };
  const capsGo = async () => { const my = ++capsNo; tl.caps ||= { rows: [], done: 0 }; drawCaps();
    try { do { const r = await get("captions", { at: tl.at }); if (my !== capsNo || !svg.isConnected) return; tl.caps = r; drawCaps(); } while (tl.caps.done < 1); }
    catch (e) { if (my === capsNo && !e.gone && svg.isConnected) { tl.caps = null; localStorage.removeItem("captions"); drawCaps(); banner(e.message); } } };
  // Handgriffe für den ganzen Film
  const whole2 = h("div", { className: "row whole" }), drawWhole = () => { const n = v.small.filter(x => x < 3).length, less = (v.gone || []).reduce((n, x) => n + x[1] - x[0], 0); whole2.replaceChildren(...[ less ? h("p", { className: "soft" }, `Neue Länge ${clock(v.dur - less)}, ${clock(less)} herausgeschnitten`) : null,
    n ? btn(n === 1 ? `Ein kurzes Stück ${v.ref_name} auf ${v.adj_name}` : `${n} kurze Stücke ${v.ref_name} auf ${v.adj_name}`, () => act("edit", { what: "small", limit: 3 }), "Alles unter 3 Sekunden, soweit Ton da ist") : null,
    v.segs.some(s => s.src === "en") ? btn("Pegel an allen Übergängen angleichen", () => act("edit", { what: "levels" }), "Gleicht Sprünge in der Lautstärke an den Schnitten aus. Rückgängig nimmt es zurück") : null,
null].filter(Boolean)); };
  // Wirft alle Schnitte weg, darum nicht neben den Handgriffen für jeden Tag
  const uncut = btn("Ganz ohne Schnitte", () => { if (confirm(`Die ganze Spur ${v.adj_name} mit einem festen Versatz durchlaufen lassen? Das passt nur, wenn beide Fassungen gleich geschnitten sind. Fehlt irgendwo eine Szene, läuft der Ton danach versetzt.`)) act("edit", { what: "straight" }); }, "Eine einzige Spur mit festem Versatz. Alle Schnitte fallen weg, Rückgängig holt sie zurück");
  // Alle Übergänge hintereinander: drei Sekunden davor bis drei danach
  const tourSaid = h("p", { className: "tour-said", role: "status" }); let tour = null; const tourGoes = btn("▶ Übergänge", () => tour ? tourEnd("Beendet.") : tourStart(), "Alle Übergänge nacheinander anhören"); tourGoes.className = "tour-go";
  const tourStart = () => { const list = v.cuts.filter((c, i) => !i || c.t - v.cuts[i - 1].t > 1.5).map(c => c.t); if (!list.length) { tourSaid.textContent = "Es gibt keine Übergänge."; return; } const i = list.findIndex(t => t >= tl.at - 3.5); tour = { list, i: Math.max(0, i) - 1 }; tl.ear = "new"; earAt(); tourGoes.textContent = "■ Übergänge beenden"; tourGo(1); };
  const tourGo = by => { tour.i = Math.max(0, tour.i + by); const t = tour.list[tour.i]; if (t === undefined) return tourEnd("Alle Übergänge angehört. Gemerkte stehen unter „Änderungen“."); const s = pieceAt(v, t + .01), n = Math.min(60, tl.b - tl.a); tl.at = t; tl.sel = [s.a, s.b]; view(t - n / 2, t + n / 2);
    film.pause(); film.hidden = shots.hidden = true; flow.hidden = false; until = Math.min(v.dur, t + 3); st.start(Math.max(0, t - 3)); tourSaid.textContent = `Übergang ${tour.i + 1} von ${tour.list.length} bei ${clock(t)}. N: nächster, P: voriger, M: merken, Esc: beenden`; };
  const tourEnd = text => { tour = null; until = null; flow.pause(); tourGoes.textContent = "▶ Übergänge"; tourSaid.textContent = text; setTimeout(() => { if (!tour) tourSaid.textContent = ""; }, 2500); };
  if (studio) {
    if (tl.b - tl.a > 300 && !tl.seen) { const q = questions(p).find(q => !decision(p, q)), t = q ? q.t : 0; tl.at = t; tl.a = Math.max(0, Math.min(v.dur - 60, t - 30)); tl.b = Math.min(v.dur, tl.a + 60); const s = pieceAt(v, t); tl.sel = [s.a, s.b]; }
    // Beim ersten Öffnen soll alles auf einen Blick da sein: Bild, Werkzeuge und die ganze Zeitleiste
    if (!tl.seen) setTimeout(() => { if (room.offsetParent && innerWidth < 1025) room.scrollIntoView({ block: "start" }); }, 60);
    tl.seen = true;
    const bendHelp = h("p", { className: "soft", hidden: true }, "Doppelklick setzt einen Punkt, Ziehen macht lauter oder leiser, Doppelklick auf einen Punkt nimmt ihn weg. Ganz unten ist Ruhe. Die Kurve gilt für alles, was hier zu hören ist."), bend = btn("Lautstärkekurve", () => { draws = !draws; bend.setAttribute("aria-pressed", String(draws)); bendHelp.hidden = !draws; mark(); }); bend.setAttribute("aria-pressed", "false");
    const proofHelp = h("p", { className: "soft", hidden: true }, "Grün: Gemeinsame Geräusche bestätigen, dass der Ton hier genau sitzt. Hellgrün: Das Bild bestätigt es. Gelb: Hier wird gesprochen, aber über 20 Sekunden lang gibt es keinen Beleg. Falsch muss das nicht sein, solche Stellen lohnen sich beim Anhören zuerst."), proofs = btn("Belege", () => { proof = proof ? null : { good: [], open: [], done: 0 }; proofs.setAttribute("aria-pressed", String(!!proof)); proofHelp.hidden = !proof; proofSaid.textContent = ""; if (proof) measureProof(); else { proofNo++; bare.hidden = true; } mark(); }, "Zeigt, wo gemeinsame Geräusche den Ton bestätigen"); proofs.setAttribute("aria-pressed", "false");
    const undo = btn("↶", () => { outSaid.replaceChildren(); act("undo", {}); }, "Rückgängig"), redo = btn("↷", () => act("undo", { again: 1 }), "Wiederholen"), undoAt = () => { undo.disabled = !v.undo; if (ears[3]) ears[3].disabled = !v.undo; redo.disabled = !v.again; };
    pasteBtns.forEach(b => { b.disabled = !tl.copied; });
    chosen.append(h("span", {}, "Versatz"), h("div", { className: "seg step5", role: "group", "aria-label": "Ton verschieben" }, slips[0], slips[1], slipIn, slips[2], slips[3]), line(), h("span", {}, "Fades"), h("div", { className: "row fades" }, h("label", { className: "row" }, "Ein", fadeIn, "s"), h("label", { className: "row" }, "Aus", fadeOut, "s"))); chosen.append(h("span", {}, "Kopieren"), h("div", { className: "seg", role: "group", "aria-label": "Kopieren" }, btn("Kopieren", copyIt, "Das gewählte Stück merken"), ...pasteBtns), h("span", {}, "Raumton"), h("div", { className: "row" }, btn("Grundrauschen hierher", () => act("edit", { what: "hush", a: tl.sel[0], b: tl.sel[1] }, tl.sel[0]), "Legt ruhigen Ton aus der Nähe unter das gewählte Stück, zum Beispiel wo es plötzlich still ist"))); drop.hidden = true;
    const span = n => view(tl.at - n / 2, tl.at + n / 2);
    const goTo = t => { tl.at = Math.max(0, Math.min(v.dur - .5, t)); const s = pieceAt(v, tl.at); tl.sel = [s.a, s.b]; if (tl.at < tl.a || tl.at > tl.b) { const n = tl.b - tl.a; view(tl.at - n / 2, tl.at + n / 2); } mark(); look(); };
    const TOLD = { Ergebnis: "Was im fertigen Film läuft: blau die Synchronfassung, rot das Original, gelb Stille", Untertitel: "Was an den Stellen gesagt wird, die im Original laufen, übersetzt", Stellen: "Hier ist etwas aufgefallen. Gelb: offen. Dunkel: die gezeigte Stelle. Grau mit Haken: erledigt. Ein Klick springt hin", Sicherheit: "Wie sicher ist, dass der Ton hier richtig liegt? Grün: gemessen oder von dir festgelegt. Gelb: geschätzt oder nur nach dem Bild gelegt. Dunkel unterstrichen: Ton und Bild widersprechen sich. Rot: noch offen, bitte anhören. Falsch muss das nicht sein", "Ganzer Film": "Das helle Feld ist der gezeigte Ausschnitt. Ziehen verschiebt ihn, ein Klick springt hin" };
    const row = (name, ...x) => [h("span", { className: "lane-name", title: TOLD[name] || "" }, name), h("div", { className: "lane-body", title: name === "Sicherheit" ? TOLD[name] : "" }, ...x)];
    capsRow = row("Untertitel", caps);
    ownRow = row("Eigene Stücke", ownLane);
    // Zieher zwischen Bild und Spuren: hinauf macht die Spuren höher, hinunter das Bild größer. Doppelklick stellt zurück
    // Kopieren und Einfügen stehen auch hier oben: Weiter unten bei den Reglern hat sie kaum jemand gefunden
    const copyHop = btn("", copyIt, ""), pasteHop = btn("", () => pasteIt(false), ""); pasteHop.disabled = !tl.copied; pasteBtns.push(pasteHop);
    for (const [b, k, t, key, tip] of [[copyHop, "copy", "Kopieren", "C", "Merkt sich das gewählte Stück"], [pasteHop, "paste", "Einfügen", "V", "Legt das Gemerkte an die Abspielstelle"]]) { b.replaceChildren(ico(k)); b.className = "hop"; b.setAttribute("aria-label", t); b.title = `${t}: ${tip} (${CMD === "⌘" ? "Cmd" : "Strg"} ${key})`; b.dataset.key = CMD === "⌘" ? `⌘${key}` : `${ENGLISH ? "Ctrl" : "Strg"} ${key}`; }
    const hop = b => { b.className = "hop"; return b; }; for (const [b, k, t] of [[undo, "back", "Rückgängig"], [redo, "again", "Wiederholen"]]) { b.replaceChildren(ico(k)); b.setAttribute("aria-label", t); b.title = `${t} (${/Mac/.test(navigator.platform) ? k === "back" ? "Cmd Z" : "Cmd Umschalt Z" : k === "back" ? "Strg Z" : "Strg Y"})`; b.dataset.key = /Mac/.test(navigator.platform) ? k === "back" ? "⌘Z" : "⇧⌘Z" : `${ENGLISH ? "Ctrl" : "Strg"} ${k === "back" ? "Z" : "Y"}`; }
    // Die Handgriffe zeigt das Fragezeichen, ein Klick daneben oder Esc schließt sie wieder
    const how = h("div", { className: "tl-how", role: "group", "aria-label": "Handgriffe im Editor" }, h("div", {}, h("h3", {}, "Mit der Maus"), ...[
      ["Abspielen und wählen", ["Klick", "wählt das Stück und die Spur zum Hören"], ["Oben ziehen", "bewegt die Abspielstelle"]],
      ["Ansicht", ["Mausrad", "zoomt"], ["Ergebnis ziehen", "schiebt den Ausschnitt"]],
      ["Schneiden", ["Kante ziehen", "verlegt den Schnitt, rastet in Sprechpausen und am Ende einer Lücke ein"], ["Obere Ecke ziehen", "blendet ein oder aus"], ["Umschalt und ziehen", "verschiebt den Ton im Stück"], ["Strg oder Cmd", "beim Ziehen: auf Tausendstel genau"], ["Rechtsklick", "wechselt die Quelle, kopiert, fügt ein, schließt Lücken"], [`${CMD === "⌘" ? "Cmd" : "Strg"} und Klick`, "nimmt einen Block im Ergebnis dazu"], ["Entf", "löscht den Ton des Stücks"], ["Umschalt und Entf", "schneidet Bild und Ton heraus"], ["Eigenes Stück ziehen", "verschiebt es, am rechten Rand ändert es die Länge"], ["Linie unter dem Bild", "teilt den Platz zwischen Bild und Spuren"]]
    ].map(([name, ...x]) => h("section", {}, h("h4", {}, name), h("dl", {}, ...x.flatMap(([a, b]) => [h("dt", {}, a), h("dd", {}, b)]))))), keyBox()); how.hidden = true;
    const askHow = btn("?", () => howTo(how.hidden), "Handgriffe mit Maus und Tasten"), howTo = on => { how.hidden = !on; askHow.setAttribute("aria-expanded", String(on)); }; howTo(false);
    const outside = e => { if (!how.isConnected) return document.removeEventListener("pointerdown", outside); if (!e.target.closest(".howto")) howTo(false); }; document.addEventListener("pointerdown", outside);
    askHow.addEventListener("keydown", e => { if (e.key === "Escape") howTo(false); });
    // Zeit eintippen: Klick auf die Anzeige oder T. „1:36,2“ springt dorthin, „+10“ und „-5“ von hier aus
    const clockIn = h("input", { type: "text", hidden: true, size: 9, "aria-label": "Zu dieser Zeit springen", title: "Zum Beispiel 0:12:30, 95, +10 oder #7631 für ein Bild. Eingabe springt, Esc bricht ab" });
    const clockEnd = () => { clockIn.hidden = true; clockBtn.hidden = false; };
    const clockBtn = h("button", { type: "button", className: "clocktime", title: "Klicken und eine Zeit eintippen", onclick: () => { clockIn.style.width = clockBtn.offsetWidth + "px"; clockIn.value = place.textContent; clockIn.removeAttribute("aria-invalid"); clockBtn.hidden = true; clockIn.hidden = false; clockIn.focus(); clockIn.select(); } }, place);
    clockIn.addEventListener("keydown", e => { e.stopPropagation(); if (e.key === "Escape") return clockEnd(); if (e.key !== "Enter") return; e.preventDefault();
      const x = clockIn.value.trim().replace("−", "-"), pic = /^#\s*(\d+)$/.exec(x); if (pic) { clockEnd(); return goTo(frameTime(Math.min(frames, Math.max(1, +pic[1])))); }
      const by = /^[+-]/.test(x), t = parseClock(by ? x.slice(1) : x); if (!x || !Number.isFinite(t)) return clockIn.setAttribute("aria-invalid", "true"); clockEnd(); goTo(by ? tl.at + (x[0] === "-" ? -t : t) : t); });
    clockIn.addEventListener("blur", clockEnd);
    // Von Schnitt zu Schnitt, Bild für Bild, und nah an das gewählte Stück heran. Noch einmal Z geht zurück zum Ausschnitt davor
    const frame = by => { if (!flow.paused) flow.pause(); goTo(frameTime(frameNo(tl.at) + by)); };
    const cutTo = by => { const all = edgesOf(), t = by > 0 ? all.find(t => t > tl.at + .02) : all.reverse().find(t => t < tl.at - .02); if (t !== undefined) goTo(t); };
    let before = null;
    const fitIt = () => { const [a, b] = tl.sel, n = Math.max(1.5, (b - a) * 1.3), m = (a + b) / 2, x = Math.max(0, Math.min(v.dur - n, m - n / 2)); if (before && Math.abs(tl.a - x) < .05 && Math.abs(tl.b - tl.a - n) < .05) { const [u, w] = before; before = null; return view(u, w); } before = [tl.a, tl.b]; view(x, x + n); };
    const allBtn = btn("Alles", () => view(0, v.dur), "Den ganzen Film zeigen"), tenBtn = btn("10 min", () => span(600), "10 Minuten zeigen"), spanBtns = [btn("10 s", () => span(10), "10 Sekunden zeigen"), btn("1 min", () => span(60), "1 Minute zeigen"), tenBtn, allBtn], zoomBtns = [btn("−", () => zoom(2), "Verkleinern"), btn("+", () => zoom(.5), "Vergrößern")]; tenBtn.className = "ten";
    // Tasten der Zoom-Gruppe: Bei − und + ist das Zeichen schon die Taste, erst eine andere steht daneben
    zoomKeys = keys => { ["near", "mid", "far", "all"].forEach((k, i) => { spanBtns[i].dataset.key = keys[k].toUpperCase(); }); [["out", "-"], ["in", "+"]].forEach(([k, own], i) => { if (keys[k] === own) delete zoomBtns[i].dataset.key; else zoomBtns[i].dataset.key = keys[k].toUpperCase(); }); };
    goes = [btn("‹ Vorige Stelle", () => studioKeys.prev(), "Zur Stelle davor, auch wenn sie erledigt ist"), btn("Nächste Stelle ›", () => studioKeys.next(), "Zur Stelle danach, auch wenn sie erledigt ist")];
    const halve = h("div", { className: "halve", role: "separator", tabIndex: 0, "aria-orientation": "horizontal", "aria-label": "Aufteilung zwischen Bild und Spuren", title: "Ziehen: mehr Platz für Bild oder Spuren. Doppelklick stellt zurück" }, h("i", {}));
    const share = k => { k = Math.max(.5, Math.min(2.2, k)); room.style.setProperty("--k", k.toFixed(3)); localStorage.setItem("lanes", k.toFixed(3)); room.fit?.(); return k; };
    let held = null; const nowK = () => +localStorage.getItem("lanes") || 1;
    halve.addEventListener("pointerdown", e => { const high = [strips.ref, res, svg].reduce((n, x) => n + (x?.getBoundingClientRect().height || 0), 0); held = { y: e.clientY, k: nowK(), one: Math.max(60, high / nowK()) }; halve.setPointerCapture(e.pointerId); e.preventDefault(); });
    halve.addEventListener("pointermove", e => { if (held) share(held.k + (held.y - e.clientY) / held.one); });
    for (const x of ["pointerup", "pointercancel"]) halve.addEventListener(x, () => { held = null; });
    halve.addEventListener("dblclick", () => share(1));
    halve.addEventListener("keydown", e => { const d = { ArrowUp: .1, ArrowDown: -.1 }[e.key]; if (d) { e.preventDefault(); e.stopPropagation(); share(nowK() + d); } });
    const room = h("section", { className: "studio", "aria-label": "Editor" },
      h("div", { className: "stage" }, h("div", { className: "player" }, h("div", { className: "screen" }, flow, film, shots, splitNames, capsNow),
        h("div", { className: "poproom", hidden: !screenOn() }, h("p", { className: "soft" }, "Das Bild läuft im eigenen Fenster. Dort erscheint mit der Maus eine Bedienleiste, ein Doppelklick schaltet das Vollbild."), h("button", { type: "button", onclick: () => { screenWin?.close(); screenSeat(); } }, "Bild zurückholen")), go ? vu.box : null, go ? vu.pull : null, tourSaid, told),
        h("section", { className: "inspect" }, h("header", {}, h("h3", {}, "Ausgewähltes Stück"), whichOne), h("div", { className: "stepgo" }, ...goes), facts, asked, empty), h("div", { className: "inspect" }, h("div", { className: "headseat" }), h("section", {}, h("h3", {}, "Ändern"), chosen, clipBox), h("section", {}, h("h3", {}, "Ganzer Film"), h("div", { className: "listseat" }), whole2, capsOn, h("button", { type: "button", title: "Etwas ist asynchron, klingt falsch oder klemmt? Packt alles Nötige in eine Datei", onclick: () => tellProblem(p) }, "Problem melden"),
          h("details", { className: "more" }, h("summary", {}, "Mehr"), h("div", { className: "more-body" }, h("div", { className: "bench-form" }, h("span", {}, "Bereich"), h("div", { className: "range-in" }, from, h("span", {}, "bis"), to),
            h("span", {}, "Anhören"), h("div", { className: "seg", role: "group", "aria-label": "Anhören" }, see, hear), forPro(h("span", {}, "Zeigen")), forPro(h("div", { className: "seg", role: "group", "aria-label": "Zeigen" }, bend, proofs)), h("span", {}, "Notiz"), memo),
            h("div", { className: "row" }, bare, proofSaid), bendHelp, proofHelp, h("label", { className: "row" }, auto, "Änderungen gleich anspielen"), h("hr", {}), uncut)))), h("div", { className: "sheetseat" })),
      halve, h("div", { className: "tl-bar toolbar" },
        h("div", { className: "toolpart", role: "group", "aria-label": "Abspielen" }, btn("|◀", () => goTo(0), "Zum Anfang"), hop(btn("−5 s", () => goTo(tl.at - 5), "5 Sekunden zurück")), go, hop(btn("+5 s", () => goTo(tl.at + 5), "5 Sekunden vor")), btn("▶|", () => goTo(v.dur - 5), "Zum Ende"),
          h("span", { className: "clockface" }, h("span", { className: "clock-line" }, clockBtn, clockIn, h("span", { className: "soft" }, ` / ${clock(v.dur)}`)), picNo), bookmark, go ? again : null, canSplit ? splitBtn : null, go ? tourGoes : null),
        go ? h("div", { className: "toolpart" }, h("span", { className: "soft" }, "Zu hören"), h("div", { className: "seg", role: "group", "aria-label": "Zu hören" }, ...ears)) : null,
        h("div", { className: "toolpart" }, h("div", { className: "seg", id: "toolset", role: "group", "aria-label": "Werkzeug" }, ...toolBtns), undo, redo, copyHop, pasteHop),
        h("div", { className: "toolpart" }, h("div", { className: "seg", role: "group", "aria-label": "Zoom" }, ...zoomBtns, ...spanBtns))),
      h("div", { className: "lanes" }, h("div", { className: "howto" }, askHow, how), row("", ticks, here)[1], ...v.frames.ref ? row("Bilder", strips.ref, flags, lost) : questions(p).length ? row("Stellen", flags) : [], h("div", { className: "lane-name", title: TOLD.Ergebnis }, laneOf[0]), row("Ergebnis", pins, res, outs)[1], ...ownRow, ...capsRow, h("div", { className: "lane-name two-names" }, laneOf[1], laneOf[2]), h("div", { className: "lane-body" }, svg),
        ...row("Sicherheit", safe), ...row("Ganzer Film", map)),
      h("ul", { className: "tl-key" }, ...[["Ton", "Was im Ergebnis läuft", [["k-de", v.adj_name], ["k-mine", "von dir geändert"], ["k-en", v.ref_name], ["k-sil", "Stille"]]], ["Schnitt", "Hier wechselt der Ton. Klick auf die Marke spielt den Übergang", [["k-cut", "Übergang"], ["k-out", "herausgeschnitten"]]],
        ["Eigene Stücke", "Von dir eingefügter, gedehnter oder wiederholter Ton", [["k-put", "ersetzt"], ["k-mix", "dazugemischt"]]], ["Sicherheit", "Wie sicher der Ton an der richtigen Stelle liegt", [["k-high", "sicher"], ["k-mid", "mittel"], ["k-low", "bitte anhören"], ...v.apart?.length ? [["k-apart", "Ton und Bild widersprechen sich"]] : []]]]
        .map(([name, why, all]) => h("li", { className: "keyset", title: why }, h("b", {}, name), ...all.map(([cls, text]) => h("span", {}, h("i", { className: cls }), text))))));
    // Dasselbe für die Leiste im eigenen Fenster
    if (go) room.remote = { playing: () => !flow.hidden && !flow.paused, play: () => go.click(), now: () => !flow.hidden && !flow.paused ? st.now() ?? tl.at : tl.at, dur: () => v.dur, goTo, frame, ears, split: canSplit ? splitBtn : null, names: [v.ref_name, v.adj_name] };
    room.classList.add("tlbox"); room.classList.toggle("split", split()); room.style.setProperty("--k", nowK());
    // Der Rahmen nimmt die Form des Bildes an: nichts wird abgeschnitten, und daneben bleibt Platz
    const shape = () => { const x = [film, flow].find(x => !x.hidden && x.videoWidth) || shots.querySelector("img"), w = x?.naturalWidth || x?.videoWidth, n = x?.naturalHeight || x?.videoHeight; if (w && n) room.style.setProperty("--ar", Math.max(1, Math.min(split() ? 5 : 3.6, w / n)).toFixed(2)); };
    for (const x of ["load", "loadedmetadata"]) room.querySelector(".screen").addEventListener(x, shape, true);
    for (const x of [film, flow]) new MutationObserver(shape).observe(x, { attributeFilter: ["hidden"] });
    earAt();
    room.busy = () => busy || !!menu; room.held = () => busy;
    // Über allen Zeilen gilt dasselbe wie über den Spuren. Sonst griffe die Seite zu und vergrößerte sich selbst
    room.wheel = (e, over) => { e.preventDefault(); if (busy) return; if (over) return wheel(e); zoom(Math.exp(Math.max(-60, Math.min(60, e.deltaY * (e.deltaMode ? 30 : 1))) * .012), tl.at); };
    room.querySelector(".lanes").addEventListener("wheel", e => { if (!e.defaultPrevented) room.wheel(e, true); }, { passive: false });
    // calm: Nur die Prüfung ist neu, der Ton nicht. Dann läuft weiter, was gerade läuft
    room.goto = jumpTo; room.said = () => ({ done: tl.caps?.done || 0, go: capsGo });
    room.renew = (now, calm) => { p = now; v = p.view; if (!calm) for (const k of shotCache.keys()) if (k.startsWith("pair")) shotCache.delete(k); if (proof && !calm) measureProof(); levels(); guesses(); undoAt(); drawWhole(); mark(); if (tl.caps && !calm && !v.subs) capsGo(); if (calm) return; clearTimeout(wait); attempt(load)(); if (!flow.hidden && !flow.paused) st.start(round()?.[0] ?? tl.at); else { st.stop(); look(); } };
    // Aus einer Liste heraus: hinspringen, nah genug heranzoomen und genau dort abspielen
    const showIt = (a, b) => { const m = (a + b) / 2, s = pieceAt(v, m); tl.clip = tl.picks = null; tl.sel = [s.a, s.b]; tl.at = Math.max(0, a); if (tl.b - tl.a > 90 || a - 2 < tl.a || b + 2 > tl.b) { const n = Math.max(20, Math.min(60, tl.b - tl.a), b - a + 8); view(m - n / 2, m + n / 2); } else mark();
      if (!go) return look(); if (player) player.pause(); film.pause(); film.hidden = shots.hidden = true; flow.hidden = false; tl.ear = "new"; earAt(); until = Math.min(v.dur, b + 1); st.start(Math.max(0, a - 1)); };
    // Vorher und Nachher: Solange die Taste unten ist, läuft der Stand vor der letzten Änderung, danach wieder der neue. Die Stelle bleibt dieselbe
    const wasOn = on => { const b = ears[3]; if (!b || !v.undo || on === (tl.ear === "old")) return; if (on && (flow.hidden || flow.paused) && go) { tl.ear = "old"; earAt(); go.click(); } else (on ? b : ears[0]).click(); };
    // Den nächstgelegenen Schnitt dorthin holen, wo man gerade angehalten hat. Es zählt nur, was in der Zeitleiste zu sehen ist: So bestimmt der Zoom, wie weit es reicht, und nichts rückt ungesehen
    const fetchCut = () => { const t = Math.round((!flow.hidden && !flow.paused ? st.now() ?? tl.at : tl.at) * 1000) / 1000, c = v.cuts.length ? v.cuts.reduce((a, b) => Math.abs(b.t - t) < Math.abs(a.t - t) ? b : a) : null, far = c ? Math.abs(c.t - t) : 0, say = x => outSaid.replaceChildren(x);
      if (!c) return say("Dieser Film hat keinen Schnitt."); if (far < .002) return say("Hier ist schon ein Schnitt."); if (c.t < tl.a || c.t > tl.b) return say(`Hier ist kein Schnitt zu sehen. Der nächste ist ${Math.round(far)} s entfernt, zoome heraus, um ihn zu holen.`);
      if (c.least !== undefined && (t < c.least - .001 || t > c.most + .001)) return say("So weit reicht der Ton dieses Stücks nicht.");
      tl.sel = null; outSaid.replaceChildren(); act("move", { cut: c.i, at: c.t, t }, t); };
    // Halbes Tempo: So sieht man leichter, ob Lippen und Schläge zum Ton passen. Die Stimmen bleiben gleich hoch, am Film ändert sich nichts
    const slowly = () => { const on = flow.defaultPlaybackRate === 1; flow.defaultPlaybackRate = flow.playbackRate = on ? .5 : 1; if (go) { on ? go.dataset.slow = "½" : delete go.dataset.slow; } };
    studioKeys = { room, slow: () => { slowly(); }, fetch: () => { fetchCut(); }, was: () => { wasOn(true); }, wasOff: () => wasOn(false), ...Object.fromEntries(toolBtns.map(b => ["tool" + b.dataset.tool[0].toUpperCase() + b.dataset.tool.slice(1), () => b])), split: () => { splitAt(Math.round(tl.at * 1000) / 1000); }, ref: () => acts[0], dub: () => acts[1], hush: () => acts[2], note: () => { bookmark.click(); }, wrong: () => v.can_anchor ? other : null, split2: () => canSplit ? splitBtn : null, meter: () => go ? vu.pull : null, time: () => clockBtn, back: () => frame(-1), ahead: () => frame(1), fit: fitIt, ArrowUp: () => cutTo(-1), ArrowDown: () => cutTo(1), show: showIt, near: () => spanBtns[0], mid: () => spanBtns[1], far: () => spanBtns[2], all: () => allBtn, copy: copyIt, paste: () => pasteBtns[0], mix: () => pasteBtns[1], remove: () => { const c = clipNow(); if (c) dropClip(c); else if (tl.sel) hushIt(); }, cutout: () => v.gone && tl.sel ? cutOut() : null, earNew: () => ears[0], earRef: () => ears[1], earAdj: () => ears[2], Escape: () => { if (tour) tourEnd("Beendet."); else if (tool() !== "pick") { setTool("pick"); aimOff(); } }, next: () => tour ? tourGo(1) : step(1), prev: () => tour ? tourGo(-1) : step(-1), undo: () => undo, redo: () => redo, slipLeft: () => slip(-.04), slipRight: () => slip(.04), loop: () => go ? again : null, in: () => zoom(.5), out: () => zoom(2), ArrowLeft: () => goTo(tl.at - 5), ArrowRight: () => goTo(tl.at + 5) };
    // Bild und Regler bekommen die Höhe, die neben Werkzeugen und Spuren übrig bleibt: So ist alles ohne Rollen zu sehen
    const fit = () => { if (!room.isConnected) return; const pic = room.querySelector(".screen"), stage = room.firstElementChild, lanes = room.querySelector(".tl-key"), above = room.getBoundingClientRect().top + scrollY, below = lanes.getBoundingClientRect().bottom - stage.getBoundingClientRect().bottom + (document.body.classList.contains("popped") ? 0 : pic.parentElement.offsetHeight - pic.offsetHeight);
      // Ist das Bild schon so breit wie möglich, bleibt Höhe übrig. Die bekommen die Tonspuren
      const all = Math.max(200, Math.floor(innerHeight - above - (below - (room.spare || 0)) - 8)), set = (k, n) => room.style.setProperty(k, `${n}px`); set("--high", all);
      const left = document.body.classList.contains("popped") ? 0 : all - Math.max(pic.offsetHeight, 460);          // so viel brauchen Karte und Regler daneben
      room.spare = left > 14 && matchMedia("(min-width: 64.01rem)").matches ? Math.min(180, left - 2) : 0; set("--spare", room.spare); set("--high", all - room.spare); snug(); }; room.fit = fit;
    if (window.ResizeObserver) { new ResizeObserver(() => { if (tl) scale(ticks, tl.a, tl.b); fit(); }).observe(ticks); const seen = new ResizeObserver(fit); for (const x of [".toolbar", ".lanes", ".tl-key"]) seen.observe(room.querySelector(x)); seen.observe(document.querySelector(".top")); }
    const resized = () => room.isConnected || !room.dataset.shown ? fit() : removeEventListener("resize", resized); addEventListener("resize", resized); setTimeout(() => { room.dataset.shown = 1; fit(); });
    setTool(tl.tool || "pick"); document.addEventListener("keyschanged", () => { if (room.isConnected) setTool(tl.tool || "pick"); }); undoAt(); drawWhole(); mark(); setTimeout(() => { attempt(load)(); look(); if (tl.caps || localStorage.getItem("captions") === "on") capsGo(); });
    return room;
  }
  const box = h("details", { className: "spot tlbox", open: tl.open || false }, h("summary", {}, "Zeitleiste: hineinzoomen, anhören, Bereiche ändern"),
    h("div", { className: "tl-bar" }, h("div", { className: "seg", role: "group", "aria-label": "Ausschnitt" }, btn("◀", () => view(tl.a - (tl.b - tl.a) * .7, tl.b - (tl.b - tl.a) * .7), "Früher"), btn("−", () => zoom(2), "Verkleinern"), btn("Ganzer Film", () => view(0, v.dur)),
      btn("+", () => zoom(.5), "Vergrößern"), btn("▶", () => view(tl.a + (tl.b - tl.a) * .7, tl.b + (tl.b - tl.a) * .7), "Später")), range, h("div", { className: "row" }, h("label", { className: "row" }, "Gehe zu", goto), btn("Los", jump, "Zu dieser Zeit springen"))),
    v.frames.ref ? strips.ref : null, h("div", { className: "tl-wrap" }, svg, ticks, here, h("span", { className: "tl-name" }, v.ref_name), h("span", { className: "tl-name low" }, v.adj_name)), v.frames.adj ? strips.adj : null,
    h("ul", { className: "tl-key" }, key("k-on", "zu hören"), key("k-off", "nicht zu hören"), v.checks.length ? key("k-check", "offene Stelle") : null, guess.length ? key("k-near", "ungemessen, bitte anhören") : null,
      v.pieces.some(s => s.trust === "picture") ? key("k-pic", "nur nach dem Bild gelegt") : null, v.anchors.length ? key("k-own", "von dir festgelegt") : null, inset.length ? key("k-level", "Lautstärke, zum Ziehen") : null),
    h("div", { className: "desk" }, h("section", { className: "bench" }, h("h3", {}, "Anhören"), h("p", { className: "at" }, h("strong", {}, place)), about, h("div", { className: "row" }, go, see, hear, bookmark), flow, film, told, shots),
      h("section", { className: "bench" }, h("h3", {}, "Ändern"), empty, chosen)));
  box.addEventListener("toggle", () => { tl.open = box.open; if (box.open) { mark(); attempt(load)(); } });
  if (window.ResizeObserver) new ResizeObserver(() => tl && scale(ticks, tl.a, tl.b)).observe(ticks);
  mark();
  return box;
}
// ---- Satzliste: was wird wann gesagt, im Original und in der Synchronfassung? Ein Satz lässt sich ohne Umweg verschieben
let sl = null;
function sentences(p, room) {
  sl ||= { open: false, at: 0, odd: false, text: false, data: null };
  const body = h("div", {}), said = h("p", { className: "soft", role: "status" });
  const load = attempt(async () => {
    said.textContent = sl.text ? "Die Sätze werden mitgeschrieben, das dauert einige Sekunden …" : "Wird geladen …";
    sl.data = await get("sentences", { at: sl.at, odd: sl.odd ? 1 : "", text: sl.text ? 1 : "" });
    draw();
  });
  const inRoom = () => studioKeys?.room.isConnected && studioKeys.room.offsetParent ? studioKeys : null, show = r => inRoom()?.show(r.a, r.b);
  const move = (r, by) => attempt(async () => { p.view = await post("anchor_set", { a: r.a, b: r.b, d: r.d + by, around }); sl.data = null; drawAttention(p, true); })();
  const draw = () => {
    const d = sl.data;
    if (!d) return;
    said.textContent = d.total ? `Satz ${d.first + 1} bis ${d.first + d.rows.length} von ${d.total}` : sl.odd ? "Keine auffälligen Sätze. Ohne den Haken siehst du alle." : "Kein gesprochener Satz gefunden.";
    body.replaceChildren(h("ol", { className: `sentences${inRoom() ? " jump" : ""}` }, ...d.rows.map(r => h("li", { className: r.state, onclick: e => { if (inRoom() && !e.target.closest("button")) show(r); } }, h("div", { className: "row" }, h("strong", {}, clock(r.a, true)),
      h("span", {}, { good: "sitzt", early: `setzt ${Math.abs(r.gap).toFixed(1).replace(".", ",")} s zu früh ein`, late: `setzt ${Math.abs(r.gap).toFixed(1).replace(".", ",")} s zu spät ein`, missing: "Stimme fehlt", orig: `läuft auf ${p.view.ref_name}`, hand: "von Hand zugeordnet" }[r.state])),
      sl.text ? h("dl", {}, h("dt", {}, p.view.ref_name), h("dd", {}, r.ref || "–"), h("dt", {}, p.view.adj_name), h("dd", {}, r.adj || "–")) : null,
      h("div", { className: "row" }, inRoom() ? h("button", { type: "button", title: "Springt in der Zeitleiste dorthin und spielt den Satz", onclick: () => show(r) }, "▶ Zeigen") : sound("Anhören", (r.a + r.b) / 2), ...(r.b - r.a >= .3 ? [["−0,5 s", .5], ["−0,1 s", .1], ["+0,1 s", -.1], ["+0,5 s", -.5]].map(([t, by]) =>
        h("button", { type: "button", title: by > 0 ? "Früher einsetzen" : "Später einsetzen", onclick: () => move(r, by) }, t)) : []),
        r.gap && ["early", "late"].includes(r.state) ? h("button", { type: "button", onclick: () => move(r, r.gap) }, "Einsatz angleichen") : null,
        h("button", { type: "button", className: "quiet", onclick: attempt(() => openAnchor(p, r.a, Math.min(r.b, r.a + 60))) }, "Andere Stelle suchen"))))));
  };
  const turn = by => { sl.at = Math.max(0, sl.at + by); load(); };
  const tick = (key, label) => h("label", { className: "row" }, h("input", { type: "checkbox", checked: sl[key], onchange: e => { sl[key] = e.target.checked; if (key === "odd") sl.at = 0; load(); } }), label);
  const box = h(room ? "section" : "details", { className: room ? "sent-room" : "spot", open: sl.open }, room ? null : h("summary", {}, "Satzliste: jeden Satz einzeln prüfen und verschieben"),
    h("p", { className: "soft" }, room ? "Klick auf einen Satz springt in der Zeitleiste hin und spielt ihn. Kleine Unterschiede sind normal, eine Übersetzung ist selten gleich lang." : "Verglichen wird, wann in beiden Fassungen jemand zu sprechen beginnt. Kleine Unterschiede sind normal, eine Übersetzung ist selten gleich lang."),
    h("div", { className: "row ticks-row" }, tick("odd", "Nur auffällige"), tick("text", "Mit Text"), takeAlong(), h("button", { type: "button", onclick: () => turn(-20) }, "Frühere"), h("button", { type: "button", onclick: () => turn(20) }, "Spätere"), said), body);
  if (!room) box.addEventListener("toggle", () => { sl.open = box.open; if (box.open && !sl.data) load(); });
  if (sl.open) sl.data ? draw() : load();
  return box;
}
// ---- Von Hand zuordnen: Bild der Referenz mit dem Ton einer anderen Stelle ansehen, vergleichen, übernehmen
let around = false;
const takeAlong = () => h("label", { className: "row", title: "Ungemessene Stücke daneben rücken um dieselbe Zeit mit, bis zur nächsten gemessenen Stelle" }, h("input", { type: "checkbox", checked: around, onchange: e => { around = e.target.checked; } }), "Ungemessene Stücke daneben mitnehmen");
let anc = null, ancNo = 0, ancUrl = null;
const parseClock = s => s.trim().replace(",", ".").split(":").reduce((n, x) => n * 60 + Number(x), 0);
const WHY = { sound: "Gleiche Geräusche", now: "Wie jetzt", speech: "Gleicher Sprechrhythmus", picture: "Gleiches Bild", meaning: "Gleiche Bedeutung", near: "Wie ein Stück in der Nähe", own: "Eigene Einstellung", said: "Hier wird es gesagt" };
async function openAnchor(p, t, end) {
  spotOff(); anc = { ...end ? { a: t, b: end } : await get("anchor_at", { t }), items: null, sel: 0 };
  if (rv) rv.tool = rv.run ? "spots" : "lines";
  drawAttention(p, true);
  $("anchor")?.scrollIntoView({ block: "start" });
  await findAnchor(p);
}
// Hier stimmt's nicht: rund um die Abspielstelle messen. Jeder Vorschlag bringt mit, von wo bis wo er gilt
const spotOff = () => { for (const x of document.querySelectorAll(".spotvid")) { x.onended = null; x.pause(); x.remove(); } };
async function openSpot(p, t, span) {
  document.querySelector(".studio video.flow")?.pause(); if (player) player.pause();
  anc = { spot: true, t, span, a: span?.[0] ?? t, b: span?.[1] ?? t, items: null, sel: 0 }; if (rv) rv.tool = "here"; drawAttention(p, true); await findSpot(p);
}
async function findSpot(p, far) {
  const no = ++ancNo, { t, span } = anc; anc.items = null; fillAnchor(p); let r;
  try { r = await get("spot_find", { t, ...span ? { a: span[0], b: span[1] } : {}, ...far ? { far: 1 } : {} }); } catch (e) { if (no === ancNo && anc) { anc = null; rv.extra = false; drawAttention(p, true); } throw e; }
  if (no !== ancNo || !anc) return;
  const x = r.items[0] || { a: Math.max(r.piece[0], t - 3), b: Math.min(r.piece[1], t + 3) };
  anc.items = [{ d: r.d, why: ["now"], a: x.a, b: x.b }, ...r.items]; anc.sel = r.items.length ? 1 : 0; Object.assign(anc, { far: !!far, fits: r.fits, nowSrc: r.now_src }, { a: x.a, b: x.b }); fillAnchor(p);
}
async function findAnchor(p, far) {
  if (anc.spot) return findSpot(p, far);
  const no = ++ancNo;
  anc.items = null; fillAnchor(p);
  const r = await get("anchor_find", { a: anc.a, b: anc.b, ...far ? { far: 1 } : {} });
  if (no !== ancNo || !anc) return;
  anc.items = r.items; anc.sel = 0; anc.none = false; anc.far = !!far; anc.nowSrc = r.now_src;
  fillAnchor(p);
}
// Ein Wort in der ganzen Fassung suchen. Beim ersten Mal wird sie dafür mitgeschrieben
async function findSaid(p, text) {
  if (!text.trim()) throw new Error("Gib ein Wort oder einen Satz ein.");
  const no = ++ancNo, was = anc.items; anc.say = text; anc.items = null; anc.wait = "Das Gesagte wird durchsucht. Beim ersten Mal wird dafür der ganze Ton mitgeschrieben, das dauert einige Minuten."; fillAnchor(p); let r;
  try { r = await get("anchor_say", { a: anc.a, b: anc.b, text }); } catch (e) { if (no === ancNo && anc) { anc.items = was; anc.wait = ""; fillAnchor(p); } throw e; }
  if (no !== ancNo || !anc) return;
  anc.wait = ""; anc.items = [was[0], ...r.items]; anc.sel = r.items.length ? 1 : 0; anc.none = !r.items.length; if (r.items[0]) anc.b = r.items[0].b; fillAnchor(p);
}
function anchorBox(p) {
  const v = p.view, time = h("input", { type: "text", size: 9, placeholder: "0:19:33", "aria-label": "Zeit im Film" });
  const go = attempt(async () => { const t = parseClock(time.value); if (!time.value || Number.isNaN(t)) throw new Error("Gib die Zeit im Film an, zum Beispiel 0:19:33."); await openAnchor(p, t); });
  time.addEventListener("keydown", e => { if (e.key === "Enter") { e.preventDefault(); go(); } });
  return h("div", { className: "spot" }, h("h3", {}, "Von Hand zuordnen"),
    h("p", { className: "soft" }, "Liegt ein Satz falsch, suchst du hier seine richtige Stelle. DubSplice macht Vorschläge, du siehst sie im Film."),
    ...v.anchors.map(k => h("div", { className: "row" }, h("strong", {}, `${clock(k.a, true)} bis ${clock(k.b, true)}`), h("span", {}, k.d === null ? `immer ${v.ref_name}` : "von Hand zugeordnet"),
      k.d === null ? null : h("button", { type: "button", onclick: attempt(() => openAnchor(p, (k.a + k.b) / 2)) }, "Ändern"),
      h("button", { type: "button", className: "quiet", onclick: attempt(async () => { p.view = await post("anchor_drop", { a: k.a }); drawAttention(p, true); }) }, "Zurücknehmen"))),
    v.can_anchor ? h("div", { className: "row" }, h("label", { className: "row" }, "Stelle im Film", time), h("button", { type: "button", onclick: go }, "Satz suchen")) : null,
    h("div", { id: "anchor", className: "anchor", hidden: !anc }));
}
function fillAnchor(p) {
  const box = $("anchor");
  if (!box) return;
  box.hidden = !anc;
  if (!anc) return box.replaceChildren();
  const edge = (k, name) => h("label", { className: "row" }, name, h("input", { type: "text", size: 9, value: clock(anc[k], true), onchange: attempt(async e => {
    const t = parseClock(e.target.value);
    if (Number.isNaN(t)) throw new Error("Zeit bitte wie 0:19:33,5 angeben.");
    anc[k] = t; if (!anc.spot) return findAnchor(p); if (anc.items) anc.items[anc.sel][k] = t; fillAnchor(p); }) }));
  const cur = anc.items?.[anc.sel], base = anc.items?.[0].d;
  const big = anc.spot && studioKeys?.room.isConnected && !document.body.classList.contains("popped") ? studioKeys.room.querySelector(".screen") : null; spotOff();
  const video = h("video", { controls: !big, playsInline: true, className: big ? "spotvid" : "" }), run = running();
  // Vorher: der jetzige Schnittplan. Nachher: mit dem gewählten Vorschlag. Beides läuft direkt nacheinander, damit man den Unterschied hört
  const clips = anc.clips ??= new Map(), clip = d => { const k = `${anc.a} ${anc.b} ${d}`; if (!clips.has(k)) { const c = get("anchor_clip", { a: anc.a, b: anc.b, ...d === null ? {} : { d }, ...anc.spot ? { at: anc.t } : {} }); clips.set(k, c); c.catch(() => clips.delete(k)); } return clips.get(k); };
  const heard = (anc.spot ? [["old", "Vorher"], ["new", "Nachher"], ["both", "Nacheinander"]] : [["old", "Vorher (V)"], ["new", "Nachher (N)"], ["both", "Beides nacheinander (B)"]]).map(([k, t]) => h("button", { type: "button", "aria-pressed": "false", onclick: () => show(k) }, t));
  const show = attempt(async (how = "new") => {
    const no = ++ancNo, first = how !== "new";
    heard.forEach((b, i) => b.setAttribute("aria-pressed", String(["old", "new", "both"][i] === how)));
    note.textContent = "Vorschau wird gerechnet …"; video.pause();
    let b, after;
    try { [b, after] = await Promise.all([clip(first ? null : cur.d), how === "both" ? clip(cur.d) : null]); } catch (e) { if (no === ancNo) note.textContent = e.message; return; }
    if (no !== ancNo) return;
    if (big) { big.append(video); video.hidden = false; }
    const start = (x, text) => { URL.revokeObjectURL(ancUrl); video.src = ancUrl = URL.createObjectURL(x); note.textContent = text; return video.play().catch(() => {}); };
    if (player) player.pause();
    const over = () => { if (big) video.hidden = true; };
    video.onended = after ? () => { video.onended = over; if (no === ancNo) start(after, "Nachher"); } : over;
    await start(b, first ? "Vorher" : "Nachher");
  });
  const pickIt = i => { anc.sel = i; if (anc.items[i].why === "said") anc.b = anc.items[i].b; if (anc.spot) Object.assign(anc, { a: anc.items[i].a, b: anc.items[i].b }); fillAnchor(p); };
  const nudge = x => { const d = cur.d + x, own = { d, why: "own", score: null, a: anc.a, b: anc.b };
    if (cur.why === "own") anc.items[anc.sel] = own; else anc.sel = anc.items.push(own) - 1;
    fillAnchor(p); };
  const far = d => { const x = d - base; return Math.abs(x) < .005 ? "" : `${Math.abs(x).toFixed(2).replace(".", ",")} s ${x > 0 ? "weiter hinten" : "weiter vorn"} in der anderen Fassung`; };
  const note = h("p", { className: "soft", role: "status" });
  const moves = x => Math.abs(x.d - base) < .005 ? "" : (n => x.d > base ? `Ton ${n} früher` : `Ton ${n} später`)(`${Math.abs(x.d - base).toFixed(2).replace(".", ",")} s`);
  const settle = async (kind, ask, more = {}) => {
    const { a, b, spot, t } = anc;
    if (spot) { p.view = await ask(a, b); spotOff(); anc = null; ancNo++; rv.extra = false; video.pause(); drawAttention(p, true); if (localStorage.getItem("editorplay") === "on") setTimeout(() => studioKeys?.show(Math.max(0, t - 3), Math.min(p.view.dur, t + 5)), 60); return; }
    p.view = await ask(a, b); anc = null; ancNo++; if (rv?.found || run) rv.tool = "spots";
    if (run) return nextGap(p, 1);
    const q = questions(p).find(q => !decision(p, q) && q.b >= a - 1 && q.a <= b + 1); if (q) decide(p, q, kind, { a, b, ...more }); else drawAttention(p, true); };
  const take = attempt(() => settle("anchor", (a, b) => post("anchor_set", { a, b, d: cur.d, around })));
  // Statt einer anderen Stelle einfach die andere Sprache für diesen Satz
  const instead = p.view.editable && anc.items ? h("div", { className: "row" }, h("span", { className: "soft" }, "Oder ohne Suche:"), ...[["en", p.view.ref_name], ["de", p.view.adj_name]].filter(([k]) => k !== anc.nowSrc).map(([k, name]) =>
    h("button", { type: "button", onclick: attempt(() => settle(k, (a, b) => post("edit", { a, b, what: "src", src: k }), { was: anc.nowSrc })) }, `Hier ${name} nehmen`)), h("button", { type: "button", onclick: attempt(async () => { if (await calmReady(p.view, null)) await settle("calm", (a, b) => post("edit", { a, b, what: "src", src: "calm" }), { was: anc.nowSrc }); }) }, `${p.view.ref_name} ohne Stimme`)) : null;
  anc.keys = !cur ? { escape: () => endGaps(p), w: () => nextGap(p, 1, true) } : { v: () => show("old"), n: () => show("new"), b: () => show("both"), enter: take, w: () => nextGap(p, 1, true), z: () => nextGap(p, -1), escape: () => endGaps(p), ...Object.fromEntries(anc.items.slice(0, 9).map((x, i) => [i + 1, () => pickIt(i)])) };
  const nudges = () => h("div", { className: "row" }, ...[[-1, "1 s"], [-.1, "0,1 s"], [-.04, "1 Bild"]].map(([x, t]) => h("button", { type: "button", onclick: () => nudge(-x) }, `Ton ${t} früher`)),
    ...[[.04, "1 Bild"], [.1, "0,1 s"], [1, "1 s"]].map(([x, t]) => h("button", { type: "button", onclick: () => nudge(-x) }, `Ton ${t} später`)));
  if (anc.spot) {
    const more = h("details", { className: "more", open: anc.more || false }, h("summary", {}, "Genauer einstellen"), h("div", { className: "row" }, edge("a", "Von"), edge("b", "bis")), nudges(), instead || "",
      h("div", { className: "row" }, anc.far ? null : h("button", { type: "button", className: "quiet", title: "Bis zwei Minuten davor und danach", onclick: attempt(() => findAnchor(p, true)) }, "Weiter weg suchen"), h("button", { type: "button", className: "quiet", title: "Sucht nur diesen einen Satz, auch nach der Bedeutung", onclick: attempt(() => openAnchor(p, anc.t)) }, "Nur diesen Satz suchen")));
    more.addEventListener("toggle", () => { if (anc) anc.more = more.open; });
    box.replaceChildren(...!anc.items ? [h("p", { className: "soft", role: "status" }, "Geräusche, Stimmen und Bild werden verglichen …")] : [h("div", { className: "spot-pick" },
      h("ul", { className: "picks" }, ...anc.items.map((x, i) => h("li", {}, h("label", {}, h("input", { type: "radio", name: "anc", checked: i === anc.sel, onchange: () => pickIt(i) }), h("span", {}, h("strong", {}, i ? moves(x) || WHY.own : anc.nowSrc === "en" ? `${p.view.adj_name} mit dem Versatz daneben` : WHY.now),
        i ? h("span", { className: "soft" }, `${clock(x.a, true)} bis ${clock(x.b, true)}, ${[x.why].flat().map(k => WHY[k]).join(", ")}`) : anc.fits ? h("span", { className: "soft" }, "Die Messung spricht für diese Lage") : ""))))),
      h("div", { className: "field" }, big ? "" : video, h("div", { className: "seg", role: "group", "aria-label": "Anhören" }, ...heard), h("button", { type: "button", className: "primary", disabled: !anc.sel, onclick: take }, "Diese Stelle nehmen"), note)),
      anc.items.length === 1 ? h("p", { className: "soft" }, anc.fits ? "Nichts Besseres gefunden. Klingt es trotzdem falsch, verschiebe den Ton unter „Genauer einstellen“." : "Nichts Passendes gefunden. Vielleicht fehlt die Stelle in dieser Fassung: Suche weiter weg oder nimm den anderen Ton.") : "", more]);
    if (cur) show(); return;
  }
  box.replaceChildren(run ? h("div", { className: "row" }, h("strong", {}, `Lücke ${rv.run.at + 1} von ${rv.spots.length}`), h("span", { className: "soft" }, "Tasten: 1 bis 9 wählt einen Vorschlag, Eingabe übernimmt ihn, W geht weiter"), !cur ? h("button", { type: "button", className: "quiet", onclick: () => endGaps(p) }, "Beenden (Esc)") : "") : "",
    h("div", { className: "row" }, edge("a", "Von"), edge("b", "bis")), instead || "",
    !anc.items ? h("p", { className: "soft", role: "status" }, anc.wait || "Passende Stellen werden gesucht …") : h("div", { className: "anchor-grid" },
      h("div", { className: "field" }, h("ul", { className: "picks" }, ...anc.items.map((x, i) => h("li", {}, h("label", {}, h("input", { type: "radio", name: "anc", checked: i === anc.sel, onchange: () => pickIt(i) }),
        h("span", {}, h("strong", {}, i === 0 && anc.nowSrc === "en" ? `${p.view.adj_name} mit dem Versatz daneben` : x.why === "said" ? h("span", { "data-own": "" }, `„${x.text}“`) : WHY[x.why]), h("span", { className: "soft" }, x.why === "said" ? ` bei ${clock(x.at, true)}` : " " + far(x.d))))))),
        anc.none ? h("p", { className: "soft" }, "Das wird nirgends gesagt. Versuche nur den Anfang des Wortes.") : anc.items.length === 1 ? h("p", { className: "soft" }, "Keine Vorschläge gefunden. Verschiebe den Ton mit den Knöpfen.") : null,
        anc.far ? null : h("button", { type: "button", className: "quiet", title: "Bis zwei Minuten davor und danach", onclick: attempt(() => findAnchor(p, true)) }, "Weiter weg suchen"),
        h("form", { className: "row", onsubmit: attempt(e => { e.preventDefault(); return findSaid(p, e.target.elements[0].value); }) }, h("input", { type: "text", value: anc.say || "", placeholder: "Wort oder Satz", "aria-label": "Wort oder Satz", size: 16 }),
          h("button", { title: `Sucht in der ganzen Fassung, wo es gesagt wird. So lässt sich ein fehlender Satz aus vorhandenen Wörtern setzen` }, "Gesagtes suchen")),
        nudges()),
      h("div", { className: "field" }, video, h("div", { className: "row" }, h("span", { className: "seg", role: "group", "aria-label": "Anhören" }, ...heard), note), h("div", { className: "row" }, h("button", { type: "button", className: "primary", onclick: take }, "Diese Stelle nehmen"),
        ...run ? [h("button", { type: "button", onclick: () => nextGap(p, 1, true) }, "Weiter ohne Änderung (W)"), rv.run.at ? h("button", { type: "button", onclick: () => nextGap(p, -1) }, "Zurück (Z)") : null].filter(Boolean) : [takeAlong()],
        h("button", { type: "button", className: "quiet", onclick: () => run ? endGaps(p) : (anc = null, ancNo++, fillAnchor(p)) }, run ? "Beenden (Esc)" : "Schließen")))));
  if (cur) show();
}
// Strg und Mausrad zoomt im Editor immer die Zeitleiste, nie die ganze Seite
document.addEventListener("wheel", e => { const room = studioKeys?.room; if (!(e.ctrlKey || e.metaKey) || e.defaultPrevented || !room?.isConnected || !room.offsetParent || document.querySelector("dialog[open]")) return; room.wheel(e, false); }, { passive: false });
// Alle Lücken in einem Durchgang: Nach jeder Entscheidung öffnet sich die nächste, ihre Vorschläge laufen gleich los
const running = () => !!(rv?.run && anc);
const closed = (v, [a, b]) => v.anchors.some(k => k.a < b && k.b > a);
// Für die Suche reicht höchstens eine Minute, längere Lücken kommen in Teilen dran
const inParts = list => list.flatMap(([a, b]) => { const n = Math.ceil((b - a) / 60), w = (b - a) / n; return Array.from({ length: n }, (_, i) => [a + i * w, a + (i + 1) * w]); });
const joined = list => list.reduce((l, [a, b]) => { const n = l.at(-1); if (n && a - n[1] < .5) n[1] = b; else l.push([a, b]); return l; }, []);
const gapsOf = v => inParts(joined(v.segs.filter(s => s.src !== "de" && s.src !== "alt" && s.b - s.a >= 1.5 && !(v.songs || []).some(([a, b]) => a < s.b - .5 && b > s.a + .5)).map(s => [s.a, s.b])));
function zoomTo(v, [a, b]) { const half = Math.max(12, (b - a) * .8); tl = { ...tl, a: Math.max(0, a - half), b: Math.min(v.dur, b + half), sel: [a, Math.min(b, v.dur)], at: a, open: true }; }
const startGaps = p => { rv.run = { at: -1, skip: new Set() }; const n = rv.spots.findIndex(x => !closed(p.view, x)); rv.run.at = Math.max(0, n); return openGap(p); };
const openGap = attempt(p => { const x = rv.spots[rv.run.at]; zoomTo(p.view, x); return openAnchor(p, ...x); });
function nextGap(p, by, skip) {
  if (skip) rv.run.skip.add(rv.run.at);
  let n = rv.run.at + by;
  while (by > 0 && n < rv.spots.length && closed(p.view, rv.spots[n])) n++;
  if (n < 0) return;
  if (n >= rv.spots.length) return endGaps(p);
  rv.run.at = n; openGap(p);
}
function endGaps(p) { rv.run = null; anc = null; ancNo++; rv.tool = "spots"; if (player) player.pause(); drawAttention(p, true); }
document.addEventListener("keydown", e => {
  if (!running() || e.ctrlKey || e.metaKey || e.altKey || e.target.matches("input[type=text], textarea, select") || e.key === "Enter" && e.target.matches("button, a, summary")) return;
  const f = anc.keys?.[e.key.toLowerCase()];
  if (f) { e.preventDefault(); e.stopPropagation(); f(); }
}, true);
// Eine Frage nach der anderen: ansehen, anhören, antworten. Alles andere steht zugeklappt darunter
let rv = null;
// Auf Hundertstel genau, sonst sähe man einzelne Bilder nicht
const clockFine = t => { const n = Math.round(t * 100); return clock(Math.floor(n / 100)) + clock(.1, true).replace(/^.*(\D)\d$/, "$1") + String(n % 100).padStart(2, "0"); };
// Befunde in einfachen Worten: [was auffällt, was es heißt]. Die genauen Sätze stehen weiter im Protokoll
function easy(v, title, detail = "") {
  const de = v.adj_name, en = v.ref_name, comma = x => x.replace(/(\d)\.(\d)/g, "$1,$2"), pic = /Bild(?:-Übereinstimmung)? (\d+) %/.exec(detail)?.[1], ton = /Ton-Übereinstimmung (\d+) %/.exec(detail)?.[1], rate = pic && ton ? `Übereinstimmung mit dem Original: Bild ${pic} %, Ton ${ton} %.` : "";
  title = title.replace(/\.$/, "");
  if (/^Die Fassung .+ eigenen Ton \(gebraucht /.test(title)) return [`${de} passt hier nicht zum Film`, "Weder Bild noch Geräusche stimmen überein, darum läuft hier das Original."];
  if (/^Diese Szene fehlt in der Fassung/.test(title)) return [title, ""];
  if (/^Hier bestätigt lange nichts/.test(title)) return ["Nicht sicher, ob der Ton hier sitzt", "Es wird gesprochen, aber kein gemeinsames Geräusch bestätigt es. Falsch muss das nicht sein, kurz anhören genügt."];
  if (/^Im Original wird hier gesprochen/.test(title)) return ["Hier könnte ein Satz fehlen", `In ${en} wird gesprochen, in ${de} nicht.`];
  const late = /^Dialog \(.+\) vermutlich um ([\d,]+) s zu (spät|früh)(?:, (\d+) Sätze)?/.exec(title);
  if (late) return [late[2] === "spät" ? `Der Dialog kommt vermutlich ${late[1]} s zu spät` : `Der Dialog kommt vermutlich ${late[1]} s zu früh`, late[3] ? `${late[3]} Sätze passen dem Sinn nach erst mit dieser Verschiebung.` : ""];
  if (/^Hier läuft derselbe Satz/.test(title)) return ["Derselbe Satz kommt zweimal", "Einer von beiden ist vermutlich zu viel."];
  if (title === "Das Bild passt nicht zur Referenz") return ["Das Bild passt nicht zum Original", "Der Ton könnte zu einer anderen Szene gehören."];
  if (title === "Der Wechsel liegt mitten in Sprache") return ["Der Schnitt liegt mitten im Satz", "Fehlt ein Wort, die Kante auf der Zeitleiste ziehen."];
  if (title === "Abschnitt passt nicht sicher" && /davor und danach passt alles/.test(detail)) return ["Das Bild passt hier nicht", "Davor und danach stimmt alles, die Fassung läuft also vermutlich durch."];
  if (title === "Abschnitt passt nicht sicher" && /Ton passt auch nicht/.test(detail)) return ["Bild und Ton passen hier nicht", rate];
  if (title === "Abschnitt passt nicht sicher" && /evtl. andere Bildfassung/.test(detail)) return ["Der Ton passt, das Bild nicht", "Vielleicht ist das Bild anders geschnitten."];
  const end = /^Die (ersten|letzten) ([\d.]+) s/.exec(detail); if (end) return end[1] === "ersten" ? ["Der Filmanfang passt nicht", `Die ersten ${comma(end[2])} s stimmen nicht überein, oft ist es ein anderes Studio-Logo.`] : ["Das Filmende passt nicht", `Die letzten ${comma(end[2])} s stimmen nicht überein.`];
  return [title, detail && detail !== title ? comma(detail) : ""];
}
function questions(p) {
  const v = p.view, now = [...v.checks.map(c => ({ key: "c" + c.id, a: c.a, b: c.b, t: (c.a + c.b) / 2, title: c.title, text: c.detail, check: c, minor: !!c.minor, w: 60 + Math.min(40, c.b - c.a) })),
    // Zwei Befunde am selben Zeitpunkt sind eine Frage. Sonst erledigte eine Antwort den zweiten ungesehen mit
    ...[...v.spots.reduce((m, s) => { const x = { key: "s" + s.t, a: s.t, b: s.b ?? s.t, t: s.t, title: s.why.replace(/\.$/, ""), w: s.w || 0, sure: s.sure, habit: s.habit, minor: !!s.minor, fix: s.fix }, o = m.get(x.key);
      return m.set(x.key, !o ? x : { ...o, b: Math.max(o.b, x.b), title: o.title === x.title ? o.title : `${o.title}. ${x.title}`, w: Math.max(o.w, x.w), sure: o.sure || x.sure, habit: o.habit || x.habit, minor: o.minor && x.minor, fix: o.fix || x.fix }); }, new Map()).values()]];
  // Eine beantwortete Stelle fällt nach der Änderung oft nicht mehr auf. Sie bleibt trotzdem in der Liste, sonst ließe sich die Antwort nicht mehr ansehen
  const known = new Set(now.map(q => q.key)), kept = rv ? [...rv.said].filter(([k, x]) => !known.has(k) && x.kind !== "check").map(([key, x]) => ({ key, a: x.t, b: x.t, t: x.t, title: x.title })) : [];
  // Kurze und unsichere Stellen: Meist fehlt der Satz schon in der Synchronfassung, daran lässt sich nichts ändern. Gefragt wird nur auf Wunsch
  return [...now.filter(q => !q.minor || rv?.minor || rv?.said.has(q.key)), ...kept].sort((x, y) => x.t - y.t);
}
const minorOf = v => v.spots.filter(s => s.minor).length + v.checks.filter(c => c.minor).length;
// Welche Stelle kommt als Nächstes? Nach der Zeit oder das Wichtigste zuerst, Zurückgestelltes am Schluss
function upcoming(p, all, from) {
  const open = all.map((q, i) => ({ q, i })).filter(x => !decision(p, x.q) && x.i !== from), fresh = open.filter(x => !rv.later.has(x.q.key)), pool = fresh.length ? fresh : open;
  if (!pool.length) return -1;
  return (rv.first ? pool.reduce((a, b) => b.q.w > a.q.w ? b : a) : pool.find(x => x.i > from) || pool[0]).i;
}
// Der Stand liegt auch beim Programm, damit ein zweites Gerät ihn übernimmt. Bis er dort ist, wird nichts Fremdes übernommen
let sending = 0;
function keepRv(p) {
  sessionStorage.setItem(saidStore(p), JSON.stringify({ said: [...rv.said], later: [...rv.later], marks: rv.marks, notes: rv.notes, first: rv.first }));
  sending++; post("stand", { id: p.id, said: [...rv.said], later: [...rv.later], marks: rv.marks, notes: rv.notes }).then(r => { p.view.no = r.no; }).catch(() => {}).finally(() => { sending--; });
}
const takeStand = t => { if (t) Object.assign(rv, { said: new Map(t.said), later: new Set(t.later), marks: [...t.marks], notes: [...t.notes || []] }); };
let lastReview = null;
// Etwas wurde auf dem anderen Gerät entschieden: übernehmen, aber niemanden beim Hören oder Schreiben unterbrechen
function followReview(p) {
  const old = lastReview, v = [...document.querySelectorAll("#attention video, #attention audio")].some(x => !x.paused) || (player && !player.paused), writes = $("attention").contains(document.activeElement) && document.activeElement.matches("input[type=text], textarea, select");
  if (!old || old.id !== p.id || sending || !(p.view.no > old.view.no) || v || writes || anc) return;
  old.view = p.view; takeStand(p.view.stand); drawAttention(old, true);
}
const noMs = t => t.replace(/(\d:\d\d:\d\d)[.,]\d+/g, "$1");          // auf die Sekunde genügt, genauer steht es in der Zeitleiste
const srcAt = (v, t) => (v.segs.find(x => t < x.b) || v.segs[v.segs.length - 1]).src;
const saidStore = p => `said:${p.id}:${p.name}`;
// Was wurde hier entschieden? Gilt nur, solange die Änderung noch in der Spur steht (sie kann zurückgenommen sein)
function decision(p, q) {
  const x = rv.said.get(q.key), v = p.view;
  if (!x) return null;
  if (x.kind === "part") return "Selbst eingeteilt";
  if (x.kind === "calm") return pieceAt(v, (x.a + x.b) / 2)?.calm ? `${v.ref_name} ohne Stimme` : null;
  if (x.kind === "level") return v.spots.some(s => s.t === x.t && s.fix?.db) ? null : "Lautstärke angeglichen";
  if (x.kind === "moved") { const s = pieceAt(v, x.t); return s?.d != null && Math.abs(s.d - x.was) > .01 ? "Verschoben" : null; }
  if (x.kind === "sil") return srcAt(v, (x.a + x.b) / 2) === "sil" ? "Stille" : null;
  if (x.kind === "en" || x.kind === "de") return srcAt(v, x.a === undefined ? x.t : (x.a + x.b) / 2) === x.kind ? `${x.kind === "en" ? v.ref_name : v.adj_name} genommen` : null;
  if (x.kind === "anchor") return x.kept || v.anchors.some(k => k.a < x.b && k.b > x.a) ? "Andere Stelle gewählt" : null;
  return q.check && x.kind === "check" && q.check.opts.find(o => o.key === q.check.choice)?.label || "Passt so";
}
// Was zuletzt entschieden wurde, lässt sich an gleichartigen Stellen wiederholen. how: ok, en, de, calm, skip (Wiederholung weglassen) oder die Wahl eines Prüfpunkts
const howOf = (q, kind, more) => kind === "check" ? q.check && { key: q.check.choice, label: q.check.opts.find(o => o.key === q.check.choice)?.label } : more.skip ? { key: "skip" } : ["ok", "en", "de", "calm"].includes(kind) ? { key: kind } : null;
const canRepeat = (p, q, how) => q.check ? !!q.check.opts.find(o => o.key === how.key) || how.key === "calm" && p.view.editable : how.key === "ok" || p.view.editable && (how.key === "skip" ? !!q.fix && !q.fix.db : how.key === "calm" ? srcAt(p.view, q.t) === "en" : ["en", "de"].includes(how.key) && srcAt(p.view, q.t) !== how.key);
async function repeatAt(p, q, how) {
  const v = p.view, was = srcAt(v, q.t), put = (kind, more = {}) => rv.said.set(q.key, { kind, t: q.t, title: q.title, ...more });
  if (q.check && how.key !== "calm") { const o = q.check.opts.find(o => o.key === how.key); if (o.key !== q.check.choice) p.view = await post("choose", { check: q.check.id, key: o.key }); return put("check"); }
  if (how.key === "ok") return put("ok");
  if (how.key === "skip") { p.view = await post("edit", { a: q.fix.a, b: q.fix.b, what: "src", src: "en" }); return put("en", { a: q.fix.a, b: q.fix.b, was: "de" }); }
  const here = pieceAt(v, q.t), s = how.key === "calm" && here && here.b - here.a >= .3 ? { a: here.a, b: here.b } : v.can_anchor ? await get("anchor_at", { t: q.t }) : { a: Math.max(0, q.t - 1.5), b: Math.min(v.dur, q.t + 1.5) };
  p.view = await post("edit", { a: s.a, b: s.b, what: "src", src: how.key }); put(how.key, { a: s.a, b: s.b, was });
}
function asBefore(p, q, all) {
  const l = rv.last; if (!l || l.title !== q.title || l.key === q.key || decision(p, q) || !canRepeat(p, q, l.how)) return null;
  const v = p.view, name = l.how.label || { ok: "Passt so", en: `Hier ${v.ref_name} nehmen`, de: `Hier ${v.adj_name} nehmen`, calm: `${v.ref_name} ohne Stimme`, skip: "Wiederholung weglassen" }[l.how.key], same = all.filter(x => x.title === q.title && !decision(p, x) && canRepeat(p, x, l.how));
  const run = list => attempt(async e => {
    const b = e.currentTarget; b.disabled = true;
    try { for (const [i, x] of list.entries()) { if (list.length > 1) b.textContent = `${i + 1} von ${list.length} …`; await repeatAt(p, x, l.how); rv.later.delete(x.key); } }
    finally { keepRv(p); if (player) player.pause(); drawAttention(p, true); }
  });
  return h("div", { className: "asbefore" }, h("span", {}, "Bei der letzten gleichartigen Stelle: ", h("strong", {}, name)), h("div", { className: "row" }, h("button", { type: "button", onclick: run([q]) }, "Hier auch"), same.length > 1 ? h("button", { type: "button", onclick: run(same) }, `Bei allen ${same.length} offenen`) : null));
}
// Notizen: stehen bei der Stelle, kommen ins Projekt und gehen beim Einschicken mit
const noteAt = t => rv.notes.find(n => Math.abs(n.t - t) < 1);
function placeNote(p, t) {
  const old = noteAt(t()), area = h("textarea", { rows: 2, maxLength: 500, value: old?.text || "", placeholder: "Was fällt dir hier auf?", "aria-label": "Notiz", hidden: !old });
  const b = h("button", { type: "button", className: "quiet", hidden: !!old, onclick: () => { b.hidden = true; area.hidden = false; area.focus(); } }, "Notiz schreiben");
  area.addEventListener("change", () => { const at = old ? old.t : t(), text = area.value.trim(); rv.notes = rv.notes.filter(n => Math.abs(n.t - at) >= 1); if (text) rv.notes.push({ t: Math.round(at * 10) / 10, text }); rv.notes.sort((x, y) => x.t - y.t); keepRv(p); });
  return h("div", { className: "notebox" }, b, area);
}
function decide(p, q, kind, more = {}) {
  const how = howOf(q, kind, more); rv.last = how && { key: q.key, title: q.title, how }; delete more.skip;
  rv.said.set(q.key, { kind, t: q.t, title: q.title, ...more }); rv.later.delete(q.key);
  keepRv(p); if (player) player.pause(); drawAttention(p, true);
}
// Alle offenen Stellen mit demselben Befund so lassen, wie sie sind
function sameOk(p, q) {
  const same = questions(p).filter(x => x.title === q.title && !decision(p, x)); if (same.length < 2) return null;
  return h("button", { type: "button", className: "quiet", title: "Gilt für alle offenen Stellen mit demselben Befund", onclick: () => { for (const x of same) { rv.said.set(x.key, { kind: x.check ? "check" : "ok", t: x.t, title: x.title }); rv.later.delete(x.key); } keepRv(p); drawAttention(p, true); } }, `Alle ${same.length} so lassen`);
}
// In der Kontrolle spielt immer nur eines: Was neu beginnt, hält alles andere an
document.addEventListener("play", e => { const room = e.target.closest?.("#attention"); if (!room) return; for (const m of room.querySelectorAll("video, audio")) if (m !== e.target && !m.paused) m.pause(); if (player && player !== e.target && !player.paused) player.pause(); }, true);
// Editor: Die Leertaste startet und hält an, egal was zuletzt angeklickt wurde. Nur beim Tippen gehört sie dem Textfeld
const playKey = e => { const b = document.querySelector(".flow-go"), typing = e.target.closest?.("textarea, select, dialog, .tour, .keylist, [contenteditable], input:not([type=checkbox], [type=radio], [type=range], [type=button])");
  return keyFor(e) === "play" && b?.offsetParent && !e.metaKey && !e.ctrlKey && !e.altKey && !typing && !document.querySelector("dialog[open]") ? b : null; };
document.addEventListener("keydown", e => { const b = playKey(e); if (!b) return; e.preventDefault(); e.stopPropagation(); if (!e.repeat) b.click(); }, true);
document.addEventListener("keyup", e => { if (playKey(e)) { e.preventDefault(); e.stopPropagation(); } }, true);          // sonst drückt die Leertaste beim Loslassen noch den Knopf, der gerade den Fokus hat
// In diesen Feldern wird getippt. Ein Regler oder Knopf behält nach dem Klick zwar den Fokus, die Tasten gehören trotzdem dem Editor
const TYPING = "input:not([type=range], [type=checkbox], [type=radio], [type=button]), select, textarea, dialog";
// Markierter Text zählt nur, wo man ihn lesen und mitnehmen will: in den Listen
const marked = () => { const s = getSelection(); return !!String(s) && !!s.anchorNode?.parentElement?.closest(".drawer, .piece-why, blockquote, .notes"); };
// Kopieren und Einfügen wie überall. Ist in einer Liste Text markiert, gehört die Taste dem Browser
document.addEventListener("keydown", e => {
  const k = studioKeys, c = e.key.toLowerCase(); if (!k?.room.isConnected || !k.room.offsetParent || e.altKey || anc || e.target.closest?.(TYPING) || document.querySelector("dialog[open]")) return;
  const f = e.metaKey || e.ctrlKey ? c === "c" && !e.shiftKey && !marked() ? k.copy : c === "v" ? e.shiftKey ? k.mix : k.paste : null : /^(Delete|Backspace)$/.test(e.key) ? e.shiftKey ? k.cutout : k.remove : null;
  if (!f) return; e.preventDefault(); const b = f(); if (b?.click && !b.disabled) b.click();
});
document.addEventListener("keydown", e => {
  const k = studioKeys, fwd = (e.metaKey || e.ctrlKey) && (e.shiftKey && e.key.toLowerCase() === "z" || e.key === "y"), back = fwd || (e.metaKey || e.ctrlKey) && !e.shiftKey && e.key === "z";
  if (!k?.room.isConnected || !k.room.offsetParent || e.altKey || (e.metaKey || e.ctrlKey) && !back || e.target.closest?.(`${TYPING}, video, .tour`) || e.target.type === "range" && /^(Arrow|Home|End|Page)/.test(e.key) || anc || document.querySelector("dialog[open]")) return;
  const f = k[fwd ? "redo" : back ? "undo" : e.shiftKey && /^Arrow(Left|Right)$/.test(e.key) ? "slip" + e.key.slice(5) : /^(Arrow|Escape)/.test(e.key) ? e.key : keyFor(e)]; if (!f) return;
  e.preventDefault(); const b = f(); if (b?.click && !b.disabled) b.click();
});
document.addEventListener("keyup", e => { if (studioKeys?.room.isConnected && e.key.toLowerCase() === ownKeys().was) studioKeys.wasOff(); });
addEventListener("blur", () => studioKeys?.room.isConnected && studioKeys.wasOff());
// Knopf, der beide Bilder nebeneinander mit dem neuen Ton spielt. stills: Standbilder, die solange weichen
const watcher = (v, film, told, stills) => (label, at) => h("button", { type: "button", className: "watch", onclick: async e => {
  const b = e.currentTarget; if (player) player.pause(); b.disabled = true; told.textContent = "wird geladen …";
  try { const x = await get("both", { t: typeof at === "function" ? at() : at }); if (!b.isConnected) return; URL.revokeObjectURL(film.src); film.src = URL.createObjectURL(x); film.hidden = false; if (stills) stills.hidden = true; told.textContent = `Links ${v.ref_name}, rechts ${v.adj_name}, dazu der neue Ton.`; await film.play().catch(() => { told.textContent = "Der Browser hat das Abspielen angehalten. Drück im Bild auf Abspielen."; }); }
  catch (x) { told.textContent = `${x.message} Der Ton allein lässt sich anhören.`; }
  b.disabled = false; } }, label);
// Kapitel: eine Zeile je Kapitel, Zeit und Name
const chapterText = v => (v.chapters || []).map(([t, n]) => `${clock(t)} ${n || ""}`.trim()).join("\n");
function chaptersOf(p) {
  const v = p.view, t = h("textarea", { rows: 6, value: rv.chapters ?? chapterText(v), "aria-label": "Kapitel", oninput: () => { rv.chapters = t.value; } });
  return h("details", { className: "chapters", open: rv.chaptersOpen, ontoggle: e => { rv.chaptersOpen = e.currentTarget.open; } }, h("summary", {}, "Kapitel benennen"),
    h("p", { className: "soft" }, "Eine Zeile je Kapitel, zum Beispiel „0:12:30 Die Flucht“. Änderst du nichts, setzt DubSplice die Kapitel wie sonst."), t,
    h("div", { className: "row" }, h("button", { type: "button", onclick: () => { t.value += `${t.value && !t.value.endsWith("\n") ? "\n" : ""}${clock(tl?.at || 0)} `; rv.chapters = t.value; t.focus(); } }, "Stelle aus der Zeitleiste einfügen")));
}
// Aus „0:24:49 bis 0:25:10: 2 dB leiser“ werden Zeit, Art und Inhalt
const KINDS = [[/^Schnitt/, "Schnitt"], [/^Geteilt|^Verbunden/, "Teilen"], [/blenden/, "Fade"], [/ dB (lauter|leiser)/, "Lautstärke"], [/: Ton um/, "Versatz"], [/andere Stelle/, "Zuordnung"], [/^Einfügungen|^Ganze Spur|angeglichen$/, "Ganzer Film"], [/gedehnt$|gestaucht$|wiederholt$|eingefügt$|dazugemischt$|^Eigenes Tonstück/, "Eigenes Stück"]];
function changeParts(text) {
  const time = /\d+:\d\d:\d\d/.exec(text)?.[0] || "", end = /bis (\d+:\d\d:\d\d)/.exec(text)?.[1] || "";
  return { time, end, kind: KINDS.find(([re]) => re.test(text))?.[1] || "Verwenden", what: text.replace(/^\d+:\d\d:\d\d( bis \d+:\d\d:\d\d)?: /, "").replace(/ bei \d+:\d\d:\d\d/, "") };
}
// Eigene Änderungen, jede einzeln zurücknehmbar, und Lesezeichen
function changesOf(p) {
  const v = p.view, mine = v.mine || [], marks = rv.marks, notes = rv.notes;
  if (!mine.length && !marks.length && !notes.length) return null;
  return h("details", { className: "mine", open: rv.mine, ontoggle: e => { rv.mine = e.currentTarget.open; } }, h("summary", {}, [mine.length ? `${mine.length} eigene Änderung${mine.length === 1 ? "" : "en"}` : "", marks.length ? `${marks.length} Lesezeichen` : "", notes.length ? notes.length === 1 ? "eine Notiz" : `${notes.length} Notizen` : ""].filter(Boolean).join(", ")),
    mine.length ? sheet(["Zeit", "Art", "Änderung", ""], [...mine].reverse().map(x => { const c = changeParts(x.text), t = c.time ? parseClock(c.time) : null, go = t === null ? null : () => { zoomTo(v, [t, c.end ? parseClock(c.end) : t + 1]); drawAttention(p, true); };
      return { go, cells: [c.time, c.kind, c.what, h("button", { type: "button", className: "quiet", onclick: attempt(async e => { e.stopPropagation(); p.view = await post("drop_edit", { id: x.id }); drawAttention(p, true); }) }, "Zurücknehmen")] }; })) : null,
    h("ul", { className: "notes" },
      ...notes.map(n => h("li", {}, h("strong", {}, clock(n.t)), " ", h("span", { "data-own": "" }, n.text), " ", h("button", { type: "button", className: "quiet", onclick: () => { rv.notes = notes.filter(x => x !== n); keepRv(p); drawAttention(p, true); } }, "Entfernen"))),
      ...marks.map((t, i) => h("li", {}, `Lesezeichen bei ${clock(t, true)} `, sound("Anhören", t), " ", h("button", { type: "button", className: "quiet", onclick: () => { tl = { a: Math.max(0, t - 20), b: Math.min(v.dur, t + 20), sel: null, at: t, open: true }; drawAttention(p, true); document.querySelector(".tlbox")?.scrollIntoView(); } }, "Zeigen"), " ",
        h("button", { type: "button", className: "quiet", onclick: () => { marks.splice(i, 1); keepRv(p); drawAttention(p, true); } }, "Entfernen")))));
}
function drawReview(p, kept) {
  lastReview = p;
  if (rv?.id !== p.id) {
    rv = { id: p.id, said: new Map(), later: new Set(), marks: [], notes: p.view.notes || [], first: false };
    const old = JSON.parse(sessionStorage.getItem(saidStore(p)) || "null");
    if (old && !Array.isArray(old)) Object.assign(rv, { said: new Map(old.said), later: new Set(old.later), marks: old.marks || [], notes: old.notes || p.view.notes || [], first: !!old.first });
    else rv.said = new Map(old || (p.view.said || []).map(([k, x]) => [k, { ...x, kept: true }]));
    takeStand(p.view.stand);
    if (fixAt && p.view.can_lane) {
      const [a, b] = fixAt[0], half = Math.max(12, (b - a) * .8);
      rv.spots = inParts(fixAt); rv.found = true; rv.tool = "spots"; fixAt = null;
      tl = { a: Math.max(0, a - half), b: Math.min(p.view.dur, b + half), sel: [a, Math.min(b, p.view.dur)], at: a, open: true };
      if (p.view.can_anchor) setTimeout(attempt(() => openAnchor(p, a, Math.min(b, a + 60))), 400);
    }
  }
  rv.spots ??= p.view.can_anchor ? gapsOf(p.view) : [];
  const v = p.view, all = questions(p), left = all.filter(q => !decision(p, q)).length, ready = all.length - left;
  const send = (path, data) => attempt(async () => { banner(""); if (player) player.pause(); await post(path, data); await poll(); });
  const marks = all.map(q => ({ done: !!decision(p, q), on: () => { const half = Math.min(30, v.dur / 2); Object.assign(tl, { at: q.t, a: Math.max(0, q.t - half), b: Math.min(v.dur, q.t + half), sel: null, open: true }); drawAttention(p, true); } }));
  const answered = () => [...rv.said].filter(([k]) => { const q = all.find(x => x.key === k); return q && decision(p, q); });
  const room = v.can_lane, own = h("section", { className: "own", "aria-label": "Editor" });
  if (room) { if (tl) tl.open = true; own.append(kept || timeline(p, true)); }
  const tools = [["spots", rv.found ? "Zu korrigieren" : "Lücken", "flag", rv.spots.length > 0, () => [spotList(p)], rv.spots.filter(x => !closed(v, x)).length],
    ["open", "Stellen", "tasks", all.length > 0, () => [openList(p, all, marks)], left],
    ["lines", "Sätze", "words", v.can_anchor || v.anchors.length > 0, () => { if (sl) sl.open = true; else sl = { open: true, at: 0, odd: true, text: false, data: null }; return [v.can_anchor || v.anchors.length ? anchorBox(p) : null, v.can_anchor ? sentences(p, true) : null].sort((a, b) => (b?.classList.contains("sent-room") || 0) - (a?.classList.contains("sent-room") || 0)); }],
    ["cuts", "Übergänge", "cut", v.cuts.length > 0, () => [cutTable(p)]], ["here", "Gewählte Stelle", "flag", !!anc?.spot, () => [h("div", { id: "anchor", className: "anchor" })]]].filter(t => t[3]);
  const accept = h("button", { type: "button", className: "primary", onclick: attempt(() => send("accept", { said: answered(), notes: rv.notes, ...rv.chapters !== undefined && rv.chapters !== chapterText(v) ? { chapters: rv.chapters } : {} })()) }, "Film erstellen"); accept.title = "Übernimmt alles, was du hier siehst, und schreibt den Film";
  // Schließen verliert nie etwas: Der Stand liegt im Projekt, in der Liste führt „Weiter bearbeiten“ zurück
  const shut = h("button", { type: "button", title: "Alles ist gespeichert. Unter „Aufträge“ geht es mit „Weiter bearbeiten“ genau hier weiter", onclick: attempt(async () => { if (player) player.pause(); document.querySelector(".studio video.flow")?.pause(); await post("aside", { said: answered(), notes: rv.notes }); await poll(); }) }, "Schließen");
  const name = h("p", { className: "soft", title: p.name }, p.name), head = h("h2", {}, !all.length ? "Alles eindeutig, bereit zum Erstellen" : left ? `Noch ${left === 1 ? "eine Stelle" : left + " Stellen"} zum Anhören` : "Alles angehört, bereit zum Erstellen");
  const hints = [noteList(p), v.resumed ? h("p", { className: "light gelb", role: "status" }, `Deine Arbeit vom letzten Mal ist wieder da: ${v.resumed === 1 ? "eine Änderung" : `${v.resumed} Änderungen`}. Mit „Letzte Änderung zurücknehmen“ beginnst du von vorn.`) : null,
    v.songs?.length ? h("p", { className: "soft" }, `In beiden Fassungen gleich gesungen oder gesprochen, meist Lieder: ${v.songs.slice(0, 6).map(([a, b]) => `${clock(a)} bis ${clock(b)}`).join(", ")}${v.songs.length > 6 ? ` und ${v.songs.length - 6} weitere` : ""}. Dazu gibt es keine Fragen.`) : null,
    ...(v.picture || []).map(t => h("p", { className: "light gelb" }, t)),
    v.apart?.length ? h("div", { className: "apart" }, h("strong", {}, v.apart.length === 1 ? "Ton und Bild widersprechen sich an einer Stelle" : `Ton und Bild widersprechen sich an ${v.apart.length} Stellen`), h("span", { className: "soft" }, "In einer der beiden Dateien laufen sie dort nicht zusammen. In der Zeile „Sicherheit“ sind die Stellen dunkel unterstrichen."),
      h("div", { className: "row" }, ...[["sound", "Alle nach dem Ton"], ["picture", "Alle nach dem Bild"]].map(([to, name]) => h("button", { type: "button", onclick: () => edited(p, "edit", { what: "follow", to }) }, name)))) : null,
    v.second && v.segs.some(s => s.src === "en") ? h("p", {}, `Stellen mit ${v.ref_name} werden beim Schreiben noch aus der zweiten Fassung gefüllt, soweit sie dort vorkommen.`) : null].filter(Boolean), finish = h("div", { className: "row finish" }, room ? null : accept,
      room ? null : shut,
      h("button", { type: "button", disabled: !v.undo, onclick: attempt(async () => { p.view = await post("undo"); drawAttention(p, true); }) }, "Letzte Änderung zurücknehmen"),
      h("button", { type: "button", className: "quiet", onclick: attempt(async () => { if (confirm("Diesen Auftrag abbrechen?")) await send("cancel", { job: p.job })(); }) }, "Auftrag abbrechen"),
      room ? h("button", { type: "button", className: "quiet", onclick: () => document.body.classList.toggle("alljobs") }, "Andere Aufträge und Protokoll ein- oder ausblenden") : null);
  // Im Editor liegt alles Weitere auf Tafeln neben dem Bild. Die Knöpfe dazu stehen bei „Ganzer Film“
  const drawers = () => {
    const wide = d => { if (d) d.open = true; return d; }, mine = (v.mine || []).length + rv.marks.length + rv.notes.length;
    const all = [...tools, ["subs", "Untertitel", "subs", true, () => [subsPanel(p)], v.subs?.rows.length], ["mine", "Änderungen", "undo", mine > 0, () => [wide(changesOf(p))], mine], ["chapters", "Kapitel", "clock", true, () => [wide(chaptersOf(p))]], ["hints", "Hinweise", "help", hints.length > 0, () => hints], ["order", "Auftrag", "folder", true, () => [finish]]].filter(t => t[3]);
    const area = h("div", { className: "tool" }), box = h("section", { className: "drawer", hidden: true, "aria-label": "Tafel" }, h("header", {}, h("button", { type: "button", onclick: () => close() }, "Schließen")), area);
    const about = { spots: `Wo ${v.ref_name} läuft, weil in ${v.adj_name} nichts passt`, open: "Was auffiel und was du dazu gesagt hast", lines: "Jeden Satz einzeln prüfen und zuordnen", cuts: "Alle Schnitte, zum Anhören", here: "Was an dieser Stelle besser passen könnte", subs: "Untertitel schreiben und ändern", mine: "Was du geändert hast, einzeln zurücknehmen", chapters: "Kapitelmarken des fertigen Films", hints: "Was dem Programm am ganzen Film auffiel", order: "Zurücknehmen, abbrechen, andere Aufträge" };
    const tabs = all.map(([k, name, sign, , , n]) => h("button", { type: "button", "aria-expanded": "false", title: about[k], onclick: () => box.hidden || rv.tool !== k ? open(k) : close() }, ico(sign), h("span", {}, name), n ? h("span", { className: `count${k === "open" || k === "spots" && rv.found ? " todo" : ""}` }, String(n)) : null));
    const group = h("div", { className: "drawtabs", role: "group", "aria-label": "Listen und weitere Werkzeuge" }, ...tabs);      // liegt bei „Ganzer Film“, bei offener Tafel in deren Kopf
    const mark = () => tabs.forEach((b, i) => b.setAttribute("aria-expanded", String(!box.hidden && all[i][0] === rv.tool)));
    const open = rv.show = k => { const t = all.find(t => t[0] === k) || all[0]; rv.tool = t[0]; rv.extra = true; box.hidden = false; box.firstElementChild.prepend(group); area.replaceChildren(...t[4]().filter(Boolean)); mark(); if (anc) fillAnchor(p); };
    const close = () => { rv.extra = false; box.hidden = true; if (anc || rv.run) { spotOff(); rv.run = anc = null; ancNo++; if (player) player.pause(); } area.replaceChildren(); document.querySelector("#attention .listseat")?.replaceChildren(group); mark(); };
    box.addEventListener("keydown", e => { if (e.key === "Escape") close(); });
    if (rv.extra || anc || rv.run || rv.found && rv.extra === undefined) open(anc && !rv.run ? anc.spot ? "here" : "lines" : rv.tool || (left ? "open" : all[0][0]));
    return box.hidden ? [group, box] : [box];
  };
  // Ohne Ton im Speicher gibt es keine Zeitleiste. Dann bleibt, was auffiel, als Liste, und der Knopf zum Erstellen
  if (!room) return h("div", { className: "panel" }, head, name, h("p", {}, "Für diesen Auftrag ließ sich der Editor nicht öffnen. Überall ist schon ein Vorschlag gewählt."), all.length ? openList(p, all, null) : null, ...hints, changesOf(p), finish);
  return h("div", { className: "panel" }, h("div", { className: "deskhead" }, h("div", { className: "deskfilm" }, h("strong", { title: p.name, "data-own": "" }, p.name),
      all.length ? h("div", { className: "gauge" + (left ? "" : " full"), title: left ? `Noch ${left} offen` : "Alles angehört" }, h("progress", { max: all.length, value: ready, "aria-label": "Erledigte Stellen" }), h("span", {}, left ? `${ready} von ${all.length} erledigt` : "Alles erledigt")) : h("span", { className: "soft" }, "Alles eindeutig")), h("div", { className: "deskacts" }, shut, accept)), paceBar(p), own, ...drawers());
}
// Wechselt das Tempo von Szene zu Szene, hilft Nacharbeit im Editor wenig: erst begradigen, dann neu anpassen
const PACED = "Das Tempo wechselt von Szene zu Szene";
function paceBar(p) {
  const v = p.view; if (!v.pace) return null;
  const bar = h("progress", { max: 1, value: 0, hidden: true, "aria-label": "Fortschritt" }), said = h("span", { className: "soft", role: "status" });
  const go = h("button", { type: "button", className: "primary", onclick: attempt(async () => {
    if (v.undo && !confirm("Der Film wird neu angepasst. Deine Änderungen daran gehen dabei verloren. Fortfahren?")) return;
    const id = p.job; await post("aside", { said: [], notes: [] }); for (let i = 0; i < 60; i++) { const s = await get("state"); if (!s.busy && s.jobs.some(j => j.id === id && j.status === "gemerkt")) break; await new Promise(r => setTimeout(r, 500)); }
    banner("Das Tempo wird begradigt, danach beginnt der Film von selbst neu. Den Fortschritt siehst du oben rechts.", true); await poll();
    try { const r = await side("even", { job: id }, bar, said); banner(r.text, true); await poll(); } catch (e) { banner(e.message); }
  }) }, "Begradigen und neu anpassen");
  return h("div", { className: "pacebar", role: "status" }, h("div", {}, h("strong", {}, PACED), h("p", {}, "Deshalb zerfällt der Film in viele kleine Stücke. Begradigt passt er viel besser, das lohnt sich vor jeder Nacharbeit.")), go);
}
// Was dem Programm auffiel, als Übersicht: je Befund eine Zeile, das Wichtigste oben. Ein Klick öffnet die Liste dazu
const NOTES = [[/^(\d+) Dialogstelle/, "words", "Dialog wirkt versetzt", "Es wird zu anderen Zeiten gesprochen als im Original", "open", 1],
  [/^(\d+) Stelle\(n\) ohne Stimmen/, "words", "Stimmen fehlen", "Im Original wird gesprochen, in der neuen Spur nicht", "lines", 1],
  [/^(\d+) Abschnitt\(e\) passen im Bild/, "flag", "Bild passt nicht", "Der Ton könnte zu einer anderen Szene gehören", "open", 1],
  [/^in der Aufnahme fehlt an (\d+)/, "sound", "Ton fehlt in der Aufnahme", "Die Lücken sind gefüllt", "", 0],
  [/^(\d+) Übergang/, "cut", "Schnitt im Satz", "Ein Wort könnte abgeschnitten sein", "cuts", 0], [/^(\d+) Schnitt\(e\) mitten/, "cut", "Schnitt im Wort", "Kurz anhören, ob es auffällt", "cuts", 0],
  [/^(\d+) Pegelsprung/, "tune", "Lautstärke springt", "Ein Klick auf „Pegel an allen Übergängen angleichen“ hilft oft", "cuts", 0],
  [/^(\d+) eingefügte/, "flag", "Vielleicht passt doch die Synchronfassung", "Dort läuft jetzt das Original", "spots", 0],
  [/^(\d+) Empfangsfehler/, "sound", "Aussetzer der Aufnahme", "Schon ausgebessert, nichts zu tun", "", 0],
  [/^(\d+) Prüfpunkt/, "tasks", "Von DubSplice entschieden", "Gefragt wird nur, wo es sich lohnt", "", 0]];
function noteList(p) {
  const v = p.view, [lost, all] = v.coarse || [0, 0], n = minorOf(v), rows = v.light === "grün" ? [] : (v.why || "").replace(/^[^:]*: /, "").replace(/\.$/, "").split("; ").filter(Boolean).map(t => { const k = NOTES.findIndex(x => x[0].test(t)); return k < 0 ? { k: -1, name: t[0].toUpperCase() + t.slice(1), sign: "flag", main: true } : { k, n: +NOTES[k][0].exec(t)[1], sign: NOTES[k][1], name: NOTES[k][2], more: NOTES[k][3], to: NOTES[k][4], main: !!NOTES[k][5] }; });
  if (lost) rows.push({ k: 2.5, n: lost, sign: "clock", name: "Lage nur geschätzt", more: `Von ${all} Stücken nicht genau messbar, auf die Lippen achten`, main: true });
  rows.sort((x, y) => x.k - y.k); if (!rows.length && !n) return null;
  const row = x => h(x.to ? "button" : "div", { className: `note-row${x.main ? " main" : ""}`, ...x.to ? { type: "button", title: "Die Liste dazu öffnen", onclick: () => rv.show?.(x.to) } : {} }, h("i", { className: "note-sign" }, ico(x.sign)), h("b", {}, x.n === undefined ? "" : String(x.n)), h("span", {}, h("strong", {}, x.name), x.more ? h("small", {}, x.more) : null), x.to ? h("em", { "aria-hidden": "true" }, "›") : null);
  return h("div", { className: "notes-board" }, ...rows.map(row),
    n ? h("label", { className: "row note-minor", title: "Meist sagt dort schon die Synchronfassung nichts" }, h("input", { type: "checkbox", checked: !!rv.minor, onchange: () => { rv.minor = !rv.minor; drawAttention(p, true); } }), n === 1 ? "Eine unsichere Stelle mit anzeigen" : `${n} unsichere Stellen mit anzeigen`) : null);
}
// Tabelle auf einer Tafel. Ein Klick auf eine Zeile springt zur Stelle
function sheet(heads, rows) {
  return h("table", { className: "sheet-list" }, h("thead", {}, h("tr", {}, ...heads.map(t => h("th", { scope: "col" }, t)))), h("tbody", {}, ...rows.map(x => { const tr = h("tr", { className: x.done ? "done" : "" }, ...x.cells.map(c => h("td", {}, c))); if (x.go) { tr.tabIndex = 0; tr.addEventListener("click", x.go); tr.addEventListener("keydown", e => { if (e.key === "Enter" && e.target === tr) x.go(); }); } return tr; })));
}
// Mit diesen Stellen kam man aus einem Befund: zeigen, und für jede deutschen Ton suchen
function spotList(p) {
  const v = p.view, open = rv.spots.filter(x => !closed(v, x)).length;
  if (rv.run) return h("div", { id: "anchor", className: "anchor", hidden: !anc });
  const wrap = { de: v.adj_name, alt: v.adj_name, en: v.ref_name, sil: "Stille" }, jump = x => () => { zoomTo(v, x); drawAttention(p, true); };
  const box = h("div", { className: "field" }, open && v.can_anchor ? h("div", { className: "row" }, h("button", { type: "button", className: "primary", onclick: () => startGaps(p) }, open === 1 ? "Diese Lücke schließen" : `${open} Lücken nacheinander schließen`),
    h("span", { className: "soft" }, "Vorschläge ansehen, übernehmen, weiter. Alles geht auch mit der Tastatur.")) : "",
    sheet(["Zeit", "Länge", "Hier läuft", ""], rv.spots.map(x => { const [a, b] = x, s = pieceAt(v, (a + b) / 2), own = closed(v, x);
      return { done: own, go: jump(x), cells: [clock(a), `${Math.max(1, Math.round(b - a))} s`, h("span", { className: `src-${s.src === "alt" ? "de" : s.src}` }, wrap[s.src]),
        own ? h("span", { className: "soft" }, "von dir zugeordnet") : v.can_anchor ? h("button", { type: "button", className: "quiet", onclick: attempt(e => { e.stopPropagation(); zoomTo(v, x); return openAnchor(p, a, b); }) }, `Ton von ${v.adj_name} suchen`) : null] }; })));
  return box;
}
// Die unsicheren Stellen als Liste, ein Klick zeigt sie in der Zeitleiste. marks: null, wenn es keine Zeitleiste gibt
function openList(p, all, marks) {
  const rows = all.map((q, i) => ({ q, i })), name = q => q.title.split(". ").map(t => easy(p.view, t, q.text || "")[0]).join(", "), open = all.filter(q => !decision(p, q)).length;
  if (rv.first) rows.sort((x, y) => !!decision(p, x.q) - !!decision(p, y.q) || y.q.w - x.q.w || x.q.t - y.q.t);
  const again = q => h("button", { type: "button", className: "quiet", title: "Die Stelle ist wieder offen. Änderungen am Ton nimmst du mit „Rückgängig“ zurück", onclick: e => { e.stopPropagation(); rv.said.delete(q.key); keepRv(p); drawAttention(p, true); } }, "Wieder öffnen");
  const list = sheet(["Zeit", "Was auffällt", "Deine Antwort"], rows.map(({ q, i }) => { const said = decision(p, q); return { done: !!said, go: marks ? marks[i].on : null, cells: [clock(q.a), name(q), said ? h("span", { className: "row" }, h("span", { className: "soft" }, said), q.w === undefined ? null : again(q)) : "offen"] }; }));
  return h("div", { className: "open-list" }, h("div", { className: "row ticks-row" }, h("label", { className: "row" }, h("input", { type: "checkbox", checked: rv.first, onchange: e => { rv.first = e.target.checked; keepRv(p); drawAttention(p, true); } }), "Wichtiges zuerst"), h("span", { className: "soft" }, open ? `${open} von ${all.length} offen` : "Alle erledigt")), list);
}
// ---- Untertitel im Editor: links die Zeiten, daneben der Text. Die gewählte Zeile wird zum Eingabefeld. Es beginnt erst, wenn jemand es will
let cueSel = 0, cueTop = 0, cueList = null;
const plainCue = t => t.replace(/<[^>]+>/g, ""), perSec = r => plainCue(r.text).replace(/\s+/g, " ").length / Math.max(.1, r.b - r.a);
// Ändern, ohne die ganze Kontrolle neu zu zeichnen: Sonst verlöre das Eingabefeld den Cursor
function cueEdit(p, q) {
  const one = editLine.then(async () => { p.view = await post("edit", { ...q, fast: 1 }); if (shown !== p.id) return; document.querySelector("#attention .studio")?.renew(p, true); cueList?.fill(); });
  editLine = one.catch(() => {}); return one;
}
async function cueNew(p, t) {
  const next = p.view.subs.rows.find(r => r.a > t), had = new Set(p.view.subs.rows.map(r => r.id));
  await cueEdit(p, { what: "cue", a: Math.round(t * 1000) / 1000, b: Math.round(Math.min(p.view.dur, next ? Math.max(t + .5, Math.min(t + 2, next.a - .04)) : t + 2) * 1000) / 1000, text: "" });
  cueSel = p.view.subs.rows.find(r => !had.has(r.id))?.id || 0; if (rv.tool !== "subs" || !rv.extra) rv.show?.("subs"); else cueList?.pick(cueSel, true); document.querySelector("#attention .studio")?.renew(p, true);
}
function subsPanel(p) {
  const v = p.view, room = () => document.querySelector("#attention .studio"), said = h("p", { className: "soft", role: "status" });
  const begin = q => attempt(async () => { await cueEdit(p, { what: "cues", ...q }); cueSel = 0; cueTop = 0; drawAttention(p, true); });
  if (!v.subs) {
    cueList = null; const way = (name, tip, fn) => h("button", { type: "button", className: "way", onclick: fn }, h("strong", {}, name), h("small", {}, tip));
    const fromSaid = attempt(async e => { const b = e.currentTarget; b.disabled = true; try { let s = room()?.said(); if (s && s.done < 1) { localStorage.setItem("captions", "on"); s.go(); for (let n = 0; n < 1200 && (s = room()?.said()) && s.done < 1; n++) { said.textContent = `Die Texte werden erstellt: ${Math.round(s.done * 100)} %`; await new Promise(r => setTimeout(r, 500)); } } said.textContent = ""; await begin({ start: "said" })(); } finally { b.disabled = false; } });
    return h("div", { className: "subs-start" }, h("div", { className: "row" }, h("p", {}, "Womit möchtest du beginnen?"), said), h("div", { className: "ways" },
      v.segs.some(s => s.src === "en") ? way(`Stellen mit ${v.ref_name}`, `Übersetzt, was dort gesagt wird. Praktisch, wo ${v.adj_name} fehlt`, fromSaid) : null,
      way("Untertitel des Films", "Aus der Datei mit dem guten Bild, in ihrer Sprache", begin({ start: "film" })), way("SRT-Datei", "Eine eigene Datei, die zu diesem Bild passt", () => browse("subs", "Untertitel-Datei wählen", conf.last_dir, path => begin({ start: "file", path })())),
      way("Leer", "Selbst schreiben", begin({ start: "empty" }))));
  }
  const box = h("div", { className: "cue-list" }), num = h("span", { className: "soft" }), at = t => room()?.goto(t), rows = () => p.view.subs?.rows || [];
  const save = (r, x) => attempt(async () => { const now = rows().find(o => o.id === r.id); if (now && Object.entries(x).some(([k, y]) => now[k] !== y)) await cueEdit(p, { what: "cue", id: r.id, ...x }); })();
  const speed = r => { const n = perSec(r), b = h("span", { className: n > 21 ? "fast" : "soft", title: n > 21 ? "Zu viel Text für die Zeit. Kürzen oder länger stehen lassen" : "Zeichen je Sekunde, gut lesbar sind bis zu 17" }, r.text ? String(Math.round(n)) : ""); return b; };
  const line = r => { const open = r.id === cueSel, d = h("div", { className: `cue${open ? " open" : ""}` }); d.dataset.id = r.id;
    if (!open) { d.append(h("span", { className: "cue-time" }, clock(r.a, true)), h("span", { className: "cue-text", "data-own": "" }, plainCue(r.text) || "…"), speed(r)); d.addEventListener("click", () => { cueList.pick(r.id, true); at(r.a + .01); }); return d; }
    const area = h("textarea", { rows: 2, maxLength: 500, value: r.text, "aria-label": "Text", "data-own": "", spellcheck: true }), time = k => h("input", { type: "text", size: 10, value: clockFine(r[k]), "aria-label": k === "a" ? "Anfang" : "Ende", onchange: e => { const t = parseClock(e.target.value); if (Number.isFinite(t)) save(r, { [k]: t }); else e.target.value = clockFine(r[k]); } });
    area.addEventListener("change", () => save(r, { text: area.value.trim() }));
    // Eingabe geht zur nächsten Zeile, mit Umschalt gibt es einen Umbruch
    area.addEventListener("keydown", e => { if (e.key === "Escape") { e.stopPropagation(); area.value = r.text; area.blur(); } if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); const all = rows(), n = all[all.findIndex(o => o.id === r.id) + 1]; save(r, { text: area.value.trim() }).then(() => { if (n) { cueList.pick(n.id, true); at(n.a + .01); } else area.blur(); }); } });
    d.append(h("div", { className: "cue-times" }, time("a"), "bis", time("b"), speed(r)), area, r.was && r.was !== r.text ? h("p", { className: "soft", "data-own": "" }, r.was) : ""); return d; };
  let drawn = "";
  const fill = () => { if (!box.isConnected && drawn) return; const all = rows(), typing = box.contains(document.activeElement) && document.activeElement.matches("textarea"), key = p.view.no + "/" + cueSel; if (key === drawn) return; drawn = key;
    const hold = typing ? { v: document.activeElement.value, s: document.activeElement.selectionStart, id: +document.activeElement.closest(".cue").dataset.id } : null, top = box.scrollTop;
    box.replaceChildren(...all.length ? all.map(line) : [h("p", { className: "soft" }, "Noch keine Zeile. „Neue Zeile“ legt eine an der Abspielstelle an.")]); box.scrollTop = top || cueTop; num.textContent = all.length === 1 ? "1 Zeile" : `${all.length} Zeilen`;
    if (hold && hold.id === cueSel) { const x = box.querySelector(".cue.open textarea"); if (x) { x.value = hold.v; x.focus({ preventScroll: true }); x.setSelectionRange(hold.s, hold.s); } } for (const b of needs) b.disabled = !all.some(r => r.id === cueSel); };
  box.addEventListener("scroll", () => { cueTop = box.scrollTop; });
  const needs = [h("button", { type: "button", title: "An der Abspielstelle", onclick: attempt(() => cueEdit(p, { what: "uncut", id: cueSel, t: tl.at })) }, "Teilen"), h("button", { type: "button", onclick: attempt(async () => { const all = rows(), i = all.findIndex(r => r.id === cueSel), n = all[i + 1] || all[i - 1]; await cueEdit(p, { what: "uncue", id: cueSel }); cueSel = n?.id || 0; fill(); }) }, "Zeile löschen")];
  cueList = { fill, pick: (id, write) => { cueSel = id; fill(); room()?.renew(p, true); const e = box.querySelector(".cue.open"); e?.scrollIntoView({ block: "nearest" }); if (write) e?.querySelector("textarea").focus({ preventScroll: true }); } };
  const el = h("div", { className: "subs-edit" }, h("div", { className: "row" }, h("button", { type: "button", title: "An der Abspielstelle", onclick: attempt(() => cueNew(p, tl.at)) }, "Neue Zeile"), ...needs, num,
    h("button", { type: "button", className: "quiet", title: "Zusätzlich zur Spur im fertigen Film", onclick: attempt(async () => { const r = await get("own_subs", {}); saveText(r.text, `${p.name}${r.lang ? "." + r.lang : ""}.srt`); }) }, "Als SRT speichern"),
    h("button", { type: "button", className: "quiet", title: "Rückgängig holt sie zurück", onclick: begin({ start: "off" }) }, "Verwerfen")), box, h("p", { className: "soft" }, "Kommt als eigene Spur in den fertigen Film. Zeiten lassen sich auch in der Zeile „Untertitel“ ziehen."));
  fill(); requestAnimationFrame(() => { box.scrollTop = cueTop; box.querySelector(".cue.open")?.scrollIntoView({ block: "nearest" }); }); return el;
}
// Problem melden: Stelle, Art und ein Satz dazu, gepackt mit Projekt und Protokoll. Gespeichert wird eine Datei, verschickt wird nichts
function tellProblem(p) {
  const kinds = [["early", "Ton kommt zu früh"], ["late", "Ton kommt zu spät"], ["wrong", "Falscher Satz oder falsche Szene"], ["gone", "Hier fehlt etwas"], ["bad", "Klingt schlecht"], ["tool", "Der Editor macht nicht, was er soll"], ["wish", "Vorschlag oder Wunsch"]];
  const when = h("input", { type: "text", size: 10, value: clock(tl?.at || 0) }), what = h("select", {}, h("option", { value: "" }, "Bitte wählen"), ...kinds.map(([k, t]) => h("option", { value: k }, t))), note = h("textarea", { rows: 4, maxLength: 3000, placeholder: "Was hast du gemacht, was ist passiert, was hättest du erwartet?" }),
    names = h("input", { type: "checkbox", checked: true }), clip = h("input", { type: "checkbox" }), about = h("p", { className: "soft" }), bad = h("p", { className: "error", role: "alert" }), extra = rv.marks.length + rv.notes.length;
  const box = h("dialog", { className: "send" }, h("div", { className: "row" }, h("h2", {}, "Problem melden"), h("button", { type: "button", className: "quiet", onclick: () => box.close() }, "Schließen")),
    h("div", { className: "row" }, h("label", { className: "field" }, "Stelle im Film", when), h("label", { className: "field" }, "Was stimmt nicht?", what)), h("label", { className: "wide" }, "Beschreibung", note), h("label", { className: "row" }, names, "Filmnamen mitschicken"), h("label", { className: "row", title: "Damit lässt sich der Fehler nachstellen, ohne dass du den ganzen Film schicken musst" }, clip, "Kurzen Ausschnitt beilegen"),
    about, bad,
    h("div", { className: "row" }, h("button", { type: "button", className: "primary", onclick: async e => { const b = e.currentTarget; bad.textContent = ""; if (!what.value) { bad.textContent = "Wähle, was nicht stimmt."; return what.focus(); } b.disabled = true;
      try { const t = parseClock(when.value), z = await post("problem", { t: Number.isFinite(t) ? t : tl?.at || 0, kind: what.value, note: note.value, names: names.checked, clip: clip.checked, marks: rv.marks, notes: rv.notes }), a = h("a", { href: URL.createObjectURL(z), download: ["dubsplice-problem", when.value.replace(/:/g, "-")].join("_") + ".zip" });
        a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 5000); box.close(); banner("Gespeichert. Die ZIP-Datei liegt in deinem Download-Ordner.", true); setTimeout(() => banner(""), 6000); } catch (x) { bad.textContent = x.message; } finally { b.disabled = false; } } }, "Datei speichern")));
  const explain = () => { about.textContent = `Du bekommst eine ZIP-Datei mit Projekt, Protokoll und dieser Beschreibung${extra ? ", dazu deine Lesezeichen und Notizen" : ""}. ${clip.checked ? "Dabei sind auch rund eine Minute Bild und Ton des Films und eineinhalb der anderen Fassung, meist 10 bis 40 MB. Ordner und Benutzername sind nicht dabei." : "Ordner, Benutzername, Bild und Ton sind nicht dabei."} Verschickt wird nichts, die Datei gibst du selbst weiter.`; };
  clip.addEventListener("change", explain); explain();
  box.addEventListener("close", () => box.remove()); if (player) player.pause(); document.querySelector(".studio video.flow")?.pause(); document.body.append(box); box.showModal(); what.focus();
}
// Übergänge im Editor: eine Zeile je Schnitt, ein Klick zeigt und spielt ihn in der Zeitleiste. Verschoben wird er dort, an seiner Kante
let cutsAll = false;
function cutTable(p) {
  const v = p.view, name = s => ({ de: v.adj_name, en: v.ref_name, sil: "Stille" }[s]), odd = c => Math.abs(c.jump || 0) >= 4 || v.spots.some(s => Math.abs(s.t - c.t) < 1.5), box = h("div", { className: "cut-table" });
  const fill = () => { const list = cutsAll ? v.cuts : v.cuts.filter(odd);
    box.replaceChildren(h("p", { className: "soft" }, "Klick auf eine Zeile springt hin und spielt den Übergang. Verschieben: in der Zeitleiste die Kante ziehen."),
      h("div", { className: "row ticks-row" }, h("label", { className: "row" }, h("input", { type: "checkbox", checked: !cutsAll, onchange: e => { cutsAll = !e.target.checked; fill(); } }), "Nur auffällige"), h("span", { className: "soft" }, `${list.length} von ${v.cuts.length}`)),
      list.length ? sheet(["Zeit", "Übergang", "Pegel"], list.map(c => ({ go: () => studioKeys?.show(Math.max(0, c.t - 1), Math.min(v.dur, c.t + 1)), cells: [clock(c.t, true), h("span", { title: c.why || "" }, c.left === c.right ? `${name(c.left)}, anderer Versatz` : `${name(c.left)} zu ${name(c.right)}`, c.moved ? h("strong", {}, " verschoben") : null), Math.abs(c.jump || 0) >= 1 ? `${c.jump > 0 ? "+" : "−"}${Math.abs(Math.round(c.jump))} dB` : ""] }))) : h("p", {}, "Keine auffälligen Übergänge. Ohne den Haken siehst du alle.")); };
  fill(); return box;
}
$("calm_inserts").addEventListener("change", attempt(async e => { const i = e.target; if (+i.value > 0 && !await calmReady(conf.calm ? { calm: true } : {}, null)) i.value = ""; else if (+i.value > 0) conf.calm = true; }));
async function calmReady(v, b) {
  if (v.calm) return true;
  if (!confirm("Dafür braucht DubSplice einmalig ein Modell (Bandit v2, 151 MB, von GitHub). Es trennt Stimmen von Musik und Geräuschen und rechnet auf deinem Rechner. Jetzt laden?")) return false;
  const old = b?.textContent; if (b) { b.disabled = true; b.textContent = "Modell wird geladen …"; }
  try { await post("calm_load"); v.calm = true; } finally { if (b) { b.disabled = false; b.textContent = old; } }
  return true;
}
// Handgriffe für die ganze Spur
let shown = null;
// Freier Editor: alles um ihn herum neu zeichnen, ihn selbst nicht anfassen. Sonst hielte bei jeder Änderung das Bild an
// Im Editor lässt sich die Menüleiste am Griff wegziehen oder wegklicken, der Platz geht an das Bild. Gemerkt für das nächste Mal
{
  const pull = $("top-pull"), set = off => { document.body.classList.toggle("nobar", off); pull.setAttribute("aria-expanded", String(!off)); localStorage.setItem("nobar", off ? "1" : ""); dispatchEvent(new Event("resize")); };
  let from = null, moved = false;
  pull.addEventListener("pointerdown", e => { from = e.clientY; moved = false; pull.setPointerCapture(e.pointerId); });
  pull.addEventListener("pointermove", e => { if (from === null || Math.abs(e.clientY - from) < 10) return; set(e.clientY < from); moved = true; from = e.clientY; });
  for (const x of ["pointerup", "pointercancel"]) pull.addEventListener(x, () => { from = null; });
  $("top-pull").addEventListener("click", () => { if (!moved) set(!document.body.classList.contains("nobar")); moved = false; });
  set(localStorage.getItem("nobar") === "1");
}
// Stand, Name und Hauptknopf stehen im Editor neben dem Bild, so kostet die Kopfzeile keine Höhe
function seatHead() { const seat = document.querySelector("#attention .headseat"), head = document.querySelector("#attention .panel > .deskhead"); if (seat && head) seat.replaceChildren(head);
  for (const [to, what] of [[".listseat", ".drawtabs"], [".sheetseat", ".drawer"]]) { const place = document.querySelector("#attention " + to), x = document.querySelector("#attention .panel > " + what), was = place?.firstElementChild?.scrollTop; if (place && x) { place.replaceChildren(x); if (was) x.scrollTop = was; } else if (place && what === ".drawtabs" && document.querySelector("#attention .panel > .drawer")) place.replaceChildren(); } requestAnimationFrame(() => document.querySelector("#attention .studio")?.fit?.()); }
function besideRoom(p, room) {
  const stub = h("i", {}), next = drawReview(p, stub), own = room.parentElement, other = stub.parentElement;
  const swap = (keep, from, at) => { for (const n of [...keep.parentElement.childNodes]) if (n !== keep) n.remove(); const all = [...from.childNodes], i = all.indexOf(at); keep.before(...all.slice(0, i)); keep.after(...all.slice(i + 1)); };
  swap(room, other, stub); swap(own, next, other); seatHead();
}
function drawAttention(p, force) {
  if (!force && (p?.id || null) === shown) return;      // nicht neu zeichnen, während jemand auswählt
  if ((p?.id || null) !== shown) { if (p && loadNote) { loadNote = false; banner(""); } for (const s of shotCache.values()) s.then(URL.revokeObjectURL, () => {}); shotCache.clear(); }
  if ((p?.id || null) !== shown) anc = tl = sl = null;
  shown = p?.id || null;
  document.title = p ? "Bitte prüfen: DubSplice" : "DubSplice";
  const box = $("attention");
  if (!p) return box.replaceChildren();
  const room = box.querySelector(".studio");
  if (p.kind === "review" && force && room && rv?.id === p.id && p.view.can_lane) { room.renew(p); besideRoom(p, room); if (anc) fillAnchor(p); }
  else if (p.kind === "review") { box.replaceChildren(drawReview(p)); seatHead(); if (anc) fillAnchor(p); }
  else {
    const yes = v => attempt(async () => { await post("answer", { id: p.id, value: v }); await poll(); });
    box.replaceChildren(h("div", { className: "panel" }, h("h2", {}, "DubSplice braucht eine Entscheidung"),
      ...p.text.split("\n").filter(Boolean).map(t => h("p", {}, t)),
      h("div", { className: "row" }, ...p.text.includes("Trotzdem weitermachen?") ? [h("button", { type: "button", className: "primary", onclick: yes(false) }, "Abbrechen"), h("button", { type: "button", onclick: yes(true) }, "Trotzdem weitermachen")] : [h("button", { type: "button", className: "primary", onclick: yes(true) }, "Ja, weitermachen"), h("button", { type: "button", onclick: yes(false) }, "Nein")])));
  }
  // Wer gerade den nächsten Film vorbereitet, wird nicht weggerissen; oben leuchtet „Bitte prüfen“
  if (!force && document.body.dataset.mode === "adapt" && !pick.en && !pick.de) openMode("jobs");
  if (!force && document.body.dataset.mode === "jobs") scrollTo({ top: 0 });
}

// ---------------------------------------------------------------- Dub Doctor
const mark = p => p === null ? "" : p >= (conf.marks?.[0] ?? 78) ? "grün" : p >= (conf.marks?.[1] ?? 60) ? "gelb" : "rot";
let drPrev = null, drSource = null;
async function doctor(path, other = null) {
  pickPlace($("p-doctor"));
  drPrev = other;
  $("dr-error").textContent = ""; $("dr-result").replaceChildren(); $("dr-text").textContent = "Startet …";
  $("dr-go").disabled = true; $("dr-busy").hidden = $("dr-stop").hidden = false;
  try { drawDoctor(await (path ? side("doctor", { path, picture: $("dr-pic").checked, own: $("dr-own").checked, ...drSource ? { source: drSource } : {} }, $("dr-bar"), $("dr-text")) : follow($("dr-bar"), $("dr-text")))); }      // ohne Pfad: eine laufende Prüfung weiter anzeigen
  catch (e) { $("dr-error").textContent = e.message; }
  drSource = null; $("dr-go").disabled = false; $("dr-busy").hidden = $("dr-stop").hidden = true;
}
// Kleiner Player für eine Stelle: load(t, spur) liefert das Video, tracks: [[Schlüssel, Name]]
// Beide Fassungen nebeneinander stecken in einem Video: Der linke Kanal ist die eine Tonspur, der rechte die andere. Umschalten geht mitten im Bild
function pairView(names) {
  const video = h("video", { controls: true, playsInline: true }), gains = names.map(n => h("button", { type: "button" }, n)); let ctx, amps, now = 0;
  const hear = k => { now = k; gains.forEach((b, i) => { b.setAttribute("aria-pressed", i === k); if (amps) amps[i].gain.setTargetAtTime(i === k ? 1 : 0, ctx.currentTime, .01); }); };
  gains.forEach((b, i) => b.addEventListener("click", () => hear(i)));
  const start = async blob => {
    if (!ctx) {
      ctx = new AudioContext(); const split = ctx.createChannelSplitter(2); ctx.createMediaElementSource(video).connect(split);
      amps = [0, 1].map(i => { const g = ctx.createGain(); g.channelCount = 1; g.channelCountMode = "explicit"; split.connect(g, i); g.connect(ctx.destination); return g; });
    }
    ctx.resume(); hear(now); URL.revokeObjectURL(video.src); video.src = URL.createObjectURL(blob); await video.play().catch(() => {});
  };
  // Der Ton wird direkt unter dem Bild gewählt, zu dem er gehört
  // Beide Bilder übereinander: links vom Schieber der fertige Film, rechts die andere Fassung
  const c = h("canvas", { width: 640, height: 480, hidden: true, "aria-label": "Beide Bilder übereinander" }), at = h("input", { type: "range", min: 0, max: 100, value: 50, hidden: true, "aria-label": "Trennlinie verschieben" });
  const paint = () => { if (c.hidden) return; const g = c.getContext("2d"), x = Math.round(at.value * 6.4);
    if (video.videoWidth) { g.drawImage(video, 0, 0, 640, 480, 0, 0, 640, 480); if (x < 640) g.drawImage(video, 640 + x, 0, 640 - x, 480, x, 0, 640 - x, 480); g.fillStyle = "#ffc400"; g.fillRect(x - 1, 0, 2, 480); }
    requestAnimationFrame(paint); };
  c.addEventListener("pointermove", e => { if (e.buttons || e.pointerType === "mouse") at.value = e.offsetX / c.clientWidth * 100; }); c.addEventListener("click", () => { video.paused ? video.play() : video.pause(); });
  const over = h("button", { type: "button", className: "quiet", "aria-pressed": "false", onclick: () => { c.hidden = at.hidden = !c.hidden; video.classList.toggle("hush", !c.hidden); over.setAttribute("aria-pressed", !c.hidden); paint(); } }, "Übereinander mit Schieber");
  const box = h("div", { className: "two", hidden: true }, video, c, at, h("div", { className: "sides" }, ...gains), over);
  return { box, start, video, stop: () => video.pause() };
}
// Offene Stellen in einer eigenen Zeile über der Spur. Was dicht beieinander liegt, wird eine Marke mit Anzahl, ein Strich zeigt, wie weit sie reicht
function flagRow(spots, dur, play) {
  const row = h("div", { className: "flags", role: "group", "aria-label": "Offene Stellen" }), all = [...spots].sort((a, b) => a.a - b.a);
  const draw = () => {
    const W = row.clientWidth; if (!W) return;
    const sets = [];
    for (const m of all) { const x = m.a / dur * W, l = sets.at(-1); if (l && x - l.end < 22) { l.end = x; l.marks.push(m); } else sets.push({ start: x, end: x, marks: [m] }); }
    row.replaceChildren(...sets.map(g => {
      const n = g.marks.length, steps = g.marks.map(m => h("button", { type: "button", "data-t": m.a })), first = g.marks[0], must = g.marks.some(m => m.must);
      const b = h("button", { type: "button", className: must ? "must" : "", title: n > 1 ? `${n} Stellen, ${clock(first.a)} bis ${clock(g.marks[n - 1].a)}` : `${clock(first.a)}: ${first.title}`, "aria-label": n > 1 ? `${n} Stellen ab ${clock(first.a)}` : `${clock(first.a)}: ${first.title}`, onclick: () => play(first.a, steps[0], steps) }, h("i", {}), n > 1 ? h("span", {}, String(n)) : h("b", {}));
      b.style.left = `${Math.max(0, Math.min(W - 18, (g.start + g.end) / 2 - 9))}px`; const s = b.firstChild; s.style.width = `${Math.max(2, g.end - g.start)}px`; return b;
    }));
  };
  new ResizeObserver(draw).observe(row); return row;
}
// Zeitleiste zum Anklicken: Leiste und Zeitmarken zusammen. Beim Darüberfahren stehen Zeit und Ton da, dicht an einer offenen Stelle rastet der Zeiger dort ein
function seekable(cut, ticks, dur, segs, names, spots, play, still, pins = () => []) {
  const line = h("i", {}), tip = h("span", { className: "tip" }), at = h("div", { className: "cursor", hidden: true, "aria-hidden": "true" }, line, tip);
  const zone = h("div", { className: "scrub", tabIndex: 0, role: "slider", "aria-label": "Zeitleiste, Eingabetaste spielt ab", "aria-valuemin": 0, "aria-valuemax": Math.round(dur) });
  cut.before(zone); zone.append(cut, ticks, at);
  let t = 0, hit = null, wait = 0;
  // Kleines Bild der Stelle, auf zehn Sekunden gerundet und gemerkt. Geladen wird erst, wenn der Zeiger kurz ruht
  const pic = h("img", { alt: "", hidden: true }), seen = new Map(); tip.before(pic);
  const look = () => {
    clearTimeout(wait); if (!still) return;
    const k = hit ? Math.round(hit.a) : Math.round(t / 10) * 10, have = seen.get(k), set = u => { pic.src = u; pic.hidden = false; };
    if (have) return set(have);
    wait = setTimeout(async () => { const b = await still(Math.min(k, dur - 1)).catch(() => null); if (!b) return; const u = URL.createObjectURL(b); seen.set(k, u); if (!at.hidden && k === (hit ? Math.round(hit.a) : Math.round(t / 10) * 10)) set(u); }, 120);
  };
  const go = (to, snap) => {
    t = Math.max(0, Math.min(dur - 1, to)); hit = null;
    if (snap) { const near = 5 / (zone.clientWidth || 900) * dur; hit = [...pins(), ...spots].filter(s => Math.abs(t - s.a) < near).sort((a, b) => Math.abs(a.a - t) - Math.abs(b.a - t))[0] || null; if (hit) t = hit.a; }
    const s = segs.find(q => q.a <= t && t < q.b), k = t / dur;
    tip.replaceChildren(h("strong", { className: "num" }, `▶ ${clock(t)}`), h("span", {}, hit ? hit.title : s?.src === "sil" ? "Stille" : names[s?.src === "en" ? 1 : 0]));
    at.hidden = false; at.style.left = `${k * 100}%`; at.classList.toggle("spot", !!hit); tip.style.transform = pic.style.transform = `translateX(${-k * 100}%)`; look();
    zone.setAttribute("aria-valuenow", Math.round(t)); zone.setAttribute("aria-valuetext", clock(t));
  };
  const from = e => { const r = zone.getBoundingClientRect(); return (e.clientX - r.left) / r.width * dur; };
  const start = () => play(t, !hit);
  zone.addEventListener("pointermove", e => { if (e.pointerType !== "touch") go(from(e), true); });
  zone.addEventListener("pointerleave", () => { if (document.activeElement !== zone || !zone.matches(":focus-visible")) at.hidden = true; });
  zone.addEventListener("click", e => { go(from(e), true); start(); });
  zone.addEventListener("focus", () => { if (zone.matches(":focus-visible")) go(t); });
  zone.addEventListener("blur", () => { at.hidden = true; });
  zone.addEventListener("keydown", e => {
    const by = e.shiftKey ? 60 : 10, f = { ArrowLeft: () => go(t - by), ArrowRight: () => go(t + by), PageUp: () => go(t + 300), PageDown: () => go(t - 300), Home: () => go(0), End: () => go(dur), Enter: start, " ": start }[e.key];
    if (f) { e.preventDefault(); f(); }
  });
}
// Der Player für eine Stelle. Oben, wo man ist, in der Mitte das Bild, darunter die Wahl der Spur. Was nur manchmal hilft, klappt auf
function clipBox(load, tracks, spec, missing, moved, fix, end = 0) {
  const pair = tracks.some(t => t[0] === "pair") ? pairView(["Ton vom fertigen Film", "Ton der anderen Fassung"]) : null;
  const video = h("video", { controls: true, playsInline: true }), cap = h("p", { className: "soft", role: "status" }), time = h("strong", { className: "num" });
  const edit = fix && !fix.bare ? fix : null;
  let at = 0, which = tracks[0][0], no = 0, shown = null, last = null, flow = false, ahead = null, span = 0;
  // flow: von der Zeitleiste gestartet, dann läuft der Film weiter. Das nächste Stück wird geladen, während dieses noch spielt
  const start = () => at - Math.min(3, at), want = t => { const o = { shift: slide.value, ch: chan.value, even: even.checked ? 1 : 0, ...flow ? { n: 20 } : span ? { n: Math.min(38, span) } : {} }; return { key: JSON.stringify([t, which, o]), get: () => load(t, which, o) }; };
  const after = v => start() + v.duration + 3, tick = v => () => {
    if (box.hidden || !v.duration || v.ended && flow) return;
    const p = start() + v.currentTime; moved?.(p); if (flow) fix?.seen?.(p, end); if (flow) time.textContent = clock(p);
    if (flow && which !== "pair" && !loop.checked && !v.paused && v.duration - v.currentTime < 8 && !ahead) { const w = want(after(v)); ahead = { key: w.key, p: w.get().catch(() => null) }; }
  };
  const show = async () => {
    const my = ++no;
    time.textContent = clock(flow ? start() : at); cap.textContent = "wird geladen …"; box.hidden = false; box.classList.add("loading"); moved?.(flow ? start() : at);
    for (const [k, b2] of sw) b2.setAttribute("aria-pressed", k === which);
    if (many) many.value = String(which);
    try {
      const v = which === "pair" ? pair.video : video, same = shown === at, pos = same ? (last || video).currentTime : 0;
      const w = want(at), b = ahead?.key === w.key && await ahead.p || await w.get();
      if (my !== no) return;
      ahead = null;
      // Beim Umschalten der Spur geht es an derselben Stelle weiter
      shown = at; last = v; v.addEventListener("loadedmetadata", () => { v.playbackRate = +rate.value; if (pos > .3 && pos < v.duration - .5) v.currentTime = pos; }, { once: true });
      const two = which === "pair"; video.hidden = two;
      if (pair) { pair.box.hidden = !two; box.classList.toggle("wide", two); if (!two) pair.stop(); }
      if (two) video.pause(); else { URL.revokeObjectURL(video.src); video.src = URL.createObjectURL(b); }
      cap.textContent = two && missing?.(at) ? "Diese Stelle gibt es in der anderen Fassung nicht. Rechts läuft, was ihr am nächsten liegt." : +slide.value && !two ? edit ? `Ton ${nudge()}. Passt es so? Dann unten für diese Szene vormerken.` : `Ton ${nudge()}. Passt es so, trag das unter „Ganze Spur verschieben“ ein.` : "";
      if (take) take.disabled = !+slide.value;
      box.classList.remove("loading");
      if (two) return await pair.start(b);
      drawSpec().catch(() => {});
      await video.play().catch(() => {});
    } catch (e) { if (my === no) { cap.textContent = e.message; box.classList.remove("loading"); } }
  };
  const sw = tracks.map(([k, t]) => [k, h("button", { type: "button", onclick: () => { which = k; show(); } }, t)]);      // in der gegebenen Reihenfolge
  // Ab fünf Spuren eine Auswahlliste: Knöpfe bräuchten mehrere Zeilen
  const many = tracks.length > 4 ? h("select", { "aria-label": "Spur", onchange: () => { which = tracks.find(([k]) => String(k) === many.value)[0]; show(); } }, ...tracks.map(([k, t]) => h("option", { value: String(k) }, t))) : null;
  // Zum genauen Prüfen: Spektrogramm derselben zehn Sekunden, nur ein Kanal, Ton zur Probe verschoben
  const pic = h("img", { className: "spec", alt: "Spektrogramm: Zeit nach rechts, Tonhöhe nach oben" });
  const drawSpec = async () => { if (!more.open || !spec) return; const b = await spec(at, which); URL.revokeObjectURL(pic.src); pic.src = URL.createObjectURL(b); };
  const slide = h("input", { type: "range", min: -500, max: 500, step: 20, value: 0, "aria-label": "Ton zur Probe verschieben", oninput: () => { val.textContent = nudge(); }, onchange: () => show() });
  const nudge = () => +slide.value ? `${Math.abs(slide.value)} ms ${slide.value > 0 ? "später" : "früher"}` : "unverschoben";
  const val = h("span", { className: "num" }, "unverschoben");
  const chan = h("select", { "aria-label": "Kanal", onchange: () => show() }, ...[["", "Alle Kanäle"], ["0", "Nur links"], ["1", "Nur rechts"], ["2", "Nur Mitte"], ["3", "Nur Bass"]].map(([v, t]) => h("option", { value: v }, t)));
  const now = () => which === "pair" ? pair.video : video, both = fn => { fn(video); if (pair) fn(pair.video); };
  const rate = h("select", { "aria-label": "Tempo", onchange: () => both(v => { v.playbackRate = +rate.value; }) }, ...[["1", "Normal"], ["0.75", "Etwas langsamer"], ["0.5", "Halb so schnell"], ["0.25", "Zeitlupe"]].map(([v, t]) => h("option", { value: v }, t)));
  const loop = h("input", { type: "checkbox", onchange: () => both(v => { v.loop = loop.checked; }) }), even = h("input", { type: "checkbox", onchange: () => show() });
  // Korrekturen merken und später zusammen einbauen. Der Ausschnitt beginnt drei Sekunden vor der Stelle
  const where = () => at - Math.min(3, at) + now().currentTime; let from = null;
  const take = edit ? h("button", { type: "button", disabled: true, onclick: () => { fix.shift(at, +slide.value); cap.textContent = `Vorgemerkt: Ton dieser Szene ${nudge()}.`; } }, "Für diese Szene vormerken") : null;
  const orig = edit ? h("button", { type: "button", onclick: e => {
    if (from === null) { from = where(); e.currentTarget.textContent = "Bis hier"; cap.textContent = `Originalton ab ${clock(from, true)}. Drück „Bis hier“, wo er enden soll.`; return; }
    const to = where(); e.currentTarget.textContent = "Ab hier Originalton"; if (to - from > .2) { fix.place(from, to); cap.textContent = `Vorgemerkt: Originalton von ${clock(from, true)} bis ${clock(to, true)}.`; } else cap.textContent = "Das Ende muss nach dem Anfang liegen."; from = null; } }, "Ab hier Originalton") : null;
  const talk = h("dl", { className: "talk", role: "status" }), say = edit?.lines ? h("button", { type: "button", onclick: async e => { const b = e.currentTarget, t = at; b.disabled = true; talk.replaceChildren(h("dd", {}, "Wird mitgeschrieben …"));
    try { const x = await fix.lines(t); if (t === at) talk.replaceChildren(...[["Neue Spur", x.dub], ["Original", x.orig]].filter(k => k[1] !== undefined).flatMap(([k, s]) => [h("dt", {}, k), h("dd", { "data-own": "" }, s || "–")])); else talk.replaceChildren(); } catch (x) { talk.replaceChildren(h("dd", {}, x.message)); } b.disabled = false; } }, "Was wird gesagt?") : null;
  const more = h("details", { className: "exact", ontoggle: () => { drawSpec().catch(() => {}); } }, h("summary", {}, "Genauer prüfen"), h("div", { className: "exact-grid" }, h("label", {}, "Kanal", chan), h("label", {}, "Tempo", rate), h("div", { className: "ticks2" }, h("label", {}, loop, "In Schleife"), h("label", {}, even, "Beide Spuren gleich laut")),
    h("div", { className: "nudge2" }, h("label", {}, h("span", {}, "Ton zur Probe verschieben: ", val), slide), take)), edit ? h("div", { className: "row" }, orig, say, fix.tell ? h("button", { type: "button", className: "quiet", title: "Speichert Zahlen zu dieser Stelle, ohne Namen und Ton", onclick: async e => { const b = e.currentTarget, t = where(), note = prompt("Was stimmt an dieser Stelle nicht? Der Text kommt mit in die Datei."); if (note === null) return; b.disabled = true; try { await fix.tell(t, note); cap.textContent = conf.keys.includes("report") ? "" : "Gespeichert. Die Datei enthält nur Zahlen und deinen Text, du kannst sie an eine Fehlermeldung hängen."; } catch (x) { cap.textContent = x.message; } b.disabled = false; } }, "Stelle melden") : null) : null, talk, spec ? pic : null,
    h("p", { className: "soft" }, "Tasten: Pfeil links und rechts wechselt die Stelle, Leertaste hält an, O wechselt zum Original und zurück, L spielt in Schleife."));
  // Vor und zurück zwischen den Stellen derselben Zeile
  let row = [], here = -1, group = null; const count = h("span", { className: "soft" });
  const step = d => { const b = row[here + d]; if (b) box.play(+b.dataset.t, b, group); };
  const back = h("button", { type: "button", title: "Vorige Stelle", "aria-label": "Vorige Stelle", onclick: () => step(-1) }, "‹"), next = h("button", { type: "button", title: "Nächste Stelle", "aria-label": "Nächste Stelle", onclick: () => step(1) }, "›");
  const again = h("button", { type: "button", onclick: () => { const v = now(); v.currentTime = 0; v.play().catch(() => {}); } }, "Noch einmal");
  for (const v of [video, pair?.video]) v?.addEventListener("timeupdate", tick(v));
  video.addEventListener("ended", () => { const t = after(video); if (flow && which !== "pair" && !loop.checked && (!end || t < end)) { at = t; show(); } else if (span && !loop.checked && here < row.length - 1) step(1); });
  const box = h("div", { className: "dr-play", hidden: true, tabIndex: -1, role: "group", "aria-label": "Player", onkeydown: e => {
    if (e.ctrlKey || e.metaKey || e.altKey || /INPUT|SELECT|TEXTAREA/.test(e.target.tagName) && e.target.type !== "checkbox") return;
    const f = { arrowleft: () => step(-1), arrowright: () => step(1), " ": () => { if (e.target.tagName === "BUTTON") return false; const v = now(); v.paused ? v.play().catch(() => {}) : v.pause(); }, l: () => loop.click(), o: () => { const k = which === tracks[0][0] ? 1 : 0; sw[k]?.[1].click(); } }[e.key.toLowerCase()];
    if (f && f() !== false) { e.preventDefault(); e.stopPropagation(); } } },
    h("div", { className: "bar" }, time, count, h("span", { className: "hops" }, back, next), again, fix?.pin ? h("button", { type: "button", onclick: () => { const t = where(), note = prompt(`Lesezeichen bei ${clock(t)}. Notiz, darf leer bleiben:`); if (note !== null) fix.pin(t, note); } }, "Lesezeichen") : null, h("button", { type: "button", className: "shut-it", title: "Schließen", "aria-label": "Schließen", onclick: () => { if (flow) fix?.seen?.(where(), end, true); no++; video.pause(); pair?.stop(); box.hidden = true; mark(null); moved?.(null); } }, "×")),
    video, pair?.box, h("div", { className: "tracks" }, h("span", { className: "soft" }, "Spur"), many || h("span", { className: "seg", role: "group", "aria-label": "Spur" }, ...sw.map(x => x[1]))), cap, more);
  // Der Player kommt dorthin, wo geklickt wurde, und geht für die Zeitleiste an seinen Platz zurück
  let place = null, lit = null;
  const mark = b => { lit?.removeAttribute("aria-current"); lit = b; b?.setAttribute("aria-current", "true"); };
  box.play = (t, source, set = null, on = false) => {
    flow = on; ahead = null; span = +source?.dataset.n || 0; if (on) t = Math.min(end || t + 3, t + 3);         // der Ausschnitt beginnt drei Sekunden vor t
    if (!place) { place = document.createComment(""); box.before(place); }
    const line = source?.closest(".places"); if (line) line.after(box); else place.after(box);
    group = set; row = set || (line ? [...line.querySelectorAll("button[data-t]")] : []); here = row.indexOf(source);
    count.textContent = row.length > 1 ? `Stelle ${here + 1} von ${row.length}` : ""; back.parentElement.hidden = row.length < 2; back.disabled = here <= 0; next.disabled = here >= row.length - 1;
    mark(line ? source : null); if (at !== t) { slide.value = 0; val.textContent = nudge(); talk.replaceChildren(); } at = t; show(); box.focus({ preventScroll: true }); box.scrollIntoView({ block: "nearest" });
  };
  return { box, play: box.play, home: () => { if (place) place.after(box); box.hidden = true; video.pause(); pair?.stop(); moved?.(null); } };
}
// Befunde für andere Programme ausgeben
function markerPick(what) {
  const said = h("span", { className: "soft", role: "status" });
  const s = h("select", { "aria-label": "Marker speichern", onchange: attempt(async e => {
    const kind = e.target.value; e.target.selectedIndex = 0;
    if (!kind) return;
    const r = await post("markers", { ...what, kind });
    said.textContent = `${r.n} Marker gespeichert, neben dem Film: ${r.name}`;
  }) }, ...[["", "Marker speichern für …"], ["audacity", "Audacity"], ["edl", "DaVinci Resolve (EDL)"], ["csv", "Premiere, Tabelle (CSV)"], ["llc", "LosslessCut"]].map(([v, t]) => h("option", { value: v }, t)));
  return h("span", { className: "row" }, s, said);
}
// Klangnote über den Film: ein Balken je zehn Sekunden, ein Klick spielt die Stelle
function drStrip(r, play) {
  const p = r.scenes ? r.scenes.points : [];
  if (!p.length) return "";
  const c = h("canvas", { className: "dr-strip", title: "Stelle anklicken und anhören" }), css = getComputedStyle(document.documentElement);
  const paint = () => {
    const w = c.width = c.clientWidth * devicePixelRatio, y = c.height = c.clientHeight * devicePixelRatio, g = c.getContext("2d"), s = w / p.length;
    p.forEach((v, i) => { if (v === null) return; g.fillStyle = css.getPropertyValue({ "grün": "--soft", gelb: "--sig", rot: "--bad" }[mark(v)]).trim() || "gray"; g.fillRect(i * s, y * (1 - v / 100), Math.max(1, s), y * v / 100); });
  };
  c.addEventListener("click", e => play(Math.floor(e.offsetX / c.clientWidth * p.length) * r.scenes.step));
  new ResizeObserver(paint).observe(c);
  // darunter die Lautstärke: neue Spur als Fläche, Original als Linie
  const l = h("canvas", { className: "dr-strip", title: "Stelle anklicken und anhören" }), a = r.scenes.level || [], o = r.scenes.level_orig || [];
  const paintLevel = () => {
    const w = l.width = l.clientWidth * devicePixelRatio, y = l.height = l.clientHeight * devicePixelRatio, g = l.getContext("2d"), s = w / a.length, up = v => y * (1 - Math.max(0, Math.min(1, (v + 60) / 55)));
    g.fillStyle = css.getPropertyValue("--soft").trim() || "gray"; a.forEach((v, i) => g.fillRect(i * s, up(v), Math.max(1, s), y));
    g.strokeStyle = css.getPropertyValue("--bad").trim() || "red"; g.lineWidth = 1.5 * devicePixelRatio; g.beginPath(); o.forEach((v, i) => g[i ? "lineTo" : "moveTo"]((i + .5) * s, up(v))); g.stroke();
  };
  l.addEventListener("click", e => play(Math.floor(e.offsetX / l.clientWidth * a.length) * r.scenes.step));
  if (a.length) new ResizeObserver(paintLevel).observe(l);
  return h("figure", {}, h("figcaption", { className: "soft" }, "Klang im Verlauf: je höher, desto besser. Klick spielt die Stelle."), c,
    ...a.length ? [h("figcaption", { className: "soft" }, "Lautstärke im Verlauf" + (o.length ? ": Fläche neue Spur, Linie Original" : "")), l] : []);
}
// Stand und Notiz eines Befunds; gilt für diesen Film und bleibt beim nächsten Prüfen erhalten
const STATES = [["open", "Offen"], ["done", "Erledigt"], ["later", "Später"], ["wrong", "Kein Fehler"]];
const sendIssue = (d, where, x) => post("issue", { ...where, issue: d.id, title: d.title, ...x });
function noteBox(d, where) {
  return d.id ? h("input", { type: "text", value: d.note, placeholder: "Notiz", maxLength: 500, "aria-label": `Notiz zu: ${d.title}`, onchange: attempt(async e => { d.note = e.target.value; await sendIssue(d, where, { note: d.note }); }) }) : null;
}
function stateBox(d, where, changed) {
  if (!d.id) return null;
  const s = h("select", { "aria-label": `Stand von: ${d.title}`, onchange: attempt(async e => { d.state = e.target.value; changed(await sendIssue(d, where, { state: d.state })); }) }, ...STATES.map(([v, t]) => h("option", { value: v }, t)));
  s.value = d.state; return s;
}
function issueBox(d, where, changed) {
  if (!d.id) return null;
  const row = h("div", { className: "row issue" }, stateBox(d, where, changed), noteBox(d, where));
  return d.level === "Gut zu wissen" && d.state === "open" && !d.note ? h("details", { className: "soft" }, h("summary", {}, "Stand und Notiz"), row) : row;
}
const openLeft = items => { const n = items.filter(d => d.id && d.level !== "Gut zu wissen" && ["open", "later"].includes(d.state)).length, all = items.filter(d => d.level !== "Gut zu wissen").length;
  return !all ? "" : n ? `${n} von ${all} Befunden offen` : "Alle Befunde durchgesehen"; };
// Hör-Rundgang: alle offenen Stellen nacheinander, je sechs Sekunden mit Bild. Das Urteil landet gleich beim Befund
function tour(items, load, mark, done) {
  const stops = [];
  for (const d of items) if (d.id && d.level !== "Gut zu wissen" && ["open", "later"].includes(d.state)) for (const [t] of (d.places || []).slice(0, 5)) if (!stops.some(s => s.d === d && Math.abs(s.t - t) < 5)) stops.push({ d, t });
  if (!stops.length) return null;
  const box = h("div", { className: "tour", tabIndex: -1, hidden: true }), start = h("button", { type: "button" }, stops.length === 1 ? "Offene Stelle durchhören" : `${stops.length} offene Stellen durchhören`);
  let i = 0, no = 0, next = null;
  const said = new Map(), video = h("video", { playsInline: true }), head = h("p", {}), note = h("p", { className: "soft", role: "status" });
  const fetchClip = k => k < stops.length ? load(stops[k].t).catch(e => e) : null;
  const show = async () => {
    const my = ++no, s = stops[i];
    head.replaceChildren(h("strong", { className: "num" }, clock(s.t)), h("span", {}, s.d.title), h("span", { className: "soft" }, `${i + 1} von ${stops.length}`)); box.style.setProperty("--done", i / stops.length); box.dispatchEvent(new CustomEvent("at", { detail: s.t }));
    note.textContent = "wird geladen …";
    const b = await (next || fetchClip(i));
    if (my !== no) return;
    next = fetchClip(i + 1);                                    // die nächste Stelle schon holen
    if (b instanceof Error) { note.textContent = b.message; return; }
    URL.revokeObjectURL(video.src); video.src = URL.createObjectURL(b); note.textContent = "";
    await video.play().catch(() => { note.textContent = "Zum Abspielen das Bild anklicken."; });
  };
  const end = () => { box.dispatchEvent(new CustomEvent("at", { detail: null })); no++; next = null; video.pause(); box.hidden = true; start.hidden = false; done(); };
  const step = attempt(async verdict => {
    const s = stops[i], all = said.get(s.d) || { good: 0, bad: [] };
    if (verdict === "good") all.good++; else if (verdict === "bad") all.bad.push(clock(s.t));
    said.set(s.d, all);
    if (i + 1 >= stops.length || stops[i + 1].d !== s.d) {       // letzter Halt dieses Befunds: Stand setzen
      const n = stops.filter(x => x.d === s.d).length;
      if (all.bad.length) { s.d.note = `Stimmt nicht bei ${all.bad.join(", ")}`; s.d.state = "later"; await mark(s.d, { state: "later", note: s.d.note }); }
      else if (all.good === n) { s.d.state = "done"; await mark(s.d, { state: "done" }); }
    }
    if (++i >= stops.length) return end();
    await show();
  });
  const again = () => { video.currentTime = 0; video.play().catch(() => {}); };
  video.addEventListener("click", again);
  const key = (t, k, fn, cls = "") => h("button", { type: "button", className: cls, onclick: fn }, t, h("kbd", {}, k));
  box.append(h("div", { className: "bar" }, head, h("button", { type: "button", className: "shut-it", title: "Beenden (Esc)", "aria-label": "Beenden", onclick: end }, "×")), video,
    h("div", { className: "verdict" }, key("Passt", "G", () => step("good"), "good"), key("Passt nicht", "S", () => step("bad"), "bad"), key("Überspringen", "W", () => step(null)), key("Noch einmal", "N", again)), note);
  box.addEventListener("keydown", e => {
    const f = { g: () => step("good"), s: () => step("bad"), w: () => step(null), n: again, escape: end }[e.key.toLowerCase()];
    if (f && !e.ctrlKey && !e.metaKey && !e.altKey) { e.preventDefault(); f(); }
  });
  start.addEventListener("click", () => { start.hidden = true; box.hidden = false; i = 0; next = null; said.clear(); box.focus(); show(); });
  return h("div", {}, start, box);
}
const SIGNS = {"Wo fehlt die Synchronfassung?": "flag", "Zwei Ergebnisse vergleichen": "columns", "Belege messen": "gauge", "Synchronton ohne Lücke": "sound", "Klang auswählen": "tune", "Leiernden Ton glätten": "wave", "Raumklang 5.1": "speaker", "Besseres Bild verwenden": "picture", "Gestörtes Bild ersetzen": "mend", "Bildformat berichtigen": "columns", "Stellen von Hand korrigieren": "pencil", "Langfassung (Composite)": "longer", "Kurzfassung": "shorter", "Werbung herausschneiden": "block", "Früheren Schnittplan zurückholen": "undo", "Paket fürs Tonstudio": "layers", "Marker": "flag", "Befunde als ZIP": "box", "Sammelbericht für Tester": "box", "Vorher und nachher": "play", "Zuordnung": "clock", "Bericht": "file", "Schnittbericht": "columns", "Neu benoten": "gauge", "Mit deinem Dub vergleichen": "swap", "Prüfsatz": "repeat", "Bisherige Fassung ersetzen": "swap"};
// Eine Zeile je Möglichkeit: was sie heißt, was sie tut, und der Knopf dazu. acts: [[Beschriftung, Aufgabe], …], die Aufgabe bekommt Balken und Textzeile und gibt den Schlusssatz zurück
function deed(name, text, acts, below) {
  const said = h("p", { className: "soft", role: "status" }), bar = h("progress", { max: 1, value: 0, hidden: true, "aria-label": "Fortschritt" });
  const run = (fn, b) => async () => {
    const all = b.parentElement.querySelectorAll("button"); said.textContent = ""; said.className = "soft"; all.forEach(x => { x.disabled = true; });
    try { const t = await fn(bar, said); if (typeof t === "string") said.textContent = t; } catch (e) { said.textContent = e.message; said.className = "error"; }
    bar.hidden = true; all.forEach(x => { x.disabled = false; });
  };
  const keys = acts.filter(Boolean).map(([label, fn], i) => { if (label instanceof Node) return label; const b = h("button", { type: "button", className: i ? "quiet" : "" }, label); b.addEventListener("click", run(fn, b)); return b; });
  return h("li", { className: "deed" }, ico(SIGNS[name] || "words"), h("div", {}, h("strong", {}, name), h("small", {}, text)), h("div", { className: "row" }, ...keys), h("div", { className: "deed-more" }, bar, said, below));
}
// Aufgabe im Hintergrund, mit Balken in der Zeile
const work = (path, data, end = r => r.text) => async (bar, said) => { bar.hidden = false; said.textContent = "Startet …"; return end(await side(path, data, bar, said)); };
const beside = r => r.name ? `${r.text} Der neue Film heißt „${r.name}“ und liegt im selben Ordner wie der bisherige, der bleibt.` : `${r.text} Gespeichert neben dem Film.`;
const saveText = (text, name) => { const a = h("a", { href: URL.createObjectURL(new Blob([text], { type: "text/plain" })), download: name }); a.click(); URL.revokeObjectURL(a.href); };
// Stellen eines fertigen Films als Liste mit kurzen Ausschnitten. plays: [(Knopf, Eintrag im Verlauf)]
function placeList(rows, plays, line) {
  const video = h("video", { controls: true, playsInline: true, hidden: true, className: "pairplay" }), said = h("p", { className: "soft", role: "status" }); let no = 0;
  const show = (id, t) => attempt(async e => { const my = ++no, b = e.currentTarget; said.textContent = "wird geladen …"; const x = await get("history_clip", { id, t: t.toFixed(1) }).catch(err => { said.textContent = err.message; }); if (my !== no || !x) return; said.textContent = ""; URL.revokeObjectURL(video.src); video.src = URL.createObjectURL(x); video.hidden = false; b.closest("li").append(video); video.play().catch(() => {}); });
  return h("div", {}, said, h("ul", { className: "placelist" }, ...rows.map(r => h("li", {}, h("strong", { className: "num" }, clock(r.a)), h("span", {}, line(r)), h("span", { className: "row" }, ...plays.map(([name, id]) => h("button", { type: "button", className: "quiet", onclick: show(id, r.a) }, name)))))));
}
function absentDeed(x) {
  const box = h("div", {});
  return deed("Wo fehlt die Synchronfassung?", "Alle Stellen im Original mit Zeit, Länge und ob dort gesprochen wird. Hilft beim Suchen nach einer zweiten Fassung.", [["Auflisten", work("absent", { id: x.id }, r => {
    box.replaceChildren(placeList(r.rows, [["Ansehen", x.id]], s => { const n = Math.round(s.b - s.a); return s.said === null ? `${n} s` : s.said < .5 ? `${n} s, kein Dialog` : `${n} s, davon ${Math.round(s.said)} s Dialog`; }), h("div", { className: "row" }, h("button", { type: "button", onclick: () => saveText(r.full, "DubSplice-fehlende-Stellen.txt") }, "Als Text speichern"))); return r.text; })]], box);
}
// Nach dem Neurechnen von selbst: Was ist gegenüber dem vorigen Ergebnis anders?
function sinceBox(x) {
  if (!x.since || !x.there) return null;
  const d = h("details", { className: "since" }, h("summary", {}, h("strong", {}, "Gegenüber vorher"), ...x.since.said.map(t => h("span", {}, t))));
  d.addEventListener("toggle", () => { if (d.open && d.children.length < 2) d.append(placeList(x.since.rows, [...x.since.old ? [["Vorher", x.since.old]] : [], ["Jetzt", x.id]], s => `${Math.max(1, Math.round(s.b - s.a))} s, ${s.text}`)); });
  return d;
}
// Szenen für die lange Fassung aussuchen: Standbild, auf Klick als Video, Haken davor. Nach dem Erstellen steht bei jeder, wo sie im neuen Film liegt
// Einen Übergang von Hand nachstellen: links die letzten Bilder davor, rechts die ersten danach. Doppelte oder fehlende sieht man sofort, verschoben wird bildweise
// what: long, short oder ads. by: [Anfang, Ende, Einsatzstelle] in Bildern
function seamBox(x, s, what, by, changed) {
  const url = b64 => URL.createObjectURL(new Blob([Uint8Array.from(atob(b64), c => c.charCodeAt(0))], { type: "image/jpeg" })), brief = what !== "long";
  const ask = edge => ({ id: x.id, what, scene: s.id, edge, s: by[0], e: by[1], p: by[2], ...s.raw ? { a: s.raw[0], b: s.raw[1] } : {} });
  const parts = (brief ? [["start", "Übergang", "Film davor", "Film danach"]] : [["start", "Übergang in die Szene", "Film", "Szene"], ["end", "Übergang zurück in den Film", "Szene", "Film"]]).map(([edge, title, left, right]) => {
    const pics = h("div", { className: "seampics" }), said = h("p", { className: "error", role: "alert" }), play = h("button", { type: "button" }, ico("play"), "Abspielen"); let no = 0, soon = 0;
    const side = (b64, name) => h("figure", {}, b64 ? h("img", { src: url(b64), alt: name }) : h("p", { className: "soft" }, "Hier beginnt oder endet der Film"), h("figcaption", {}, name));
    const draw = () => { clearTimeout(soon); const my = ++no; pics.classList.add("old"); soon = setTimeout(async () => { try { const r = await get("long_seam", ask(edge)); if (my !== no) return; said.textContent = ""; pics.replaceChildren(side(r.before, left), side(r.after, right)); } catch (e) { if (my === no) said.textContent = e.message; } if (my === no) pics.classList.remove("old"); }, 180); };
    play.addEventListener("click", attempt(async () => { play.disabled = true; try { const v = h("video", { controls: true, playsInline: true, autoplay: true, src: URL.createObjectURL(await get("long_seam", { ...ask(edge), play: 1 })) }); film.replaceChildren(v); } finally { play.disabled = false; } }));
    const film = h("div", { className: "seamfilm" }), lines = h("div", { className: "seamlines" });
    return { draw, lines, clear: () => film.replaceChildren(), box: h("section", {}, h("div", { className: "row" }, h("h4", {}, title), play), pics, h("div", { className: "seamwork" }, lines, film), said) };
  });
  const outs = [], frames = n => n ? `${n > 0 ? "+" : "−"}${Math.abs(n)} ${Math.abs(n) === 1 ? "Bild" : "Bilder"}` : "unverändert";
  const show = () => { outs.forEach((o, i) => { o.textContent = frames(by[i]); }); back.disabled = !by.some(Boolean); };
  const move = (i, n) => { by[i] += n; show(); for (const [k, p] of parts.entries()) if (brief || i === 2 || i === k) { p.clear(); p.draw(); } changed(); };
  const line = (name, i, why) => h("div", { className: "seamline", title: why }, h("span", {}, name), h("div", { className: "seg", role: "group", "aria-label": name }, ...[[-5, "−5"], [-1, "−1"], [1, "+1"], [5, "+5"]].map(([n, t]) => h("button", { type: "button", "aria-label": `${name}: ${t} ${Math.abs(n) === 1 ? "Bild" : "Bilder"}`, onclick: () => move(i, n) }, t))), outs[i] = h("output", {}));
  const lines = brief ? [line("Film läuft bis", 0, "Minus hört früher auf, Plus später"), line("Film geht weiter ab", 1, "Minus setzt früher wieder ein, Plus später")]
    : [line("Szene beginnt", 0, "Minus zeigt mehr vom Anfang, Plus weniger"), line("Szene endet", 1, "Minus hört früher auf, Plus später"), line("Stelle im Film", 2, "Wo der Film für die Szene unterbrochen wird")];
  const back = h("button", { type: "button", className: "quiet", onclick: () => { by.fill(0); show(); for (const p of parts) { p.clear(); p.draw(); } changed(); } }, "Zurücksetzen");
  if (brief) parts[0].lines.append(...lines); else { parts[0].lines.append(lines[0]); parts[1].lines.append(lines[1]); }          // jeder Regler steht bei dem Übergang, den er ändert
  show(); for (const p of parts) p.draw();
  return h("div", { className: "seambox" }, ...parts.map(p => p.box), h("div", { className: "seamlines" }, brief ? null : lines[2], h("div", { className: "row" }, back)));
}
function sceneBox(x, scenes, make, brief) {
  const what = brief === "ads" ? "ads" : brief ? "short" : "long", moved = scenes.map(() => [0, 0, 0]), secsOf = (s, i) => Math.max(0, s.secs + (moved[i][1] - moved[i][0]) / (s.fps || 25));
  const says = s => brief ? s.edge === "head" ? "ganz am Anfang" : s.edge === "tail" ? "ganz am Ende" : "" : [s.edge === "head" ? "vor dem ersten gemeinsamen Bild, oft Logo oder Werbung" : s.edge === "tail" ? "nach dem letzten gemeinsamen Bild, oft Abspann oder Werbung" : "", s.known !== null ? `gibt es im Film schon bei ${clock(s.known)}` : s.maybe !== null ? `vielleicht schon im Film bei ${clock(s.maybe)}` : "", s.credits ? "vermutlich nur der Abspann, er läuft hier langsamer" : !s.edge && !s.sure ? "Übergang vielleicht nicht bildgenau" : ""].filter(Boolean).join(", ");
  const url = b64 => URL.createObjectURL(new Blob([Uint8Array.from(atob(b64), c => c.charCodeAt(0))], { type: "image/jpeg" }));
  const sum = h("span", { role: "status" }), said = h("p", { className: "error", role: "alert" }), tell = h("p", { className: "soft", role: "status" }), ticks = [], after = [];
  const count = () => { const on = scenes.filter((s, i) => ticks[i].checked), n = scenes.reduce((t, s, i) => t + (ticks[i].checked ? secsOf(s, i) : 0), 0); sum.textContent = on.length ? `${on.length} von ${scenes.length} gewählt, zusammen ${clock(n)}` : "Keine Szene gewählt"; go.disabled = !on.length; };
  const row = (s, i) => {
    const long = s.secs < 90 ? `${Math.max(1, Math.round(s.secs))} s` : clock(s.secs), tick = ticks[i] = h("input", { type: "checkbox", checked: s.on, onchange: count, "aria-label": brief ? `Szene ${i + 1} weglassen` : `Szene ${i + 1} einsetzen` }), pic = h("button", { type: "button", className: "scenepic", title: "Szene ansehen" }, s.pic ? h("img", { src: url(s.pic), alt: "" }) : null, ico("play")), at = after[i] = h("span", { className: "soft" }), hand = h("span", { className: "soft" }); let box = null;
    const fine = h("button", { type: "button", className: "quiet", "aria-expanded": "false", title: "Bild für Bild nachstellen, wo der Übergang sitzt", onclick: () => { const open = !box; if (open) li.append(box = seamBox(x, s, what, moved[i], () => { hand.textContent = moved[i].some(Boolean) ? "von Hand nachgestellt" : ""; count(); })); else { box.remove(); box = null; } li.classList.toggle("open", open); fine.setAttribute("aria-expanded", String(open)); } }, "Übergang einstellen");
    pic.addEventListener("click", attempt(async () => { pic.disabled = true; try { const v = h("video", { controls: true, playsInline: true, autoplay: true, className: "scenepic", src: URL.createObjectURL(await get("long_clip", { id: x.id, a: s.a, b: s.b, ...brief ? { film: 1 } : {} })) }); pic.replaceWith(v); } finally { pic.disabled = false; } }));
    const li = h("li", {}, pic, h("div", {}, h("label", {}, tick, h("span", {}, h("strong", {}, `Bei ${clock(s.at)}`, `, ${long}`), says(s) ? h("span", { className: "soft" }, says(s)) : null, hand, at)), fine)); return li;
  };
  // Bei Werbung zählt die Reihenfolge der gewählten Stellen, sonst die Nummer
  const chosen = () => { const on = scenes.map((s, i) => [s, moved[i]]).filter((s, i) => ticks[i].checked), trim = Object.fromEntries(on.map(([s, by], k) => [what === "ads" ? k + 1 : s.id, by]).filter(([, by]) => by.some(Boolean))); return what === "ads" ? { spans: on.map(([s]) => s.raw), trim } : { pick: on.map(([s]) => s.id), trim }; };
  // Üblich bleibt das Bild des Films unverändert, wo nichts eingesetzt oder geschnitten wird. Ältere Fernseher können sich an den Nahtstellen stören
  const light = h("input", { type: "checkbox", checked: true }), lightly = h("label", { className: "light", title: "Neu kodiert werden nur die eingesetzten Szenen und wenige Bilder an den Schnitten, der übrige Film bleibt unverändert. Das geht schneller und kostet keine Qualität. Lässt es ein Film nicht zu, wird er ganz neu kodiert. Haken entfernen, falls dein Fernseher an einem Schnitt stockt" }, light, " Bild möglichst unverändert lassen");
  const list = h("ul", { className: "scenelist" }, ...scenes.map(row)), all = on => () => { for (const t of ticks) t.checked = on; count(); };
  const go = h("button", { type: "button", className: "primary", onclick: async () => { go.disabled = true; said.textContent = tell.textContent = ""; for (const a of after) a.textContent = "";
    try { tell.textContent = await make({ ...chosen(), whole: !light.checked, done: r => { for (const w of r.where || []) { const i = scenes.findIndex(s => s.id === w.id); if (i >= 0) after[i].textContent = `Im neuen Film bei ${clock(w.at)}`; } } }); } catch (e) { said.textContent = e.message; } count(); } }, what === "ads" ? "Ohne Werbung erstellen" : brief ? "Kurzfassung erstellen" : "Langfassung erstellen");
  // Wer lieber selbst schneidet, bekommt dieselbe Auswahl als Projekt
  const cutIt = what !== "long" ? null : h("button", { type: "button", title: "Für DaVinci Resolve, Premiere Pro und Shotcut. Die Szenen liegen schon an ihrem Platz, beide Filme sind ganz dabei, jede Kante lässt sich ziehen", onclick: async () => { cutIt.disabled = go.disabled = true; said.textContent = tell.textContent = "";
    try { tell.textContent = await make({ ...chosen(), what: "project" }); } catch (e) { said.textContent = e.message; } cutIt.disabled = false; count(); } }, "Als Projekt fürs Schnittprogramm");
  if (!scenes.length) return h("p", {}, what === "ads" ? "Keine Werbung gefunden." : brief ? "Der Film läuft schon überall in der neuen Sprache, es gibt nichts zu kürzen." : "Die andere Fassung hat keine zusätzlichen Szenen.");
  count(); return h("div", { className: "fitbox" }, h("div", { className: "row" }, h("button", { type: "button", onclick: all(true) }, "Alle"), h("button", { type: "button", onclick: all(false) }, "Keine"), sum), list, h("div", { className: "row" }, go, cutIt, lightly), tell, said);
}
// Titel und Einblendungen der Synchronfassung: je Stelle beide Bilder, angekreuzt wird, was übernommen werden soll
function titleBox(x, scenes, make) {
  const url = b64 => URL.createObjectURL(new Blob([Uint8Array.from(atob(b64), c => c.charCodeAt(0))], { type: "image/jpeg" })), ticks = [], sum = h("span", { role: "status" }), said = h("p", { className: "error", role: "alert" }), tell = h("p", { className: "soft", role: "status" });
  const count = () => { const n = ticks.filter(t => t.checked).length; sum.textContent = n ? `${n} von ${scenes.length} gewählt` : "Keine Stelle gewählt"; go.disabled = !n; };
  const go = h("button", { type: "button", className: "primary", onclick: async () => { go.disabled = true; said.textContent = tell.textContent = ""; try { tell.textContent = await make(scenes.filter((s, i) => ticks[i].checked).map(s => s.raw)); } catch (e) { said.textContent = e.message; } count(); } }, "Film mit diesen Titeln erstellen");
  const row = (s, i) => { ticks[i] = h("input", { type: "checkbox", onchange: count, "aria-label": `Stelle ${i + 1} übernehmen` });
    const pic = (b64, text, ask) => { const b = h("button", { type: "button", className: "scenepic", title: text + ": ansehen" }, b64 ? h("img", { src: url(b64), alt: text }) : null, ico("play"));
      b.addEventListener("click", attempt(async () => { b.disabled = true; try { b.replaceWith(h("video", { controls: true, playsInline: true, autoplay: true, className: "scenepic", src: URL.createObjectURL(await get("long_clip", { id: x.id, ...ask })) })); } finally { b.disabled = false; } })); return b; };
    return h("li", {}, pic(s.pic, "Film", { a: s.a, b: s.b, film: 1 }), pic(s.pic2, "Synchronfassung", { a: s.ga, b: s.gb }), h("div", {}, h("label", {}, ticks[i], h("span", {}, h("strong", {}, `Bei ${clock(s.at)}`, `, ${Math.max(1, Math.round(s.secs))} s`), s.text ? h("span", { className: "soft", "data-own": "" }, s.text.replace(/\n/g, " ").slice(0, 90)) : null)))); };
  const list = h("ul", { className: "scenelist" }, ...scenes.map(row)), all = on => () => { for (const t of ticks) t.checked = on; count(); }; count(); list.classList.add("titles");
  return h("div", { className: "fitbox" }, h("p", { className: "soft" }, "Links der Film, rechts die Synchronfassung. Stammt sie von einer Kassette, ist das Bild dort sichtbar schlechter."), h("div", { className: "row" }, h("button", { type: "button", onclick: all(true) }, "Alle"), h("button", { type: "button", onclick: all(false) }, "Keine"), sum), list, h("div", { className: "row" }, go), tell, said);
}
// Vor der langen Fassung: So sähen die eingesetzten Szenen aus, links im Film, rechts die Quelle. Gewählt wird an den Bildern
function fitBox(r, make) {
  const names = { auto: ["Wie der Film", "Derselbe Ausschnitt wie in den gemeinsamen Szenen."], whole: ["Ganzes Bild", "Nichts wird abgeschnitten, dafür gibt es schwarze Balken."], fill: ["Fläche füllen", "Keine Balken, an den Rändern fehlt etwas."] };
  // Eingebettete Bilddaten lässt die Seite nicht zu, deshalb als eigene Objekte
  const urls = new Map(), url = b64 => { if (!urls.has(b64)) urls.set(b64, URL.createObjectURL(new Blob([Uint8Array.from(atob(b64), c => c.charCodeAt(0))], { type: "image/jpeg" }))); return urls.get(b64); };
  let fit = "auto"; const pic = (src, text) => h("figure", {}, src ? h("img", { src: url(src), alt: text }) : h("p", { className: "soft" }, "Kein Bild"), h("figcaption", {}, text));
  const shots = h("div", { className: "fitshots" }), said = h("p", { className: "error", role: "alert" }), tell = h("p", { className: "soft" });
  const picks = h("div", { className: "seg", role: "group", "aria-label": "Bild der eingesetzten Szenen" }, ...Object.entries(names).map(([k, [n]]) => h("button", { type: "button", onclick: () => { fit = k; draw(); } }, n)));
  const go = h("button", { type: "button", className: "primary", onclick: async () => { go.disabled = true; said.textContent = ""; try { tell.textContent = await make(fit); } catch (e) { said.textContent = e.message; } go.disabled = false; } }, "Langfassung so erstellen");
  const draw = () => { [...picks.children].forEach((b, i) => b.setAttribute("aria-pressed", String(Object.keys(names)[i] === fit))); tell.textContent = names[fit][1];
    shots.replaceChildren(...r.scenes.flatMap(s => [pic(s.before, `Film bei ${clock(s.at)}`), pic(s[fit], "Eingesetzte Szene"), pic(s.source, "Quelle")])); };
  draw(); return h("div", { className: "fitbox" }, picks, tell, shots, h("div", { className: "row" }, go), said);
}
// Ist aller Synchronton im Film? Eine Zeile sagt es. Was übrig ist, lässt sich ansehen und einsetzen, ohne lange zu suchen
function usedBox(x) {
  if (!x.there || !x.has_project || x.cutter) return null;
  const line = h("p", { className: "used", hidden: true }), box = h("div", {}), bar = h("progress", { max: 1, hidden: true, "aria-label": "Fortschritt" }), said = h("span", { className: "soft", role: "status" });
  // Szenen im Original brauchen Untertitel. Die Funktion dafür fanden viele nicht, hier steht sie dort, wo man sie braucht
  const words = h("p", { className: "used", hidden: true }), wbar = h("progress", { max: 1, hidden: true, "aria-label": "Fortschritt" }), wsaid = h("span", { className: "soft", role: "status" }), wbox = h("div", {});
  const offer = w => { words.replaceChildren(h("strong", {}, w.n === 1 ? "Eine Szene läuft im Original" : `${w.n} Szenen laufen im Original`), ` (${clock(w.secs)}). `, w.more ? "Die vorhandenen Forced-Untertitel haben dafür keine Zeilen. " : "", h("button", { type: "button", className: "quiet", title: "Erkennt den Dialog dort und übersetzt ihn. Danach kannst du jeden Satz ansehen und verbessern", onclick: async e => { const b = e.currentTarget; b.disabled = true;
    try { const t = await work("gapsubs", { id: x.id }, r => { wbox.replaceChildren(gapList(r.look)); return r.text; })(wbar, wsaid); words.hidden = true; wsaid.textContent = t; } catch (e) { wsaid.textContent = e.message; } wbar.hidden = true; b.disabled = false; } }, w.more ? "Forced-Untertitel ergänzen" : "Untertitel dafür erstellen")); words.hidden = false; };
  // Deutlich leiser oder lauter als das Original: Beim Umschalten der Sprache erschrickt man sonst
  const loud = h("p", { className: "used", hidden: true }), lbar = h("progress", { max: 1, hidden: true, "aria-label": "Fortschritt" }), lsaid = h("span", { className: "soft", role: "status" }), gap = x.diag.map(d => /^Die neue Spur ist (?:insgesamt )?(\d+) dB (leiser|lauter) als das Original/.exec(d.title)).find(m => m && +m[1] >= 4);
  if (gap) { const b = h("button", { type: "button", className: "quiet", title: "Schreibt den Film daneben neu, ohne neue Analyse. Der bisherige bleibt", onclick: async () => { b.disabled = true; try { lsaid.textContent = await work("level", { id: x.id }, beside)(lbar, lsaid); loud.hidden = true; } catch (e) { lsaid.textContent = e.message; } lbar.hidden = true; b.disabled = false; } }, "Jetzt angleichen"); loud.replaceChildren(h("strong", {}, `Die neue Spur ist ${gap[1]} dB ${gap[2] === "leiser" ? "leiser" : "lauter"} als das Original.`), " ", b); loud.hidden = false; }
  get("dub_used", { id: x.id }).then(r => { if (r.words) offer(r.words); if (r.share === undefined) return; const n = r.scenes, pct = Math.min(100, Math.floor(r.share * 100)), left = n || r.edges >= 1.5;
    line.replaceChildren(h("strong", {}, left ? `Synchronton zu ${pct} % verwendet.` : "Synchronton vollständig verwendet."), " ",
      r.absent?.length ? h("strong", {}, r.absent.length === 1 ? `Deinem Film fehlt eine Szene (${clock(r.absent[0][1])} bei ${clock(r.absent[0][0])}). ` : `Deinem Film fehlen ${r.absent.length} Szenen (zusammen ${clock(r.absent.reduce((n, a) => n + a[1], 0))}). `) : n === 1 ? `Eine Szene (${clock(r.secs)}) ist nicht im Film. ` : n ? `${n} Szenen (zusammen ${clock(r.secs)}) sind nicht im Film. ` : r.edges >= 1.5 ? `Übrig sind nur Anfang und Ende (${clock(r.edges)}), meist Logo oder Abspann. ` : "",
      left ? h("button", { type: "button", className: "quiet", onclick: async e => { const b = e.currentTarget; b.disabled = true; try { const r = await work("long", { id: x.id, what: "list" }, r => r)(bar, said); said.textContent = ""; box.replaceChildren(sceneBox(x, r.scenes, async ({ done, ...more }) => { const t = await work("long", { id: x.id, ...more }, r => { done?.(r); return beside(r); })(bar, said); bar.hidden = true; said.textContent = ""; return t; })); } catch (e) { said.textContent = e.message; } bar.hidden = true; b.disabled = false; } }, "Ansehen") : "");
    line.hidden = false; }, () => {});
  return h("div", { className: "usedbox" }, line, bar, said, box, loud, lbar, lsaid, words, wbar, wsaid, wbox);
}
// Belege beim fertigen Film: eine Zahl und die Stellen, die zum Anhören bleiben
function proofBox(x) {
  if (!x.proof || !x.there) return null; const secs = x.proof.open.reduce((n, [a, b]) => n + b - a, 0);
  const d = h("details", { className: "since" }, h("summary", { title: "Gemeinsame Geräusche oder das Bild bestätigen dort, dass die Synchronfassung richtig liegt" }, h("strong", {}, `Zu ${Math.round(x.proof.share * 100)} % belegt`), h("span", {}, x.proof.open.length ? `${Math.max(1, Math.round(secs / 60))} min zum Anhören` : "nichts mehr anzuhören")));
  d.addEventListener("toggle", () => { if (d.open && d.children.length < 2) d.append(x.proof.open.length ? placeList(x.proof.open.map(([a, b]) => ({ a, b })), [["Ansehen", x.id]], s => `${Math.round(s.b - s.a)} s ohne Beleg`) : h("p", { className: "soft" }, "Überall, wo gesprochen wird, gibt es einen Beleg in der Nähe.")); });
  return d;
}
function proofDeed(x) {
  return deed("Belege messen", "Prüft an beiden Quellen, wo gemeinsame Geräusche oder das Bild die Lage bestätigen. Danach steht beim Film, wie viel noch anzuhören ist.", [["Messen", work("proof_film", { id: x.id }, async r => { await drawPast(); return r.text; })]]);
}
function diffDeed(x) {
  const box = h("div", {});
  return deed("Zwei Ergebnisse vergleichen", "Derselbe Film, einmal älter und einmal neuer gerechnet: nur die Stellen, die sich unterscheiden, zum Anhören nacheinander.", [["Vergleichen", async () => {
    const { items } = await get("results_like", { id: x.id }); if (!items.length) return "Unter „Fertig“ steht kein zweites Ergebnis aus denselben zwei Dateien. Liegt es noch auf der Platte, nimm es mit „Ordner aufnehmen“ dazu.";
    const pick = h("select", { "aria-label": "Mit diesem Ergebnis" }, ...items.map(i => h("option", { value: i.id }, i.name))), out = h("div", {}), said = h("p", { role: "status" });
    const run = attempt(async () => { said.textContent = "wird verglichen …"; const r = await get("result_diff", { id: x.id, other: pick.value }); said.textContent = r.text; out.replaceChildren(r.rows.length ? placeList(r.rows, [["Vorher", r.old], ["Jetzt", r.new]], s => `${Math.max(1, Math.round(s.b - s.a))} s, ${s.text}`) : "", h("div", { className: "row" }, h("button", { type: "button", onclick: () => saveText(r.full, "DubSplice-Vergleich.txt") }, "Als Text speichern"))); });
    pick.addEventListener("change", run); box.replaceChildren(items.length > 1 ? h("label", { className: "row" }, "Mit", pick) : "", said, out); await run(); return ""; }]], box);
}
// Untertitel für Originalstellen durchsehen: Bild, Original und Übersetzung nebeneinander. Jede Änderung ist sofort gespeichert
function gapList(r) {
  const said = h("p", { className: "soft", role: "status" }, "Leere Zeilen fallen weg. Änderungen sind sofort gespeichert."), seen = new IntersectionObserver(all => { for (const e of all.filter(x => x.isIntersecting)) { seen.unobserve(e.target); e.target.fetchIt(); } }, { rootMargin: "200px" });
  let last = Promise.resolve();          // der Reihe nach, sonst überholt ein älterer Stand den neueren
  const keep = () => { last = last.then(async () => { said.className = "soft"; try { const n = (await post("gapsubs_save", { path: r.film, out: r.out, cues: r.cues })).lines; said.textContent = n === 1 ? "Gespeichert, 1 Untertitel." : `Gespeichert, ${n} Untertitel.`; } catch (e) { said.className = "error"; said.textContent = e.message; } }); };
  return h("div", {}, said, h("ol", { className: "fix" }, ...r.cues.map(c => {
    const img = h("img", { alt: `Bild bei ${clock(c.a)}` });
    img.fetchIt = () => get("still", { path: r.film, t: ((c.a + c.b) / 2).toFixed(1) }).then(b => { img.src = URL.createObjectURL(b); img.onload = () => URL.revokeObjectURL(img.src); }, () => { img.hidden = true; });
    seen.observe(img);
    return h("li", {}, img, h("div", {}, h("small", { className: "soft" }, clock(c.a) + (c.was ? `, im Original: ${c.was}` : "")),
      h("textarea", { rows: 2, value: c.text, "aria-label": `Untertitel bei ${clock(c.a)}`, onchange: e => { c.text = e.target.value; keep(); } }),
      r.track === null ? null : h("button", { type: "button", className: "quiet", onclick: attempt(async () => { await play(await get("track_clip", { path: r.film, track: r.track, t: c.a.toFixed(1) })); }) }, "Original anhören")));
  })));
}
// Klappt etwas unter der Zeile auf und zu
const folds = el => { el.hidden = true; return async () => { el.hidden = !el.hidden; if ("open" in el) el.open = !el.hidden; }; };
// Eine Gruppe: links Symbol und Thema, rechts ihre Zeilen. Dieselbe Ordnung wie auf der Seite „Einstellungen“
const ICONS = { split: "M4 5.500h16v13H4zM12 5.500v13", ribbon: "M7 4h10v16l-5-4-5 4z", stretch: "M4 6v12M20 6v12M7.500 12h9M10 9l-3 3 3 3M14 9l3 3-3 3", extend: "M4 7h7v10H4zM11 9.500h4v5h-4M15 9.500h5v5h-5", copy: "M8 8h11v11H8zM5 16V5h11", paste: "M7 5H5v15h14V5h-2M9 3h6v4H9zM12 10v7M9 14.500l3 3 3-3", help: "M12 3.500a8.500 8.500 0 1 0 0 17 8.500 8.500 0 0 0 0-17zM12 11v5.500M12 7.500v.01", back: "M8.500 5L4 9.500 8.500 14M4.500 9.500H14a5 5 0 0 1 0 10H9", again: "M15.500 5L20 9.500 15.500 14M19.500 9.500H10a5 5 0 0 0 0 10h5", pointer: "M6 4l12 8-5.500 1.200L15.500 19l-2.700 1.200L10 14.500 6 18z", scissors: "M8.500 7.500a2.500 2.500 0 1 1-5 0 2.500 2.500 0 0 1 5 0zM8.500 16.500a2.500 2.500 0 1 1-5 0 2.500 2.500 0 0 1 5 0zM8 9l12 8M8 15l12-8", link: "M4 8h6v8H4zM14 8h6v8h-6zM10 12h4", slide: "M3 12h18M6 9l-3 3 3 3M18 9l3 3-3 3M9 6h6v12H9z", fade: "M4 18L14 6h6M4 18h16", wave: "M3 12c2-5 4-5 6 0s4 5 6 0 4-5 6 0", speaker: "M7 4h10v16H7zM12 8h.01M12 17a2.500 2.500 0 1 0 0-5 2.500 2.500 0 0 0 0 5z", mend: "M4 5.500h16v13H4zM9 12h6M12 9v6", pencil: "M5 19l1-4L16 5l3 3L9 18zM14 7l3 3", longer: "M12 8v8M8 12H3M5.500 9.500L3 12l2.500 2.500M16 12h5M18.500 9.500L21 12l-2.500 2.500", shorter: "M12 6v12M3 12h6M6.500 9.500L9 12l-2.500 2.500M21 12h-6M17.500 9.500L15 12l2.500 2.500", block: "M12 20a8 8 0 1 0 0-16 8 8 0 0 0 0 16zM6.500 6.500l11 11", undo: "M8 5L4 9l4 4M4 9h10a5 5 0 0 1 0 10h-3", layers: "M12 4l8 4-8 4-8-4zM4 12l8 4 8-4M4 16l8 4 8-4", flag: "M6 20V5h11l-2.500 3.500L17 12H6", box: "M4 8l8-4 8 4v8l-8 4-8-4zM4 8l8 4 8-4M12 12v8", play: "M8 5.500l10 6.500-10 6.500z", clock: "M12 20a8 8 0 1 0 0-16 8 8 0 0 0 0 16zM12 8v4l3 2", columns: "M4 5h7v14H4zM13 5h7v14h-7z", gauge: "M4 17a8 8 0 1 1 16 0M12 17l4-5", repeat: "M5 11a7 7 0 0 1 12-4l2 2M19 5v4h-4M19 13a7 7 0 0 1-12 4l-2-2M5 19v-4h4", swap: "M5 8h13M15 5l3 3-3 3M19 16H6M9 13l-3 3 3 3", tasks: "M4 6.500l1.500 1.500L8 5M4 16.500L5.500 18 8 15M11.500 7H20M11.500 17H20", tune: "M4 7h8M16 7h4M4 17h4M12 17h8M14 5v4M10 15v4", folder: "M4 6.500h5.500l2 2.500H20v9.500H4z", star: "M12 4l2.4 5 5.6.7-4.1 3.8 1 5.5-4.9-2.7L7.100 19l1-5.500L4 9.700 9.600 9z", sound: "M4 10v4h3l5 4V6L7 10zM15.500 9a4 4 0 0 1 0 6M18 6.500a8 8 0 0 1 0 11", picture: "M4 5.500h16v13H4zM4 15l4.500-4 4 3.500 3-2.500 4.500 4M15.500 9.500h.01", cut: "M6.500 8.500a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM6.500 19.500a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM8 8l11 9M8 16l11-9",
  subs: "M4 5h16v11h-9l-4 3.500V16H4zM7.500 9h9M7.500 12h5", words: "M4 5.500h16v13H4zM7 12h4M13 12h4M7 15.500h7", file: "M6 3.500h8l4 4v13H6zM14 3.500v4h4", check: "M5 12.500l4.500 4.500L19 7.500", share: "M12 15V4M8 7.500L12 4l4 3.500M5 13v7h14v-7", note: "M5 19l1-4L16 5l3 3L9 18z" };
function ico(name) {
  const s = document.createElementNS(NS, "svg"), p = document.createElementNS(NS, "path"); s.setAttribute("viewBox", "0 0 24 24"); s.setAttribute("class", "ico"); s.setAttribute("aria-hidden", "true"); p.setAttribute("d", ICONS[name]); s.append(p); return s;
}
const forPro = e => { e?.classList.add("pro"); return e; };
const group = (icon, title, ...rows) => { rows = rows.filter(Boolean); return rows.length ? h("section", { className: "group" }, h("h4", {}, ico(icon), title), h("ul", {}, ...rows)) : null; };
// Freiwilliges nach Thema. Passt etwas besonders zu diesem Film, steht es zuoberst
function choices(x, play, gaps) {
  const gapBox = h("div", {});
  const lab = soundLab(x), plans = planBox(x, play);
  // Synchronton ohne Lücke: erst nachsehen, wie viel Bild es dafür gibt, dann in der Zeile bestätigen. Der Plan wird dabei nur einmal gerechnet
  const keep = h("input", { type: "text", spellcheck: false, placeholder: "0:00-1:52" }), sure = h("div", { className: "row", hidden: true }), write = h("button", { type: "button", className: "primary" }, "So schreiben");
  sure.append(h("label", { className: "field" }, "Hier das Bild der Synchronfassung behalten, etwa im Vorspann mit übersetzten Titeln (freiwillig)", keep), write);
  const recut = deed("Synchronton ohne Lücke", "Das Bild wird nach dem Schnitt der Synchronfassung gebaut. Lohnt sich, wenn sonst viel im Originalton bliebe.", [["Nachsehen", async (bar, said) => {
    sure.hidden = true; const r = await work("recut", { id: x.id, check: true }, r => r)(bar, said); sure.hidden = !r.worth; return r.text; }]], sure);
  write.addEventListener("click", async () => {
    const bar = recut.querySelector("progress"), said = recut.querySelector("[role=status]"); write.disabled = true; said.className = "soft";
    try { said.textContent = await work("recut", { id: x.id, keep: keep.value }, beside)(bar, said); sure.hidden = true; } catch (e) { said.textContent = e.message; said.className = "error"; }
    bar.hidden = true; write.disabled = false;
  });
  const fits = h("div", {}), cuts2 = h("div", {}), cuts3 = h("div", {}), heads = h("div", {});
  // Nach der langen Fassung: gleich ansehen, oder im Schnittbericht nachlesen, was dazugekommen ist
  const next = h("div", { className: "row", hidden: true }), long = ({ done, ...more }) => async (bar, said) => { next.hidden = true; const t = await work("long", { id: x.id, ...more }, r => { done?.(r); return beside(r); })(bar, said), tell = h("span", { className: "soft", role: "status" }); if (more.what === "project") return t;          // da gibt es noch keinen Film zum Abspielen
    next.replaceChildren(h("button", { type: "button", onclick: attempt(() => post("made_open", {})) }, "Neuen Film abspielen"), more.scenes || more.what ? "" : h("button", { type: "button", onclick: attempt(async e => { const b = e.currentTarget; b.disabled = true; try { tell.textContent = await work("cuts", { id: x.id, texts: false, long: true, english: ENGLISH }, r => `${r.missing} Szenen fehlen, ${r.extra} sind zusätzlich. Der Bericht ist geöffnet.`)(bar, tell); } finally { b.disabled = false; bar.hidden = true; } }) }, "Schnittbericht erstellen"), tell); next.hidden = false; return t; };
  const best = gaps ? group("star", "Empfohlen", recut) : null; best?.classList.add("best");
  return h("div", {}, h("p", { className: "soft" }, "Alles freiwillig. Dein Film bleibt immer liegen, das Ergebnis kommt als eigene Datei daneben."), best,
    group("sound", "Ton", deed("Klang auswählen", "Dieselbe Stelle in mehreren Bearbeitungen anhören und die beste nehmen.", [["Anhören", folds(lab)]], lab),
      deed("Leiernden Ton glätten", "Für alte Bänder, deren Musik schwankt.", [["Glätten", work("steady", { id: x.id })]]),
      deed("Raumklang 5.1", "Musik und Geräusche vom Original, Stimmen aus der Synchronfassung.", [["Erstellen", work("surround", { id: x.id })], ["Mit lauteren Stimmen", work("surround", { id: x.id, voices: 4 })]])),
    group("picture", "Bild", deed("Besseres Bild verwenden", "Der fertige Ton kommt auf eine andere Bilddatei, deine Änderungen wandern mit.", [["Datei wählen", async () => browse("file", "Neue Referenz wählen (Bild und Originalton)", conf.last_dir, async p => { await post("with_ref", { id: x.id, ref: p }); await poll(); scrollTo({ top: 0 }); })]]),
      deed("Bildformat berichtigen", "Wenn alles zu breit oder zu schmal wirkt. Das Bild wird nicht neu kodiert.", [["4:3", work("aspect", { id: x.id, shape: "4:3" }, beside)], ["16:9", work("aspect", { id: x.id, shape: "16:9" }, beside)]]),
      deed("Gestörtes Bild ersetzen", "Sucht Bildfehler und nimmt dort das Bild der anderen Fassung.", [["Suchen", work("long", { id: x.id, what: "mend" }, beside)]]),
      deed("Titel der Synchronfassung übernehmen", "Findet Titel und Einblendungen, die nur die Synchronfassung übersetzt zeigt. Du siehst beide Bilder und wählst aus.", [["Suchen", async (bar, said) => {
        const r = await work("long", { id: x.id, what: "titlelist" }, r => r)(bar, said); if (!r.scenes.length) return "Keine andere Schrift gefunden.";
        heads.replaceChildren(titleBox(x, r.scenes, spans => work("long", { id: x.id, what: "titles", spans }, beside)(bar, said))); return ""; }]], heads)),
    group("cut", "Schnitt", deed("Stellen von Hand korrigieren", "Öffnet den Film im Editor: Sätze verschieben oder Originalton wählen, dann neu schreiben. Ohne neue Analyse.", [["Im Editor öffnen", async () => { await intoEditor(x.project); return ""; }]]),
      gaps ? null : recut, deed("Langfassung (Composite)", "Setzt Szenen ein, die es nur in der anderen Fassung gibt, samt Bild und Ton. Vorher siehst du jede Szene und wählst aus.", [["Szenen ansehen und auswählen", async (bar, said) => { const r = await work("long", { id: x.id, what: "list" }, r => r)(bar, said); fits.replaceChildren(sceneBox(x, r.scenes, more => long(more)(bar, said))); return ""; }], ["Alle neuen einsetzen", long({ sure: false })], ["Nur die Szenen einzeln", long({ scenes: true })], ["Bild vorher ansehen", async (bar, said) => { const r = await work("long", { id: x.id, what: "look" }, r => r)(bar, said); fits.replaceChildren(fitBox(r, fit => long({ sure: false, fit })(bar, said))); return ""; }]], h("div", {}, fits, next)),
      deed("Kurzfassung", "Lässt Stellen weg, die im Original laufen. Vorher siehst du jede und wählst aus.", [["Stellen ansehen und auswählen", async (bar, said) => { const r = await work("long", { id: x.id, what: "shortlist" }, r => r)(bar, said); cuts2.replaceChildren(sceneBox(x, r.scenes, more => long({ ...more, what: "short" })(bar, said), true)); return ""; }], ["Alle weglassen", long({ what: "short" })]], cuts2),
      deed("Werbung herausschneiden", "Sucht Werbeblöcke im Bild. Vorher siehst du jede Stelle und wählst aus.", [["Suchen", async (bar, said) => {
      const r = await work("long", { id: x.id, what: "adlist" }, r => r)(bar, said); if (!r.scenes.length) return "Keine Werbung gefunden.";
      cuts3.replaceChildren(h("p", { className: "soft" }, "Nur ein Verdacht. Sieh nach, dass dort keine Szene des Films läuft."), sceneBox(x, r.scenes, more => long({ ...more, what: "noads" })(bar, said), "ads")); return "";
    }]], cuts3),
      deed("Früheren Schnittplan zurückholen", "Nach jedem neuen Anpassen bleibt der vorige Stand erhalten.", [["Ansehen", folds(plans)]], plans)),
    group("words", "Untertitel", deed("Untertitel für Szenen im Original", "Erkennt den Dialog dort und übersetzt ihn.", [["Erstellen", work("gapsubs", { id: x.id }, r => { gapBox.replaceChildren(gapList(r.look)); return r.text; })], ["Ansehen und verbessern", async () => { gapBox.replaceChildren(gapList(await get("gapsubs_look", { id: x.id }))); return ""; }]], gapBox),
      deed("Untertitel für Schilder und Briefe", "Liest ab, was nur die Synchronfassung übersetzt im Bild zeigt.", [["Erstellen", work("signs", { id: x.id })]])));
}
// Paket zum Weitergeben
function handoff(where, sources) {
  const said = h("span", { className: "soft", role: "status" }), bar = h("progress", { max: 1, value: 0, className: "short", hidden: true });
  const s = h("select", { "aria-label": "Paket zum Weitergeben", onchange: async e => {
    const v = e.target.value; e.target.selectedIndex = 0;
    if (!v) return;
    bar.hidden = false; s.disabled = true;
    try { said.textContent = `Gespeichert, neben dem Film: ${(await side("handoff", { ...where, sources: v === "src" }, bar, said)).name}`; } catch (x) { said.textContent = x.message; }
    bar.hidden = true; s.disabled = false;
  } }, ...[["", "Paket zum Weitergeben …"], ["film", "Befunde und kurze Ausschnitte (ZIP)"], ...sources ? [["src", "Dazu der Ton beider Quellen an diesen Stellen"]] : []].map(([v, t]) => h("option", { value: v }, t)));
  return h("span", { className: "row" }, s, bar, said);
}
// Datenrate des Bildes über den Film
function ratePlot(x) {
  if (!(x.rates?.length > 3)) return null;
  const top = Math.max(...x.rates), s = document.createElementNS(NS, "svg"), p = document.createElementNS(NS, "polyline"), ticks = h("div", { className: "ticks", "aria-hidden": "true" });
  s.setAttribute("viewBox", "0 0 1000 120"); s.setAttribute("preserveAspectRatio", "none"); s.setAttribute("role", "img"); s.setAttribute("aria-label", "Datenrate des Bildes über den Film");
  p.setAttribute("points", x.rates.map((v, i) => `${i / (x.rates.length - 1) * 1000},${118 - v / top * 112}`).join(" ")); s.append(p);
  new ResizeObserver(() => scale(ticks, 0, x.dur)).observe(ticks);
  return h("figure", { className: "tempo" }, h("figcaption", {}, `Datenrate des Bildes, höchstens ${top >= 1e6 ? (top / 1e6).toFixed(1).replace(".", ",") + " Mbit/s" : Math.round(top / 1000) + " kbit/s"}`), s, ticks);
}
// Fehlende Stimmen: anhören, ankreuzen, dort den Originalton nehmen
function fillBox(places, play) {
  const on = places.map(() => h("input", { type: "checkbox" })), go = h("button", { type: "button", disabled: true, onclick: attempt(async () => {
    await post("refill", { places: places.filter((_, i) => on[i].checked) }); await poll(); openMode("jobs"); }) }, "Dort den Originalton nehmen");
  on.forEach(x => x.addEventListener("change", () => { go.disabled = !on.some(y => y.checked); }));
  return h("details", {}, h("summary", {}, "Hier den Originalton nehmen"), h("ul", { className: "picks" }, ...places.map(([a, b], i) => h("li", { className: "row" }, h("label", { className: "row" }, on[i], `${clock(a)} bis ${clock(b)}`), h("button", { type: "button", className: "quiet", onclick: () => play(a) }, "Ansehen")))),
    h("div", { className: "row" }, go, h("span", { className: "soft" }, "Ohne neue Analyse. Der Film bleibt, das Ergebnis liegt daneben.")));
}
// Gesamtnote in zwei Hälften: Was hat DubSplice geleistet, was gibt die Synchronfassung her?
const sidesLine = s => s && s.fit != null && s.source != null ? h("small", { className: "halves", title: "Anpassung: Synchronität und Übergänge. Quelle: Vollständigkeit, Klang und Lautstärke, also vor allem, was die Synchronfassung mitbringt." }, h("span", {}, `Anpassung ${s.fit}`), h("span", {}, `Quelle ${s.source}`)) : "";
function drawDoctor(r) {
  const plain = r.own || hides("grade");          // der eigene Dub wird geprüft, aber nicht benotet
  const state = h("p", { className: "soft", role: "status" }), count = () => { state.textContent = openLeft(r.items); };
  count();
  // Was als „kein Fehler“ abgehakt ist, zählt nicht mehr: Note und Zahl der Stellen rechnen sofort mit
  const total = h("span", {}), marks = h("ul", { className: "marks" }), score = x => {
    total.replaceChildren(h("span", { className: "found" }, x.grade), plain ? "" : h("span", { className: "soft" }, ` ${x.total} von 100`), plain ? "" : sidesLine(x.sides));
    marks.replaceChildren(...x.parts.map(p => { const e = h("li", {}, plain ? null : h("strong", { className: "num" }, p.points === null ? "–" : String(p.points)), h("span", {}, p.name), h("small", {}, p.text)); e.style.setProperty("--v", plain ? "0%" : `${p.points || 0}%`); return e; }));
  };
  score(r);
  const c = r.changes, news = c ? h("p", {}, (plain ? "Seit der letzten Prüfung: " : `Seit der letzten Prüfung (${c.was} Punkte): `) + ([...c.new.map(t => `neu „${t}“`), ...c.gone.map(t => `nicht mehr da „${t}“`)].join(", ") || "nichts Neues") + ".") : "";
  const { box, play } = clipBox((t, which, ear) => get("doctor_clip", { t, which, ...ear }), [...r.tracks].sort((a, b) => (b[0] === r.dub) - (a[0] === r.dub)), (t, which) => get("spectrum", { t, which }));      // dieselbe Stelle in jeder Sprache der Datei
  $("dr-result").replaceChildren(
    h("div", { className: "dr-head" }, h("div", {}, h("h2", {}, r.name), h("p", { className: "soft" }, r.orig_name ? `${r.dub_name} verglichen mit ${r.orig_name}` : r.dub_name)),
      h("p", { className: "dr-total" }, total)),
    marks, h("p", { className: "soft" }, r.own ? "Dein eigener Dub: Du siehst, wo er vom Originalton abweicht, eine Note gibt es nicht. Was Absicht ist, hakst du mit „Kein Fehler“ ab." : "Gemessen wird, wo die Spur vom Originalton abweicht. Ob das Absicht ist oder stört, entscheidest du: Mit „Kein Fehler“ zählt ein Befund nicht mehr mit."),
    news, state,
    drPrev && !plain ? h("table", { className: "versus" }, h("thead", {}, h("tr", {}, h("th", {}, ""), h("th", {}, drPrev.name), h("th", {}, r.name))), h("tbody", {}, h("tr", {}, h("th", {}, "Gesamt"), h("td", {}, String(drPrev.total)), h("td", {}, String(r.total))),
      ...r.parts.map((x, i) => { const o = drPrev.parts[i].points, n = x.points; return h("tr", {}, h("th", {}, x.name), h("td", { className: o > n ? "best" : "" }, o === null ? "–" : String(o)), h("td", { className: n > o ? "best" : "" }, n === null ? "–" : String(n))); }))) : "",
    r.can_repair ? h("div", { className: "row" }, h("button", { type: "button", className: "primary", onclick: attempt(async () => { await post("repair"); await poll(); openMode("jobs"); }) }, "Beheben"),
      h("span", { className: "soft" }, "Richtet die Synchronspur neu am Originalton aus und füllt Aussetzer. Der Film bleibt, das Ergebnis liegt daneben.")) : "",
    r.whistle ? whistleRow(r) : "",
    tour(r.items, t => get("doctor_clip", { t: Math.max(0, t), which: r.dub, n: 6 }), async (d, x) => { const m = await post("issue", { issue: d.id, title: d.title, ...x }); if (m.parts) Object.assign(r, { total: m.total, grade: m.grade, parts: m.parts, sides: m.sides }); return m; }, () => drawDoctor(r)) || "",
    drStrip(r, play),
    h("div", { className: "dr-body" }, box, r.items.length ? h("dl", { className: "diag" }, ...r.items.flatMap(d => [h("dt", {}, h("span", { className: "lv " + d.level.split(" ").pop() }, d.level), " ", d.title),
      h("dd", {}, d.places.length ? h("div", { className: "row places" }, ...d.places.slice(0, 14).map(([a]) => h("button", { type: "button", title: "Stelle abspielen", "data-t": a, onclick: e => play(a, matchMedia("(min-width: 64rem)").matches ? null : e.currentTarget) }, clock(a))),
        d.places.length > 14 ? h("span", { className: "soft" }, `und ${d.places.length - 14} weitere im Bericht`) : null) : null,
        r.project && d.places.length ? h("div", { className: "row" }, fixButton(r.project, d.places, r.start)) : null,
        r.can_fill && d.places.length && /fehlen Stimmen/.test(d.title) ? fillBox(d.places, play) : null,
        /mitsamt Stimmen/.test(d.title) ? h("div", { className: "row" }, h("button", { type: "button", onclick: () => browse("file", "Quelle der Synchronfassung wählen", conf.last_dir, p => { drSource = p; doctor(r.path); }) }, "Lief das schon in der Quelle so?"), h("button", { type: "button", onclick: () => filmSubs(r.path) }, "Untertitel dafür erstellen")) : null,
        d.cause ? h("p", {}, "Ursache: " + d.cause) : null, d.advice ? h("p", {}, "Was tun: " + d.advice) : null, issueBox(d, {}, m => { count(); if (m?.parts) { Object.assign(r, { total: m.total, grade: m.grade, parts: m.parts, sides: m.sides }); score(r); } }))])) : h("p", {}, "Nichts gefunden.")),
    ...r.notes.map(t => h("p", { className: "soft" }, t)),
    h("div", { className: "row" }, h("button", { type: "button", onclick: attempt(() => post("doctor_report", { english: ENGLISH })) }, "Bericht speichern und öffnen"),
      h("button", { type: "button", onclick: attempt(async e => { const b = e.currentTarget, t = (await get("doctor_english")).text; try { await navigator.clipboard.writeText(t); b.textContent = "Kopiert"; } catch { prompt("Englischer Bericht zum Kopieren:", t); } }) }, "Auf Englisch kopieren"),
      h("button", { type: "button", onclick: attempt(async e => { const b = e.currentTarget, out = h("p", { className: "soft", role: "status" }, "Paketlisten werden gelesen …"); b.disabled = true; b.closest(".row").after(out);
        try { const x = await get("packets"); out.replaceWith(h("div", {}, ratePlot(x), h("ul", { className: "notes" }, ...x.lines.map(t => h("li", {}, t))))); } catch (y) { out.textContent = y.message; } }) }, "Datei von innen"),
      h("button", { type: "button", onclick: () => browse("file", "Zweite Fassung desselben Films wählen", conf.last_dir, p => { doctor(p, r); }) }, "Mit anderer Fassung vergleichen"), r.items.some(d => d.places.length) ? markerPick({}) : null, handoff({}, false)));
}
$("dr-go").addEventListener("click", () => browse("file", "Fertigen Film wählen", conf.last_dir, p => { doctor(p); }));
$("dr-own").checked = localStorage.getItem("dr-own") === "1"; $("dr-own").addEventListener("change", e => localStorage.setItem("dr-own", e.target.checked ? "1" : ""));
$("dr-stop").addEventListener("click", attempt(() => post("side_stop")));

// ---------------------------------------------------------------- Datei prüfen und reparieren
async function filmSubs(path) {
  pickPlace($("p-forced")); $("fs-error").textContent = $("fs-result").textContent = ""; $("fs-text").textContent = "Startet …";
  $("fs-go").disabled = true; $("fs-busy").hidden = $("fs-stop").hidden = false;
  $("fs-list").replaceChildren();
  try { const r = await side("film_subs", { path }, $("fs-bar"), $("fs-text")); $("fs-result").textContent = r.text; $("fs-list").replaceChildren(gapList(r.look)); } catch (e) { $("fs-error").textContent = e.message; }
  $("fs-go").disabled = false; $("fs-busy").hidden = $("fs-stop").hidden = true;
}
$("fs-go").addEventListener("click", () => browse("file", "Fertigen Film wählen", conf.last_dir, filmSubs));
$("fs-stop").addEventListener("click", attempt(() => post("side_stop")));
$("fi-stop").addEventListener("click", attempt(() => post("side_stop")));

// ---------------------------------------------------------------- Kleine Werkzeuge: Jedes beschreibt sich im Programm selbst, hier entsteht daraus die Seite
const base = p => p.split(/[\\/]/).pop();
// Welcher Film ist das? Plakat, Titel und Links zur gewählten Datei. Nachgeschlagen wird nur, was unter „Einstellungen“ erlaubt ist
async function filmBanner(box, path) {
  box.hidden = true; box.replaceChildren(); box.dataset.path = path;
  if (/\.(srt|ass|ssa|vtt|sup|idx)$/i.test(path)) return;
  const where = { path, cover: 1 }, same = () => box.dataset.path === path, { card: c } = await get("film_card", where).catch(() => ({})); if (!same()) return;
  const pic = await get("film_picture", where).catch(() => null); if (!same() || !c && !pic) return;
  const facts = c ? [c.mins ? `${c.mins} Minuten` : "", c.genres?.join(", "), c.director?.length ? `Regie: ${c.director.join(", ")}` : ""].filter(Boolean) : [];
  box.replaceChildren(pic ? h("img", { alt: "", src: URL.createObjectURL(pic) }) : "", h("div", {}, c ? h("strong", { "data-own": "" }, c.title + (c.year ? ` (${c.year})` : "")) : "", c && c.original && c.original !== c.title ? h("span", { className: "soft", "data-own": "" }, c.original) : "", ...facts.map(f => h("span", { className: "soft" }, f)), c?.plot ? h("p", { className: "soft plot", "data-own": "" }, c.plot) : "", filmLinks(linkBox(), where)));
  box.hidden = false;
}
// Ein Feld bauen. vals[key] liefert seinen Wert, tracks füllt Spurlisten, sobald die Datei bekannt ist
// Dieselbe Datei in mehreren Werkzeugen: Was zuletzt gewählt oder geschrieben wurde, steht im nächsten mit einem Klick bereit
const toolFiles = { used: "", made: "" }, FILM_FILE = /\.(mkv|mp4|avi|ts|m2ts|mpg|vob|mov|webm)$/i;
function offerFiles(box, now, take) {
  const list = [["Ergebnis übernehmen", toolFiles.made], ["Dieselbe Datei nehmen", toolFiles.used]].filter(([, p], i, all) => p && p !== now && !all.slice(0, i).some(x => x[1] === p));
  box.hidden = !list.length; box.replaceChildren(...list.map(([name, p]) => h("button", { type: "button", className: "quiet", title: p, onclick: attempt(() => take(p)) }, h("span", {}, name), ": ", h("span", { "data-own": "" }, base(p)))));
}
const toolSet = (name, ctl, soft) => h("div", { className: "set" }, h("div", {}, h("h3", {}, name), soft || null), h("div", {}, ctl));
function toolField(f, t, vals, tracks, now, start, ask) {
    const label = { "aria-label": f.name };
    if (f.kind === "flag") { const b = h("input", { type: "checkbox", checked: !!f.value, ...label }); vals[f.key] = () => b.checked; return toolSet(f.name, h("label", { className: "switch only" }, b)); }
    if (f.kind === "choice" || f.kind === "lang" || f.kind === "track") {
      const s = h("select", label, ...f.kind === "choice" ? f.options.map(([v, n]) => h("option", { value: v }, n)) : f.kind === "lang" ? [h("option", { value: "" }, "Von selbst erkennen"), ...conf.langs.map(l => h("option", { value: l[0] }, l[1]))] : []), box = toolSet(f.name, s);
      if (f.kind === "track") { box.hidden = true; tracks.push(() => { s.replaceChildren(...now().audio.map((a, i) => h("option", { value: i + 1 }, a.text || `Spur ${i + 1}`))); box.hidden = now().audio.length < 2; }); }
      vals[f.key] = () => s.value; return box;
    }
    if (["file", "subs", "dir"].includes(f.kind)) {
      const name = h("p", { className: "soft" }, ""); let p = "";
      const kind = ["cover", "scene"].includes(t.id) ? "image" : ["subs", "dir"].includes(f.kind) ? f.kind : t.id === "add" ? "any" : "file", drop = h("button", { type: "button", className: "quiet", hidden: true, onclick: () => { p = ""; name.textContent = ""; drop.hidden = true; } }, "Entfernen");
      vals[f.key] = () => p; return toolSet(f.name, h("div", { className: "row" }, h("button", { type: "button", onclick: () => browse(kind, f.name, start() || conf.last_dir, async x => { p = x; name.replaceChildren(h("span", { "data-own": "" }, base(x))); drop.hidden = false; }) }, "Wählen"), drop), name);
    }
    if (f.kind === "lines") {
      const a = h("textarea", { rows: 10, spellcheck: false, className: "wide", ...label }); vals[f.key] = () => a.value;
      return h("div", { className: "toollines" }, h("div", { className: "row" }, ...f.fill.map(([k, n]) => h("button", { type: "button", className: "quiet", onclick: () => { ask(k, x => { a.value = x; }); } }, n))), a);
    }
    const i = h("input", { type: f.kind === "number" ? "number" : "text", value: f.value ?? "", placeholder: f.hint || "", spellcheck: false, step: "any", ...label }); vals[f.key] = () => i.value; vals[f.key].el = i; return toolSet(f.name, i);
}
// Zeitleiste zum Schneiden: Vorschaubild, Bilder quer durch den Film, darunter eine Minute rund um den gewählten Griff. what: span (Anfang und Ende), cuts (Teilstellen) oder clip (Beginn und Länge)
const secsOf = t => { const m = String(t).trim().replace(",", ".").match(/^(?:(\d+):)?(?:(\d+):)?(\d+(?:\.\d+)?)$/); return m ? (m[2] !== undefined ? +m[1] * 3600 + +m[2] * 60 : m[1] !== undefined ? +m[1] * 60 : 0) + +m[3] : null; };
const timeText = t => { const x = Math.max(0, Math.round(t * 10) / 10), s = x % 60; return `${Math.floor(x / 3600)}:${String(Math.floor(x / 60) % 60).padStart(2, "0")}:${s % 1 ? s.toFixed(1).padStart(4, "0") : String(Math.round(s)).padStart(2, "0")}`; };
function scrubber(what, vals) {
  const N = 14, M = 12, big = h("img", { alt: "" }), at = h("strong", { className: "num" }), lands = h("p", { className: "soft", role: "status" }), strip = h("div", { className: "scrub-pics" }), over = h("div", { className: "scrub-over" }), waveAll = h("canvas", { className: "scrub-wave", "aria-hidden": "true" }), waveFine = h("canvas", { className: "scrub-wave", "aria-hidden": "true" }), track = h("div", { className: "cutscrub" }, strip, waveAll, over), fine = h("div", { className: "scrub-pics" }), needle = h("i", { className: "scrub-needle" }), loupe = h("div", { className: "cutscrub", "data-fine": "" }, fine, waveFine, needle), video = h("video", { controls: true, hidden: true, playsInline: true }), acts = h("div", { className: "row" });
  let path = "", dur = 0, marks = [], now = 0, gen = 0, wide = 0, lastSrc = "";
  const pic = (img, t, big_) => get(big_ ? "frame_at" : "still", { path, t: Math.min(t, Math.max(0, dur - 0.5)).toFixed(2) }).then(b => { const u = URL.createObjectURL(b); img.onload = () => URL.revokeObjectURL(u); img.src = u; }, () => {});
  // Tonkurve: am Ton sieht man oft am besten, wo Werbung aufhört
  const wave = async (c, a, b) => { const w = c.width = Math.round((c.clientWidth || 600) * devicePixelRatio), H = c.height = Math.round(36 * devicePixelRatio), p0 = path; let v; try { ({ v } = await get("peaks", { path, a: a.toFixed(2), b: b.toFixed(2), n: Math.min(1200, Math.max(100, Math.round(w / 2))) })); } catch { return; } if (p0 !== path) return; const g = c.getContext("2d"); g.clearRect(0, 0, w, H); g.fillStyle = "#e8eaec"; v.forEach((y, i) => { const k = Math.max(1, y ** 4 * H); g.fillRect(i * w / v.length, (H - k) / 2, Math.max(1, w / v.length - devicePixelRatio * 0.5), k); }); };
  const names = () => what === "span" ? ["Anfang", "Ende"] : what === "clip" ? ["Beginn", "Ende des Clips"] : marks.map((_, i) => `Schnitt ${i + 1}`);
  const write = () => {
    if (what === "span") { vals.start.el.value = marks[0] > 0.05 ? timeText(marks[0]) : ""; vals.end.el.value = marks[1] < dur - 0.3 ? timeText(marks[1]) : ""; }
    else if (what === "clip") { vals.start.el.value = timeText(marks[0]); vals.secs.el.value = Math.max(1, Math.min(300, Math.round(marks[1] - marks[0]))); }
    else vals.at.el.value = marks.map(timeText).join(", ");
  };
  const span = () => Math.min(60, dur || 60), win = () => Math.max(0, Math.min(dur - span(), wide - 30));          // am Rand des Films rückt die Minute hinein
  const pct = t => `${(100 * t / dur).toFixed(3)}%`;
  function draw() {
    const nm = names();
    over.replaceChildren(...what === "cuts" ? [] : [h("i", { className: "scrub-off", style: `left:0;width:${pct(marks[0])}` }), h("i", { className: "scrub-off", style: `left:${pct(marks[1])};right:0` })],
      ...marks.map((t, i) => h("button", { type: "button", className: "scrub-mark" + (i === now ? " on" : ""), role: "slider", "aria-label": nm[i], "aria-valuemin": 0, "aria-valuemax": Math.round(dur), "aria-valuenow": Math.round(t), "aria-valuetext": timeText(t), style: `left:${pct(t)}`, "data-i": i })));
    needle.style.left = `${Math.max(0, Math.min(100, ((marks[now] ?? wide) - win()) / span() * 100))}%`; at.textContent = marks.length ? `${nm[now]}: ${timeText(marks[now])}` : "Klick in die Leiste, um einen Schnitt zu setzen.";
    acts.hidden = !marks.length; less.hidden = what !== "cuts";
  }
  // Bilder erst holen, wenn die Hand ruht: Jedes kostet einen Aufruf von ffmpeg
  function settle() { const g = ++gen; setTimeout(async () => { if (g !== gen || !marks.length) return; const t = marks[now]; wide = t; pic(big, t, true); [...fine.children].forEach((im, k) => pic(im, win() + span() * (k + 0.5) / M)); wave(waveFine, win(), win() + span()); draw();
    lands.textContent = ""; if (what === "cuts" || what === "span" && !now && t > 0.05) try { const r = await get("landing", { path, t: t.toFixed(3) }); if (g === gen && t - r.t > 0.15) lands.textContent = `Der Schnitt landet bei ${timeText(r.t)}, dem nächsten Bild davor, an dem es ohne Neukodieren geht.`; } catch { /* nur ein Hinweis */ } }, 220); }
  function move(t) {
    t = Math.max(0, Math.min(dur, t));
    if (what !== "cuts") t = now ? Math.max(marks[0] + 1, t) : Math.min(marks[1] - 1, t);
    if (what === "clip") { if (now) t = Math.min(t, marks[0] + 300); else { const n = marks[1] - marks[0]; marks[1] = Math.min(dur, t + n); } }
    marks[now] = t; video.hidden = true; big.hidden = false; write(); draw(); settle();
  }
  const place = (e, box, from, len) => { const r = box.getBoundingClientRect(); return from + len * Math.max(0, Math.min(1, (e.clientX - r.left) / r.width)); };
  const drag = (box, range) => box.addEventListener("pointerdown", e => {
    if (!dur) return; e.preventDefault(); const [from, len] = range(), t = place(e, box, from, len), hit = e.target.closest(".scrub-mark");
    if (hit) now = +hit.dataset.i; else if (box === track) { if (what === "cuts") { const k = marks.findIndex(x => Math.abs(x - t) < dur * 0.01); if (k >= 0) now = k; else { marks.push(t); marks.sort((a, b) => a - b); now = marks.indexOf(t); } } else now = Math.abs(t - marks[0]) <= Math.abs(t - marks[1]) ? 0 : 1; move(t); } else move(t);
    draw(); box.setPointerCapture(e.pointerId); const go = x => move(place(x, box, from, len)); box.addEventListener("pointermove", go);
    const end = () => { box.removeEventListener("pointermove", go); if (what === "cuts") { const t2 = marks[now]; marks.sort((a, b) => a - b); now = marks.indexOf(t2); write(); draw(); } settle(); }; box.addEventListener("pointerup", end, { once: true }); box.addEventListener("pointercancel", end, { once: true });
  });
  drag(track, () => [0, dur]); drag(loupe, () => [win(), span()]);
  over.addEventListener("keydown", e => { const s = { ArrowLeft: -1, ArrowRight: 1 }[e.key], b = e.target.closest(".scrub-mark"); if (!s || !b) return; e.preventDefault(); now = +b.dataset.i; move(marks[now] + s * (e.shiftKey ? 10 : e.altKey ? 0.1 : 1)); over.querySelectorAll(".scrub-mark")[now]?.focus(); });
  const step = (label, d) => h("button", { type: "button", onclick: () => move(marks[now] + d) }, label);
  const less = h("button", { type: "button", className: "quiet", onclick: () => { marks.splice(now, 1); now = Math.max(0, now - 1); write(); draw(); settle(); } }, "Diesen Schnitt entfernen");
  acts.append(step("−10 s", -10), step("−1 s", -1), step("−0,1 s", -0.1), step("+0,1 s", 0.1), step("+1 s", 1), step("+10 s", 10), h("button", { type: "button", onclick: attempt(async () => { const b = await get("track_clip", { path, track: 0, t: Math.max(0, marks[now] + (what !== "cuts" && now ? -7 : 3)).toFixed(2) }); URL.revokeObjectURL(lastSrc); video.src = lastSrc = URL.createObjectURL(b); video.hidden = false; big.hidden = true; await video.play(); }) }, "Hier abspielen"), less);
  const el = h("div", { className: "scrubber", hidden: true }, h("div", { className: "scrub-view" }, big, video), at, track, h("p", { className: "soft" }, "Eine Minute rund um die gewählte Stelle:"), loupe, acts, lands);
  for (const k of ["start", "end", "secs", "at"]) vals[k]?.el?.addEventListener("change", () => { read(); draw(); settle(); });
  function read() {
    const v = k => secsOf(vals[k]?.el?.value || "");
    if (what === "span") marks = [v("start") ?? 0, v("end") ?? dur]; else if (what === "clip") { const a = v("start") ?? Math.min(dur / 3, dur - 1); marks = [a, Math.min(dur, a + (+vals.secs.el.value || 30))]; } else marks = vals.at.el.value.split(/[,;]+/).map(secsOf).filter(x => x !== null && x < dur).sort((a, b) => a - b);
    marks = marks.map(t => Math.min(dur, t)); now = Math.min(now, Math.max(0, marks.length - 1));
  }
  return { el, load(p, d) {
    path = p; dur = d; now = 0; el.hidden = false; read(); if (what === "clip") write();
    strip.replaceChildren(...Array.from({ length: N }, () => h("img", { alt: "" }))); fine.replaceChildren(...Array.from({ length: M }, () => h("img", { alt: "" })));
    wave(waveAll, 0, dur); (async () => { for (const [k, im] of [...strip.children].entries()) { if (path !== p) return; await pic(im, dur * (k + 0.5) / N); } })(); draw(); settle();
  } };
}
function toolPlace(t) {
  const id = "ft-" + t.id, vals = {}; let info = null, path = "";
  const said = h("p", { className: "soft" }, t.folder ? "Noch kein Ordner gewählt." : "Noch nichts gewählt."), error = h("p", { className: "error", role: "alert" }), result = h("div", { role: "status" }), bar = h("progress", { max: 1, value: 0, "aria-label": "Fortschritt" }), text = h("p", {});
  const stop = h("button", { type: "button", onclick: attempt(() => post("side_stop")) }, "Abbrechen"), busy = h("div", { hidden: true }, text, bar, stop), go = h("button", { type: "button", className: "primary", id: id + "-go", disabled: true }, t.go), tracks = [];
  const run = async (ask, then) => { error.textContent = ""; text.textContent = "Startet …"; busy.hidden = false; go.disabled = true; try { then(await side("filetool", { tool: t.id, path, ...ask }, bar, text)); } catch (e) { error.textContent = e.message; } busy.hidden = true; go.disabled = !path; };
  const film = h("div", { className: "toolfilm", hidden: true });
  const fields = t.fields.map(f => toolField(f, t, vals, tracks, () => info, () => path, (k, then) => { if (!path) error.textContent = "Wähle zuerst die Datei."; else run({ fill: k }, r => then(r.value)); })), line = t.scrub ? scrubber(t.scrub, vals) : null;
  const take = async p => { if (!t.folder && (tracks.length || t.scrub)) { info = await get("inspect", { path: p }); for (const f of tracks) f(); } path = p; if (line) line.load(p, info.duration); if (!t.folder) filmBanner(film, p); said.replaceChildren(h("span", { "data-own": "" }, base(p))); go.disabled = false; result.replaceChildren(); error.textContent = ""; if (!t.folder) toolFiles.used = p; offer(); };
  const pick = h("button", { type: "button", onclick: () => browse(t.folder ? "dir" : t.subs ? "any" : "file", t.folder ? "Ordner wählen" : "Datei wählen", path || conf.last_dir, take) }, t.folder ? "Ordner wählen" : "Datei wählen");
  const again = h("div", { className: "row again", hidden: true }), offer = () => { if (!t.folder) offerFiles(again, path, take); };
  go.addEventListener("click", () => { result.replaceChildren(); run(Object.fromEntries(Object.entries(vals).map(([k, f]) => [k, f()])), r => {
    const outs = r.outs || (r.out ? [r.out] : []); if (outs.length === 1 && FILM_FILE.test(outs[0])) toolFiles.made = outs[0];
    result.replaceChildren(h("p", {}, h("strong", {}, r.text)), r.lines?.length ? h("ul", { className: "notes" }, ...r.lines.map(l => h("li", {}, l))) : "", r.table ? h("table", { className: "versus" }, h("thead", {}, h("tr", {}, ...r.table.head.map(x => h("th", { "data-own": "" }, x)))), h("tbody", {}, ...r.table.rows.map(([n, a, b, same]) => h("tr", {}, h("th", {}, n), h("td", {}, a), h("td", { className: same ? "" : "best" }, b))))) : "",
      outs.length ? h("p", { className: "soft" }, "Gespeichert daneben: ", h("span", { "data-own": "" }, outs.map(base).join(", "))) : ""); drawRecent();
  }); });
  const place = h("section", { className: "place", id, "aria-labelledby": "h-" + id }, h("header", {}, h("h2", { id: "h-" + id }, t.name), h("p", { className: "soft" }, t.text)), toolSet(t.folder ? "Ordner" : t.subs ? "Untertitel-Datei oder Film" : "Datei", pick, said), again, film, line?.el || "", t.id === "cover" ? coverFinder(vals, () => path) : "", ...fields, h("div", { className: "row" }, go), error, busy, result);
  place.opened = offer; return place;
}
// Werkzeuge nehmen sich eine Datei vor. Was nur nachsieht, steht unter „Prüfen“, was viele Filme ordnet, unter „Sammlung“: [hinter diesem Bereich, Gruppe]
const PLACED = { "ft-compare": ["p-rate", "Einzelne Datei"], "ft-device": ["p-rate", "Einzelne Datei"], "ft-silent": ["p-rate", "Einzelne Datei"], "ft-scan": ["inspect", "Ganze Ordner"], "ft-review": ["inspect", "Ganze Ordner"], "ft-sums": ["inspect", "Ganze Ordner"], "ft-lessons": ["inspect", "Ganze Ordner"], "ft-cryptic": ["tidy", "Ordnen"] };
async function drawTools() {
  const { tools } = await get("filetools"), box = $("p-fresh").parentElement;
  for (const t of tools) if (!$("ft-" + t.id)) {
    box.append(toolPlace(t));
    SIDE_AT[t.name] = ["tools", `ft-${t.id}-go`];
  }
  for (const [id, [at, group]] of Object.entries(PLACED).reverse()) { $(id).dataset.group = group; $(at).after($(id)); }
  buildShelves(); for (const nav of ["co-nav", "vs-nav"]) buildNav(nav); drawRecent(); drawFlows();
}
async function drawRecent() {
  const { items } = await get("toolog");
  $("tl-recent").replaceChildren(...items.length ? items.map(e => h("li", { className: "row" }, h("span", {}, h("strong", {}, e.name), " ", h("span", { className: "soft" }, new Date(e.time * 1000).toLocaleString(ENGLISH ? "en-GB" : "de-CH", { dateStyle: "short", timeStyle: "short" })), h("small", {}, ...e.outs.map(o => h("span", { "data-own": "" }, o.name)))),
    e.outs.some(o => o.there) ? h("button", { type: "button", className: "quiet", onclick: attempt(async () => { if (!confirm("Das Geschriebene in den Papierkorb legen? Die Quelle bleibt.")) return; await post("toolundo", { id: e.id }); await drawRecent(); }) }, "In den Papierkorb") : h("small", {}, "Nicht mehr da oder seither geändert"))) : [h("li", {}, "Noch nichts geschrieben.")]);
}
// Film bei TMDB suchen: füllt Titel, Jahr und Kennung und zeigt die Plakate zur Auswahl
function coverFinder(vals, start) {
  const said = h("p", { className: "soft", role: "status" }, "Sucht nach dem Dateinamen, oder nach dem Titel, den du unten einträgst."), grid = h("div", { className: "coverpick" }); let poster = "", tmdb = "", mine = "";
  vals.poster = () => poster; vals.tmdb = () => tmdb;
  const b = h("button", { type: "button", onclick: async () => {
    if (!start()) { said.textContent = "Wähle zuerst die Datei."; return; }
    b.disabled = true; said.textContent = "Film wird gesucht …"; grid.replaceChildren(); poster = tmdb = "";
    try {
      const typed = vals.title.el.value.trim(), r = await get("cover_find", { path: start(), title: typed === mine ? "" : typed });
      mine = vals.title.el.value = r.title; vals.year.el.value = r.year; vals.imdb.el.value = r.imdb; tmdb = r.tmdb;
      said.replaceChildren(h("strong", { "data-own": "" }, `${r.title} (${r.year})`), r.original && r.original !== r.title ? h("span", { "data-own": "" }, `, ${r.original}`) : "", " ", h("span", {}, r.posters.length ? "Wähle ein Plakat. Daten und Bilder von TMDB." : "TMDB hat zu diesem Film kein Plakat."));
      grid.replaceChildren(...r.posters.map((p, i) => {
        const img = h("img", { alt: "", loading: "lazy" }), c = h("button", { type: "button", "aria-pressed": "false", "aria-label": `Plakat ${p.lang || "ohne Schrift"}`, onclick: () => { const on = poster !== p.path; poster = on ? p.path : ""; for (const x of grid.children) x.setAttribute("aria-pressed", x === c && on); } }, img, h("small", {}, p.lang ? p.lang.toUpperCase() : "ohne Schrift"));
        new IntersectionObserver((es, o) => { if (es.some(e => e.isIntersecting)) { o.disconnect(); get("film_poster", { path: p.path }).then(n => { img.src = URL.createObjectURL(n); }, () => c.remove()); } }, { root: grid, rootMargin: "300px" }).observe(c);
        if (!i) setTimeout(() => c.click()); return c; }));
    } catch (e) { said.textContent = e.message; }
    b.disabled = false; } }, "Film suchen");
  return h("div", {}, toolSet("Von TMDB holen", b, said), grid);
}
// ---- Abläufe: Werkzeuge hintereinander, auch für jede neue Datei eines Ordners
let flowSteps = [];
$("fl-stop").addEventListener("click", attempt(() => post("side_stop")));
async function flowRun(ask) {
  $("fl-error").textContent = ""; $("fl-result").replaceChildren(); $("fl-text").textContent = "Startet …"; $("fl-busy").hidden = false;
  try { await post("flow", { what: "run", ...ask }); const r = await follow($("fl-bar"), $("fl-text")); $("fl-result").replaceChildren(h("p", {}, h("strong", {}, r.text)), h("ul", { className: "notes" }, ...r.lines.map(l => h("li", {}, l)))); drawRecent(); } catch (e) { $("fl-error").textContent = e.message; }
  $("fl-busy").hidden = true;
}
async function drawFlows(r) {
  r ||= await get("flows"); flowSteps = r.steps; const named = id => flowSteps.find(x => x.id === id)?.name || id;
  $("fl-list").replaceChildren(...r.flows.length ? r.flows.map(f => { const w = r.watched.filter(x => x.flow === f.id); return h("div", { className: "set" }, h("div", {}, h("h3", { "data-own": "" }, f.name), h("p", { className: "soft" }, ...f.steps.flatMap((s, i) => [i ? ", " : "", h("span", {}, named(s.tool))])),
    ...w.map(x => h("p", { className: "soft" }, "Läuft von selbst für neue Dateien in ", h("span", { "data-own": "" }, x.folder), " ", h("button", { type: "button", className: "quiet", onclick: attempt(async () => drawFlows(await post("flow", { what: "unwatch", folder: x.folder }))) }, "Beenden")))),
    h("div", { className: "flowacts" }, h("button", { type: "button", onclick: () => browse("file", "Datei wählen", conf.last_dir, async p => { flowRun({ id: f.id, files: [p] }); }) }, "Datei"), h("button", { type: "button", onclick: () => browse("dir", "Ordner wählen", conf.last_dir, async p => { flowRun({ id: f.id, folder: p }); }) }, "Ganzer Ordner"),
      h("button", { type: "button", className: "quiet", onclick: () => browse("dir", "Welchen Ordner überwachen?", conf.last_dir, async p => { drawFlows(await post("flow", { what: "watch", folder: p, id: f.id })); }) }, "Ordner überwachen"), h("button", { type: "button", className: "quiet", onclick: () => flowEdit(f) }, "Ändern"),
      h("button", { type: "button", className: "quiet", onclick: attempt(async () => { if (confirm("Diesen Ablauf löschen?")) drawFlows(await post("flow", { what: "drop", id: f.id })); }) }, "Löschen"))); }) : [h("p", { className: "soft" }, "Noch kein Ablauf. Ein Beispiel: Tonspur auffrischen, dann Spuren ordnen.")]);
}
function flowEdit(f) {
  const box = $("fl-edit"), rows = [], list = h("ol", { className: "flowsteps" }), name = h("input", { type: "text", value: f?.name || "", placeholder: "Alte Aufnahmen", spellcheck: false }), more = h("select", { "aria-label": "Schritt hinzufügen" }, h("option", { value: "" }, "Schritt hinzufügen …"), ...flowSteps.map(s => h("option", { value: s.id }, s.name)));
  const draw = () => list.replaceChildren(...rows.map((r, i) => h("li", {}, h("div", { className: "row" }, h("strong", {}, r.name), h("button", { type: "button", className: "quiet", disabled: !i, onclick: () => { rows.splice(i - 1, 0, rows.splice(i, 1)[0]); draw(); } }, "Nach oben"), h("button", { type: "button", className: "quiet", onclick: () => { rows.splice(i, 1); draw(); } }, "Entfernen")), r.body)));
  const put = (id, q = {}) => { const s = flowSteps.find(x => x.id === id); if (!s) return; const vals = {}; rows.push({ id, name: s.name, vals, body: h("div", {}, ...s.fields.filter(x => x.kind !== "lines").map(x => toolField({ ...x, ...x.kind === "track" ? { kind: "number", value: 1 } : {}, ...x.key in q ? { value: q[x.key] } : {} }, { id }, vals, [], () => null, () => "", () => {}))) });
    for (const x of s.fields) if (["choice", "lang"].includes(x.kind) && x.key in q) { const e = [...rows.at(-1).body.querySelectorAll("select")].find(c => c.getAttribute("aria-label") === x.name); if (e) e.value = q[x.key]; } draw(); };
  more.addEventListener("change", () => { put(more.value); more.value = ""; });
  for (const s of f?.steps || []) put(s.tool, s.q);
  box.replaceChildren(h("label", { className: "wide" }, "Name ", name), list, h("div", { className: "row" }, more), h("div", { className: "row" }, h("button", { type: "button", className: "primary", onclick: async () => { $("fl-error").textContent = ""; try { drawFlows(await post("flow", { what: "save", id: f?.id, name: name.value, steps: rows.map(r => ({ tool: r.id, q: Object.fromEntries(Object.entries(r.vals).map(([k, v]) => [k, v()])) })) })); box.hidden = true; } catch (e) { $("fl-error").textContent = e.message; } } }, "Speichern"), h("button", { type: "button", className: "quiet", onclick: () => { box.hidden = true; } }, "Verwerfen")));
  box.hidden = false; name.focus();
}
$("fl-new").addEventListener("click", () => flowEdit());
// Suche: findet auch, was man nicht so nennt wie das Werkzeug
const TOOL_WORDS = { "clean": "auslagern platz speicher löschen quellen verschieben papierkorb externe platte", "tidy": "umbenennen serie folgen staffel season plex jellyfin", "stock": "suchen festplatten liste archiv", "season": "serie folgen dvd", "folders": "stapel mehrere viele überwachen", "p-discs": "dvd blu-ray iso video_ts bdmv rippen ripper titel exportieren mkv folgen", "ft-voices": "dialoge lauter leise stimmen anheben verstehen musik trennen karaoke", "ft-silent": "stumm aussetzer lücke leise kein ton", "ft-pace": "lesen zu schnell zu kurz verschwinden zeichen", "ft-phone": "handy klein verkleinern unterwegs whatsapp", "ft-scene": "standbild screenshot foto stelle suchen", "p-fresh": "brummt pfeift knackt rauscht störgeräusch", "p-subs": "untertitel zu früh zu spät versatz srt", "p-forced": "forced übersetzen", "p-sort": "sprache entfernen löschen mkv stapel benennen atmos standard", tidy: "umbenennen name kürzel", "pr-file": "hängt stockt kaputt repariert", "p-recent": "rückgängig zurücknehmen papierkorb undo", "ft-chapters": "kapitelmarken", "ft-trim": "werbung trailer kürzen schneiden", "ft-split": "zerlegen cd1 cd2", "ft-join": "zusammenfügen cd1 cd2", "ft-snippet": "ausschnitt mp4 forum", "ft-sheet": "screenshots standbilder thumbnails", "ft-shift": "asynchron versatz zu früh zu spät delay lippen", "ft-convert": "dts truehd flac ac3 eac3 aac stumm fernseher", "ft-fit": "pal tempo zu lang zu kurz", "ft-louder": "lautstärke leise laut serie folgen normalisieren", "ft-extract": "demux speichern exportieren", "ft-add": "einfügen mux", "ft-cover": "poster bild kodi plex", "ft-aspect": "gestreckt gestaucht 16:9 4:3", "ft-crop": "schwarzer rand letterbox zuschneiden", "ft-fields": "interlaced deinterlace kammstreifen ruckelt pulldown", "ft-compare": "unterschied welche besser", "ft-device": "fernseher handy abspielen stumm geht nicht", "ft-sums": "sha256 kopie festplatte heil", "p-flows": "stapel automatisch nacheinander ordner überwachen kette", "ft-hdr": "dolby vision zu dunkel blass farben sdr", "ft-comments": "audiokommentar hörfilm", "ft-subclean": "hörgeschädigte sdh werbung ocr fehler", "ft-subtwo": "sprachen lernen dual", "ft-subforced": "erzwungen fremdsprache", "ft-subconvert": "ocr pgs vobsub bild text ass srt", "ft-fonts": "schriftart ass anime", "ft-patch": "loch dropout tonausfall lücke", "ft-even": "mittendrin leiser lauter", "ft-channel": "links rechts mono knistert", "ft-clicks": "knacken knistern", "ft-deess": "zischt scharf höhen", "ft-template": "lüfter summen geräusch probe", "ft-echo": "hall doppelt", "ft-night": "leise abends nachbarn explosionen dialog verständlich", "ft-speed": "leiert pal ntsc tonhöhe gleichlauf", "ft-scan": "sammlung brummen pfeifen durchsuchen", "ft-review": "neu rechnen verbesserung version aktualisieren", "ft-cryptic": "kürzel vorspann titel erkennen ordnen", "ft-steady": "leiert vhs band wow", "ft-room": "stille rauschen pumpt löcher atmo", "ft-subheard": "sdh mitschrift transkript gehörlose", "ft-rescue": "kratzer beschädigt lesefehler dvd retten" };
const toolText = t => (t.querySelector("h2").textContent + " " + t.querySelector("header p").textContent + " " + (TOOL_WORDS[t.id] || "") + " " + tr(TOOL_WORDS[t.id] || "")).toLowerCase();
// In Listen genügt der erste Satz. Fragt er nur, kommt die Antwort dazu
const firstWords = text => { const x = text.match(/[^.?!]+(?:[.?!](?=\S)[^.?!]*)*[.?!]/g) || [text]; return (x[0].endsWith("?") && x[1] ? x[0] + x[1] : x[0]).trim(); };
const MODE_OF = [["tools", ".tools"], ["collection", ".collection"], ["compare", ".versus"], ["adapt", ".adapt"], ["jobs", ".jobs"], ["program", ".program"]], modeOf = e => MODE_OF.find(([, q]) => e?.closest("main > " + q))?.[0];
const allPlaces = () => [...document.querySelectorAll("main > .tools .place, main > .versus .place, main > .collection .place, main > .place")];
const goPlace = t => { const m = modeOf(t); if (m !== "tools") openMode(m); reveal(t); if (scrollY > 200) scrollTo({ top: 0 }); };
const toolLine = t => { const m = modeOf(t); return h("li", {}, h("button", { type: "button", onclick: () => goPlace(t) }, h("strong", {}, t.querySelector("h2").textContent, m === "tools" ? null : h("small", {}, ` unter „${$("mode-" + m).firstChild.textContent}“`)), h("span", {}, firstWords(t.querySelector("header p").textContent)))); };
$("tl-find").addEventListener("input", () => {
  const words = $("tl-find").value.toLowerCase().split(/\s+/).filter(Boolean); if (!words.length) return showShelf(shelfNow);
  const hits = allPlaces().filter(t => words.every(w => toolText(t).includes(w)));
  shelfPage(hits.length ? "Gefunden" : "Nichts gefunden", [["", hits]]); shelfMark(""); if (!hits.length) $("tl-shelf").append(h("p", { className: "soft" }, "Beschreib es anders, zum Beispiel „leise“, „ruckelt“ oder „zu lang“."));
});
$("tl-find").addEventListener("keydown", e => { if (e.key === "Enter") $("tl-shelf").querySelector("li button")?.click(); });
// ---------------------------------------------------------------- Viele DVDs auf einmal auslesen
let discs = [], discRound = 0;
const discOff = new Map(), discOn = new Map(), discPics = new Map(), discKey = (d, t) => `${d.path}\n${t.no}`;
$("di-stop").addEventListener("click", attempt(() => post("side_stop")));
async function discsRun(q) {
  $("di-error").textContent = ""; $("di-done").replaceChildren(); $("di-text").textContent = "Startet …"; $("di-go").disabled = $("di-read").disabled = true; $("di-busy").hidden = $("di-stop").hidden = false;
  try { return await side("discs", q, $("di-bar"), $("di-text")); }
  catch (e) { $("di-error").textContent = e.message; return null; }
  finally { $("di-go").disabled = false; $("di-busy").hidden = $("di-stop").hidden = true; discCount(); }
}
const discPicks = () => discs.flatMap(d => d.titles.filter(t => discOn.get(discKey(d, t))?.checked).map(t => [d, t]));
// Jede Spur lässt sich bei ihrem Titel an- und abwählen, die Häkchen unten tun es bei allen zugleich. discOff: je Titel die abgewählten, „audio 0“
const discLabel = x => x.replace(/ \([^)]*\)/g, ""), discTitles = () => discs.flatMap(d => d.titles.map(t => [discOff.get(discKey(d, t)) || discOff.set(discKey(d, t), new Set()).get(discKey(d, t)), t]));
const discLast = (off, t, k, i) => k === "audio" && !off.has(`audio ${i}`) && t.audio.every((_, n) => n === i || off.has(`audio ${n}`));         // ganz ohne Ton geht ein Titel nicht
const discTrack = (d, t, k, x, i) => { const key = discKey(d, t), c = h("input", { type: "checkbox", onchange: () => { discOff.get(key)[c.checked ? "delete" : "add"](`${k} ${i}`); discMark(); } }), box = h("label", { className: "track" }, c, " " + x); c.look = () => { const off = discOff.get(key), last = discLast(off, t, k, i); c.checked = !off.has(`${k} ${i}`); c.disabled = d.locked || last; box.classList.toggle("off", !c.checked); box.title = d.locked ? "" : last ? "Eine Tonspur braucht der Titel mindestens" : "Nur bei diesem Titel"; }; return box; };
const discGroup = (d, t, k, name) => t[k].length ? h("div", { role: "group", "aria-label": name }, h("span", { className: "soft" }, name), ...t[k].map((x, i) => discTrack(d, t, k, x, i))) : null;
function discMark() {
  const all = discTitles(); for (const b of $("di-result").querySelectorAll(".track input")) b.look();
  const row = (k, name) => {
    const names = [...new Set(all.flatMap(([, t]) => t[k].map(discLabel)))]; if (!names.length) return "";
    return h("fieldset", {}, h("legend", {}, name), h("div", { className: "row" }, ...names.map(x => {
      const own = all.flatMap(([off, t]) => t[k].map((y, i) => [off, t, i, discLabel(y)])).filter(y => y[3] === x), on = own.filter(([off, , i]) => !off.has(`${k} ${i}`)).length;
      const c = h("input", { type: "checkbox", checked: on === own.length, onchange: () => { for (const [off, t, i] of own) if (c.checked) off.delete(`${k} ${i}`); else if (!discLast(off, t, k, i)) off.add(`${k} ${i}`); discMark(); } }); c.indeterminate = on > 0 && on < own.length;
      return h("label", { className: "switch" }, c, " " + tr(x)); })));
  };
  $("di-tracks").replaceChildren(row("audio", "Tonspuren bei allen Titeln"), row("subs", "Untertitel bei allen Titeln"));
}
function discCount() {
  const xs = discPicks(); $("di-read").disabled = !xs.length; $("di-read").textContent = xs.length === 1 ? "Einen Titel auslesen" : `${xs.length} Titel auslesen`;
  $("di-sum").textContent = !xs.length ? "" : $("di-small").checked ? "Nur ein Bruchteil der Größe, dauert dafür länger" : size(xs.reduce((n, [, t]) => n + t.size, 0));
}
// Kurz ansehen: ein paar Sekunden von vorn, aus der Mitte oder vom Ende, mit jeder Tonspur
function discPeek(d, t, b) {
  const li = b.closest("li"), old = li.querySelector(".foretaste"); b.setAttribute("aria-expanded", !old); if (old) { URL.revokeObjectURL(old.querySelector("video").src); return old.remove(); }
  for (const x of $("di-result").querySelectorAll(".still[aria-expanded=true]")) if (x !== b) x.click();
  let part = 0.5, ear = 0, no = 0; const v = h("video", { controls: true, autoplay: true }), said = h("p", { className: "soft", role: "status" });
  const pick = (name, rows, now, set) => h("div", { className: "seg", role: "group", "aria-label": name }, ...rows.map(([x, text]) => { const c = h("button", { type: "button", "aria-pressed": x === now, onclick: () => { set(x); for (const y of c.parentNode.children) y.setAttribute("aria-pressed", y === c); load(); } }, text); return c; }));
  const load = async () => {
    const my = ++no; said.textContent = "wird geladen …";
    try { const x = await get("dvd_clip", { path: d.path, title: t.no, part, audio: ear }); if (my !== no || !v.isConnected) return; URL.revokeObjectURL(v.src); v.src = URL.createObjectURL(x); said.textContent = ""; } catch (e) { if (my === no) said.textContent = e.message; }
  };
  li.append(h("div", { className: "foretaste" }, h("div", {}, v), h("div", {}, pick("Stelle", [[0, "Anfang"], [0.5, "Mitte"], [1, "Ende"]], part, x => { part = x; }), t.audio.length > 1 ? pick("Tonspur", t.audio.map((x, i) => [i, x]), ear, x => { ear = x; }) : null, said))); load();
}
function drawDiscs(notes = []) {
  const round = ++discRound, pics = [], was = new Map([...discOn].map(([k, c]) => [k, c.checked])); discOn.clear();
  const row = (d, t) => {
    const k = discKey(d, t), c = h("input", { type: "checkbox", checked: was.get(k) ?? t.take, disabled: d.locked, onchange: discCount }), pic = h("button", { type: "button", className: "still", title: "Kurz ansehen", "aria-label": `Titel ${t.no} kurz ansehen`, "aria-expanded": "false", disabled: d.locked, onclick: e => { e.preventDefault(); discPeek(d, t, pic); } }, h("i", { "aria-hidden": "true" }, "▶")); discOn.set(k, c);
    if (discPics.has(k)) pic.append(h("img", { alt: "", src: discPics.get(k) })); else if (!d.locked && !t.short) pics.push([pic, k, { path: d.path, title: t.no }]);
    return h("li", {}, h("label", { className: "disctitle" }, c, pic, h("span", {}, h("strong", {}, `Titel ${t.no}`), h("small", {}, t.chapters === 1 ? "1 Kapitel" : `${t.chapters} Kapitel`), t.whole ? h("small", {}, "Enthält andere Titel am Stück") : null), h("span", { className: "num" }, clock(t.duration)), h("span", { className: "num" }, size(t.size))),
      h("div", { className: "tracks" }, discGroup(d, t, "audio", "Ton") || h("span", { className: "soft" }, "Ohne Ton"), discGroup(d, t, "subs", "Untertitel")));
  };
  $("di-result").replaceChildren(...discs.map(d => { const few = d.titles.filter(t => t.short), all = h("button", { type: "button", className: "quiet", onclick: () => { const xs = d.titles.filter(t => !t.short && !t.whole).map(t => discOn.get(discKey(d, t))), v = !xs.every(c => c.checked); for (const c of xs) c.checked = v; discCount(); } }, "Alle oder keine");
    return h("section", { className: "disc" }, h("header", {}, h("h3", { "data-own": "" }, d.name), h("span", { className: "soft" }, d.locked ? "Kopiergeschützt, lässt sich nicht auslesen" : d.kind), h("span", { className: "row" }, d.locked || d.titles.length - few.length < 2 ? null : all, h("button", { type: "button", className: "quiet", title: "Nur aus dieser Liste. Die DVD bleibt, wo sie ist.", "aria-label": `${d.name} aus der Liste nehmen`, onclick: () => { discs = discs.filter(x => x !== d); drawDiscs(); $("di-folder").focus({ preventScroll: true }); } }, "Entfernen"))), h("ul", {}, ...d.titles.filter(t => !t.short).map(t => row(d, t))),
      few.length ? h("details", {}, h("summary", {}, few.length === 1 ? "Ein kurzer Titel" : `${few.length} kurze Titel`), h("ul", {}, ...few.map(t => row(d, t)))) : null); }), ...notes.map(t => h("p", { className: "soft" }, t)));
  $("di-write").hidden = $("di-clear").hidden = !discs.length; discCount(); discMark();
  (async () => { for (const [pic, k, q] of pics) { if (round !== discRound) return; try { discPics.set(k, URL.createObjectURL(await get("dvd_still", q))); pic.append(h("img", { alt: "", src: discPics.get(k) })); } catch { /* dann ohne Bild */ } } })();
}
$("di-go").addEventListener("click", async () => {
  const places = [...new Set([...discs.map(d => d.path), $("di-folder").value.trim()])].filter(Boolean), r = await discsRun({ what: "list", places: places.length ? places : [""] }); if (!r) return;
  discs = r.discs; $("di-folder").value = ""; drawDiscs(r.notes);
});
$("di-small").addEventListener("change", discCount);
$("di-clear").addEventListener("click", () => { discs = []; drawDiscs(); $("di-done").replaceChildren(); $("di-folder").focus(); });
$("di-read").addEventListener("click", async () => {
  discRound++;                                     // die Bilder warten nicht auf derselben Platte
  const r = await discsRun({ what: "read", picks: discPicks().map(([d, t]) => { const off = discOff.get(discKey(d, t)), gone = k => t[k].flatMap((_, i) => off.has(`${k} ${i}`) ? [i] : []); return [d.path, t.no, gone("audio"), gone("subs")]; }), out: $("di-out").value, small: $("di-small").checked }); if (!r) return;
  $("di-done").replaceChildren(h("p", {}, r.files.length === 1 ? "Ein Titel ist ausgelesen." : `${r.files.length} Titel sind ausgelesen.`, r.stopped ? " Den Rest hast du abgebrochen." : ""), h("ul", { className: "lines" }, ...r.files.map(f => h("li", { "data-own": "" }, f))), ...r.bad.map(t => h("p", { className: "error" }, t)));
});
// ---------------------------------------------------------------- Spuren vieler Dateien ordnen
const TS_BOXES = ["names", "comments", "doubles", "clean", "nodefault"], TS_PICKS = ["first", "unknown", "video"];
function tracksForm() {
  const old = JSON.parse(localStorage.getItem("tracks") || "{}"), few = ["de", "en", "fr", "es", "it", "ja"], rest = conf.langs.filter(l => !few.includes(l[1]) && !few.includes(l[0]));
  const name = c => conf.langs.find(l => l[0] === c)?.[1] || c;
  for (const k of TS_PICKS) { $("ts-" + k).append(...conf.langs.map(l => h("option", { value: l[0] }, l[1]))); $("ts-" + k).value = old[k] || ""; }
  for (const k of ["audio", "subs"]) {
    const on = old[k] || [], more = h("select", { "aria-label": "Weitere Sprache" }, h("option", { value: "" }, "Weitere …"), ...rest.map(l => h("option", { value: l[0] }, l[1])));
    const chip = c => h("label", { className: "switch" }, h("input", { type: "checkbox", value: c, checked: on.includes(c), onchange: tracksKeep }), " " + name(c));
    more.addEventListener("change", () => { if (more.value) { const c = chip(more.value); c.firstChild.checked = true; more.before(c); more.value = ""; tracksKeep(); } });
    $("ts-" + k).replaceChildren(...few.map(chip), ...on.filter(c => !few.includes(c)).map(chip), more);
  }
  for (const k of TS_BOXES) if (k in old) $("ts-" + k).checked = old[k];
  if (old.subs_mode) $("ts-subs-mode").value = old.subs_mode;
}
const tracksAsk = () => ({ ...Object.fromEntries(TS_BOXES.map(k => [k, $("ts-" + k).checked])), ...Object.fromEntries(TS_PICKS.map(k => [k, $("ts-" + k).value])), subs_mode: $("ts-subs-mode").value, ...Object.fromEntries(["audio", "subs"].map(k => [k, [...document.querySelectorAll(`#ts-${k} input:checked`)].map(b => b.value)])) });
const tracksKeep = () => localStorage.setItem("tracks", JSON.stringify(tracksAsk()));
for (const k of [...TS_BOXES, ...TS_PICKS, "subs-mode"]) $("ts-" + k).addEventListener("change", tracksKeep);
$("ts-stop").addEventListener("click", attempt(() => post("side_stop")));
async function tracksRun(ask) {
  $("ts-error").textContent = ""; $("ts-text").textContent = "Startet …"; $("ts-busy").hidden = $("ts-stop").hidden = false; $("ts-go").disabled = true;
  try { return await side("tracks", ask, $("ts-bar"), $("ts-text")); } catch (e) { $("ts-error").textContent = e.message; return null; }
  finally { $("ts-busy").hidden = $("ts-stop").hidden = true; $("ts-go").disabled = false; }
}
$("ts-go").addEventListener("click", async () => {
  const out = $("ts-result"); out.replaceChildren(); const r = await tracksRun({ what: "plan", folder: $("ts-folder").value, ...tracksAsk() }); if (!r) return;
  const todo = r.files.filter(f => !f.same && !f.error), same = r.files.filter(f => f.same).length, bad = r.files.filter(f => f.error), on = new Map();
  if (!r.files.length) return out.replaceChildren(h("p", {}, "Hier liegen keine MKV- oder MP4-Dateien."));
  const line = x => h("li", { className: x.keep ? "" : "gone" }, h("span", { className: "soft" }, x.kind === "audio" ? "Ton" : "Untertitel"), h("span", {}, x.keep ? h("strong", { "data-own": "" }, x.name || x.lang) : h("s", { "data-own": "" }, x.was || x.name || x.lang), x.keep && x.default ? " (Standard)" : "", x.keep ? x.was !== x.name ? h("small", {}, x.was ? h("span", {}, "bisher ", h("span", { "data-own": "" }, x.was)) : "bisher ohne Namen") : null : h("small", {}, x.why)));
  const swap = h("input", { type: "checkbox", id: "ts-replace" }), go = h("button", { type: "button", className: "primary" }), count = () => { const n = [...on.values()].filter(b => b.checked).length; go.disabled = !n; go.textContent = n === 1 ? "Eine Datei schreiben" : `${n} Dateien schreiben`; };
  go.addEventListener("click", async () => {
    const paths = [...on].filter(([, b]) => b.checked).map(([p]) => p);
    if (swap.checked && !confirm(`${paths.length === 1 ? "Die neue Datei ersetzt das Original" : `${paths.length} neue Dateien ersetzen die Originale`}. Diese kommen in den Papierkorb. Ändern sich nur Namen, Sprachen oder Kennzeichen, wird stattdessen die Datei selbst geändert, das dauert nur einen Augenblick. Fortfahren?`)) return;
    const d = await tracksRun({ what: "do", paths, replace: swap.checked }); if (!d) return;
    out.replaceChildren(h("p", {}, d.done.length === 1 ? "Eine Datei geschrieben." : `${d.done.length} Dateien geschrieben.`, d.direct ? ` Davon direkt geändert, ohne neu zu schreiben: ${d.direct}.` : ""), ...d.bad.map(t => h("p", { className: "error" }, t)));
  });
  const said = [todo.length === 1 ? "Eine Datei ändert sich." : `${todo.length} Dateien ändern sich.`, same ? same === 1 ? "Bei einer ist nichts zu tun." : `Bei ${same} ist nichts zu tun.` : ""];
  out.replaceChildren(h("p", {}, said.filter(Boolean).join(" ")), ...bad.map(f => h("p", { className: "error" }, h("span", { "data-own": "" }, f.name), ": ", f.error)),
    h("ul", { className: "trackplan" }, ...todo.map(f => { const b = h("input", { type: "checkbox", checked: true, onchange: count, "aria-label": f.name }); on.set(f.path, b); return h("li", {}, h("label", { className: "row" }, b, h("strong", { "data-own": "" }, f.name)), h("ul", {}, ...f.rows.map(line)), ...f.notes.map(t => h("small", { className: "soft" }, t))); })),
    todo.length ? h("div", {}, h("label", { className: "switch" }, swap, " Originale ersetzen, sie kommen in den Papierkorb"), h("div", { className: "row" }, go)) : "");
  if (todo.length) count();
});
// ---------------------------------------------------------------- Tonspur auffrischen, ohne Anpassen
// Dieselbe Stelle vor und nach dem Auffrischen anhören. r: Ergebnis von refresh, path: die Quelle
function freshEars(r, path) {
  const at = h("input", { type: "range", min: 0, max: Math.max(1, r.dur - 12), value: r.dur / 3, step: 1, "aria-label": "Stelle im Film" }), ear = (label, p, track) => h("button", { type: "button", onclick: attempt(async () => { await play(await get("track_clip", { path: p, track, t: at.value })); }) }, label);
  return h("div", {}, h("p", {}, r.text), h("label", { className: "wide" }, "Stelle zum Anhören ", at), h("div", { className: "row" }, r.was === null ? ear("Vorher", path, 0) : ear("Vorher", r.out, r.was), ear("Nachher", r.out, 0)));
}
// Knopf im Dub Doctor: nur den Pfeifton herausfiltern
function whistleRow(r) {
  const bar = h("progress", { max: 1, value: 0, hidden: true, "aria-label": "Fortschritt" }), said = h("div", { className: "soft", role: "status" }, "Schreibt eine Kopie ohne den Ton, Bild und alles andere bleiben."), b = h("button", { type: "button" }, "Pfeifton entfernen");
  b.addEventListener("click", async () => {
    b.disabled = true; bar.hidden = false; said.className = "soft";
    try { said.replaceChildren(freshEars(await side("refresh", { path: r.path, track: r.dub, whistle: true }, bar, said), r.path)); } catch (e) { said.className = "error"; said.textContent = e.message; b.disabled = false; }
    bar.hidden = true;
  });
  return h("div", { className: "row" }, b, bar, said);
}
let fresh = null;
$("rf-stop").addEventListener("click", attempt(() => post("side_stop")));
const freshTake = async p => {
  toolFiles.used = p; $("p-fresh").now = p; $("p-fresh").opened();
  fresh = await get("inspect", { path: p }); $("rf-error").textContent = ""; $("rf-result").replaceChildren();
  $("rf-name").textContent = fresh.path.split(/[\\/]/).pop(); filmBanner($("rf-film"), fresh.path); $("rf-tracks").hidden = fresh.audio.length < 2; $("rf-go").disabled = !fresh.audio.length; $("rf-trial").hidden = !fresh.audio.length; $("rf-ears").hidden = $("rf-pics").hidden = true; $("rf-found").textContent = "";
  freshRecall(fresh.path);
  $("rf-at").max = Math.max(1, Math.floor(fresh.duration - 12)); $("rf-at").value = Math.floor(fresh.duration / 3); $("rf-clock").textContent = clock(+$("rf-at").value);
  $("rf-track").replaceChildren(...fresh.audio.map((a, i) => h("option", { value: a.rel }, a.text || `Spur ${i + 1}`)));};
$("p-fresh").opened = () => offerFiles($("rf-again"), $("p-fresh").now, freshTake);
$("rf-file").addEventListener("click", () => browse("file", "Film oder Tondatei wählen", conf.last_dir, freshTake));;
// Einstellungen je Ordner merken: Folgen derselben Serie liegen meist beisammen
const freshKey = p => "fresh " + p.replace(/[\\/][^\\/]*$/, ""), FRESH = ["hum", "whistle", "clicks", "clip"];
function freshRecall(p) { try { const o = JSON.parse(localStorage.getItem(freshKey(p)) || "null"); if (!o) return; for (const k of FRESH) $("rf-" + k).checked = o[k]; $("rf-noise").value = o.noise; $("rf-tones").value = o.tones || ""; } catch { /* nichts gemerkt */ } }
function freshStore() { localStorage.setItem(freshKey(fresh.path), JSON.stringify({ ...Object.fromEntries(FRESH.map(k => [k, $("rf-" + k).checked])), noise: $("rf-noise").value, tones: $("rf-tones").value })); }
const freshAsk = () => ({ path: fresh.path, track: +$("rf-track").value || 0, noise: $("rf-noise").value, tones: $("rf-tones").value, spans: $("rf-spans").value, ...Object.fromEntries(["hum", "whistle", "clicks", "clip"].map(k => [k, $("rf-" + k).checked])) });
async function freshRun(ask, then) {
  $("rf-error").textContent = ""; $("rf-result").replaceChildren(); $("rf-text").textContent = "Startet …"; $("rf-go").disabled = $("rf-try").disabled = true; $("rf-busy").hidden = $("rf-stop").hidden = false;
  try { then(await side("refresh", ask, $("rf-bar"), $("rf-text"))); } catch (e) { $("rf-error").textContent = e.message; }
  $("rf-go").disabled = $("rf-try").disabled = false; $("rf-busy").hidden = $("rf-stop").hidden = true;
}
$("rf-go").addEventListener("click", () => { freshStore(); freshRun(freshAsk(), r => { drawRecent(); $("rf-result").replaceChildren(freshEars(r, fresh.path), h("div", { className: "row" }, h("button", { type: "button", className: "quiet", onclick: attempt(async e => { const b = e.currentTarget; await navigator.clipboard.writeText([r.name, new Date().toLocaleDateString("de-CH"), "", "Tonspur aufgefrischt mit DubSplice:", ...r.told.map(x => "- " + x)].join("\n")); b.textContent = "Kopiert"; }) }, "Tonbericht kopieren"))); }); });
$("rf-at").addEventListener("input", () => { $("rf-clock").textContent = clock(+$("rf-at").value); });
$("rf-try").addEventListener("click", () => { $("rf-ears").hidden = $("rf-pics").hidden = true; $("rf-found").textContent = ""; freshRun({ ...freshAsk(), trial: true, t: +$("rf-at").value }, r => {
  const s = r.told.join(", "); $("rf-found").textContent = `${s[0].toUpperCase()}${s.slice(1)}. ` + `„Was wurde entfernt?“ ist um ${r.louder} dB verstärkt. Hörst du darin Stimmen oder Musik, nimm eine schwächere Einstellung.`; $("rf-ears").hidden = false; $("rf-pics").hidden = false; for (const [id, w] of [["a", "vorher"], ["b", "nachher"]]) get("fresh_png", { which: w }).then(b => { $("rf-pic-" + id).src = URL.createObjectURL(b); }, () => { $("rf-pics").hidden = true; });
}); });
$("rf-ears").addEventListener("click", attempt(async e => { const w = e.target.closest("button")?.dataset.ear; if (w) await play(await get("fresh_wav", { which: w })); }));
$("fi-go").addEventListener("click", () => browse("file", "Datei wählen", conf.last_dir, path => { checkFile(path); }));
async function checkFile(path) {
  $("fi-error").textContent = ""; $("fi-result").replaceChildren(); $("fi-text").textContent = "Startet …";
  $("fi-go").disabled = true; $("fi-busy").hidden = $("fi-stop").hidden = false;
  try {
    const r = await side("file", { path, repair: $("fi-repair").checked }, $("fi-bar"), $("fi-text"));
    $("fi-result").replaceChildren(h("strong", {}, r.repaired ? `Repariert, die neue Datei heißt ${r.repaired}.` : r.ok ? "Die Datei ist in Ordnung." : "Probleme gefunden."), ...r.problems.map(t => h("p", {}, t)));
  } catch (e) { $("fi-error").textContent = e.message; }
  $("fi-go").disabled = false; $("fi-busy").hidden = $("fi-stop").hidden = true;
}

// ---------------------------------------------------------------- Tonspuren bewerten
let rt = [];
function drawRated() {
  $("rt-files").hidden = $("rt-clear").hidden = !rt.length;
  $("rt-files").replaceChildren(...rt.map(f => h("li", {}, f.name + (f.audio.length > 1 ? ` (${f.audio.length} Tonspuren)` : ""))));
  $("rt-go").disabled = !rt.length;
}
$("rt-add").addEventListener("click", () => browse("file", "Datei mit Ton wählen", rt.at(-1)?.dir || conf.last_dir, async p => {
  const f = await get("inspect", { path: p });
  if (!rt.some(x => x.path === f.path)) rt.push(f);
  $("rt-result").replaceChildren();
  drawRated();
}));
$("rt-clear").addEventListener("click", () => { rt = []; $("rt-result").replaceChildren(); drawRated(); });
$("rt-stop").addEventListener("click", attempt(() => post("side_stop")));
$("rt-go").addEventListener("click", async () => {
  $("rt-error").textContent = ""; $("rt-result").replaceChildren(); $("rt-text").textContent = "Startet …";
  $("rt-go").disabled = $("rt-add").disabled = $("rt-clear").disabled = true; $("rt-busy").hidden = $("rt-stop").hidden = false;
  try {
    const r = await side("rate", { paths: rt.map(f => f.path) }, $("rt-bar"), $("rt-text"));
    $("rt-result").replaceChildren(...r.map(x => h("li", {},
      h("h3", {}, x.name + (x.tracks > 1 ? `, Tonspur ${x.rel + 1}` : "")),
      h("p", {}, h("span", { className: "light " + (x.points >= 85 ? "grün" : x.points >= 65 ? "gelb" : "rot") }, `${x.points} von 100 Punkten`),
        x.heard ? `, gesprochen wird ${x.heard}` : ", keine Sprache erkannt", x.wrong ? h("strong", {}, `. In der Datei steht ${x.lang}`) : ""),
      h("ul", { className: "notes" }, ...(x.minus.length ? x.minus : [["Keine Mängel gefunden", ""]]).map(([a, b]) => h("li", {}, `${a}. ${b}`)), ...x.notes.map(t => h("li", {}, t))),
      h("button", { type: "button", onclick: attempt(async () => {
        await choose("de", x.path);
        if (x.rel) { track.de = x.rel; drawLanes(); }
        openMode("adapt");
      }) }, "Als Tonquelle verwenden"))));
  } catch (e) { $("rt-error").textContent = e.message; }
  $("rt-add").disabled = $("rt-clear").disabled = false; $("rt-busy").hidden = $("rt-stop").hidden = true;
  drawRated();
});

// ---------------------------------------------------------------- Zwei Fassungen vergleichen
const vs = { a: null, b: null };
async function versusSet(k, path) {
  vs[k] = await get("inspect", { path });
  $("vs-" + k).textContent = `${k.toUpperCase()}: ${vs[k].name}`;
  $("vs-go").disabled = !(vs.a && vs.b);
}
for (const k of ["a", "b"]) $("vs-" + k).addEventListener("click", () => browse("file", `Fassung ${k.toUpperCase()} wählen`, (vs[k] || vs.a || vs.b)?.dir || conf.last_dir, p => versusSet(k, p)));
// Eine Stelle erst aus A, dann aus B, beide gleich laut
function versusPlayer(own) {
  const name = { a: own ? "Dein Dub" : "Fassung A", b: own ? "Der Vorschlag" : "Fassung B" }, video = h("video", { controls: true, playsInline: true }), told = h("strong", { role: "status" }); let no = 0, url = "", spot = null;
  const run = async (row, list) => {
    const mine = ++no; spot = row; box.hidden = false; told.textContent = "Wird geladen …";
    try {
      const got = await Promise.all(list.map(k => get("compare_clip", { t: row.a, which: k, n: Math.min(16, row.b - row.a + 6).toFixed(1) })));
      for (let i = 0; i < list.length; i++) {
        if (mine !== no) return;
        URL.revokeObjectURL(url); video.src = url = URL.createObjectURL(got[i]); told.textContent = name[list[i]]; video.load();
        await video.play().catch(() => {});
        if (i < list.length - 1) await new Promise(ok => video.addEventListener("ended", ok, { once: true }));
      }
    } catch (e) { if (mine === no) told.textContent = e.message; }
  };
  const again = (t, list) => h("button", { type: "button", onclick: () => run(spot, list) }, t);
  const box = h("div", { className: "versus-play", hidden: true }, told, video, h("div", { className: "row" }, again(name.a, ["a"]), again(name.b, ["b"]), again("Beide nacheinander", ["a", "b"])));
  return { box, play: (row, tr) => { tr.after(h("tr", { className: "played" }, h("td", { colSpan: 4 }, box))); for (const x of tr.parentElement.querySelectorAll(".played")) if (!x.contains(box)) x.remove(); run(row, ["a", "b"]); } };
}
// Ergebnis: Urteil, beide Seiten im Verhältnis, Zeitleiste mit einer Bahn je Fassung, darunter die Stellen
function drawVersus(r) {
  const secs = k => r.rows.filter(x => x.better === k).reduce((n, x) => n + x.b - x.a, 0), A = secs("A"), B = secs("B"), dur = r.dur || Math.max(1, ...r.rows.map(x => x.b));
  const lane = k => h("div", { className: "vlane" }, h("strong", {}, k), h("div", { className: "vtrack" }, ...r.rows.filter(x => x.better === k || !x.better).map(x => {
    const i = h("i", { className: x.better ? "on" : "", title: `${clock(x.a)} bis ${clock(x.b)}: ${x.why}` }); i.style.left = `${x.a / dur * 100}%`; i.style.width = `${(x.b - x.a) / dur * 100}%`; return i; })));
  const ticks = h("div", { className: "ticks", "aria-hidden": "true" }), side = (k, n, sum) => h("div", { className: "vside" + (r.better === k ? " first" : "") }, h("p", {}, h("strong", {}, k), " ", h("span", { "data-own": "" }, n)), h("p", { className: "vsum" }, clock(sum)), h("small", {}, "Ton besser als in der anderen"));
  new ResizeObserver(() => scale(ticks, 0, dur)).observe(ticks);
  const more = r.rows.length > 12, player = versusPlayer(r.own), body = h("tbody", {}, ...r.rows.map((x, i) => {
    const tr = h("tr", { hidden: more && i >= 12 }, h("td", {}, `${clock(x.a)} bis ${clock(x.b)}`), h("td", {}, x.why), r.own ? null : h("td", {}, x.better ? h("span", { className: "win" }, x.better) : "Unklar"), h("td", {}, h("button", { type: "button", onclick: () => player.play(x, tr) }, "Beide anhören"))); return tr; }));
  const all = more ? h("button", { type: "button", className: "quiet", onclick: () => { for (const t of body.children) t.hidden = false; all.remove(); } }, `Alle ${r.rows.length} Stellen zeigen`) : null;
  $("vs-result").replaceChildren(h("div", { className: "vresult" }, h("h3", {}, !r.rows.length ? "Beide klingen praktisch gleich" : r.own ? `${r.rows.length} ${r.rows.length === 1 ? "Abweichung" : "Abweichungen"} von deinem Dub` : r.better ? `Fassung ${r.better} ist besser` : "Keine der beiden ist klar besser"),
    r.rows.length && !r.own ? h("div", { className: "vsides" }, side("A", r.names[0], A), side("B", r.names[1], B)) : null, h("p", { className: "soft" }, r.summary), r.habits?.length ? h("details", { open: true }, h("summary", {}, "Das machst du öfter anders als DubSplice"), h("ul", { className: "notes" }, ...r.habits.map(t => h("li", {}, t)))) : null,
    r.rows.length && !r.own ? h("figure", { className: "vline" }, h("figcaption", {}, "Dunkel: Hier ist diese Fassung besser. Hell in beiden Bahnen: verschieden, aber nicht eindeutig."), lane("A"), lane("B"), ticks) : null,
    r.rows.length ? h("table", { className: "vs" }, h("thead", {}, h("tr", {}, ...["Stelle", "Unterschied", ...r.own ? [] : ["Besser"], "Anhören"].map(t => h("th", {}, t)))), body) : null, all,
    h("div", { className: "row" }, h("button", { type: "button", onclick: attempt(() => post("compare_open", { english: ENGLISH })) }, "Bericht mit Hörproben öffnen"))));
}
$("vs-stop").addEventListener("click", attempt(() => post("side_stop")));
$("vs-go").addEventListener("click", () => versusRun(() => side("compare", { a: vs.a.path, b: vs.b.path, own: $("vs-own").checked }, $("vs-bar"), $("vs-text"))));
async function versusRun(work) {
  $("vs-error").textContent = ""; $("vs-result").replaceChildren(); $("vs-text").textContent = "Startet …";
  $("vs-go").disabled = true; $("vs-busy").hidden = $("vs-stop").hidden = false;
  try {
    drawVersus(await work());
  } catch (e) { $("vs-error").textContent = e.message; }
  $("vs-go").disabled = !(vs.a && vs.b); $("vs-busy").hidden = $("vs-stop").hidden = true;
}


// ---------------------------------------------------------------- Ansichten und Reiter
// Einstellungen: links die Bereiche, rechts der gewählte. Die Suche zeigt Treffer aus allen
const topicList = [...document.querySelectorAll(".topic")], topicButton = new Map();
let topicNow = topicList.find(t => t.id === localStorage.getItem("topic")) || topicList[0];
function pickTopic(t) {
  topicNow = t; localStorage.setItem("topic", t.id); $("set-find").value = ""; $("set-none").hidden = true;
  for (const x of topicList) { x.hidden = x !== t; topicButton.get(x).toggleAttribute("aria-current", x === t); }
  for (const x of document.querySelectorAll(".set.nomatch")) x.classList.remove("nomatch");
}
// Werkzeuge: links die Regale nach Zweck, rechts deren Inhalt mit einem Satz dazu, erst dann das Werkzeug. Häufiges steht vorn
const SHELVES = [
  { over: "Ton", nav: "Anpassen", name: "Ton anpassen", parts: [["Zeit und Länge", ["ft-shift", "ft-fit"]], ["Lautstärke", ["ft-voices", "ft-louder", "ft-even", "ft-night"]], ["Format", ["ft-convert"]]] },
  { over: "Ton", nav: "Reparieren", name: "Ton reparieren", parts: [["Das Wichtigste auf einmal", ["p-fresh"]], ["Störgeräusche", ["ft-clicks", "ft-template", "ft-deess", "ft-echo"]], ["Löcher und Ausfälle", ["ft-patch", "ft-channel", "ft-room"]], ["Bandlauf und Tempo", ["ft-steady", "ft-speed"]]] },
  { over: "Video", nav: "Schneiden", name: "Schneiden und teilen", parts: [["Kürzen", ["ft-trim", "ft-snippet", "ft-phone"]], ["Teilen und verbinden", ["ft-split", "ft-join"]], ["Kapitel", ["ft-chapters"]]] },
  { over: "Video", nav: "Bild", name: "Bild", parts: [["Seitenverhältnis", ["ft-aspect", "ft-crop"]], ["Bildtechnik", ["ft-fields", "ft-hdr"]], ["Zeigen und finden", ["ft-sheet", "ft-scene"]]] },
  { over: "Spuren", nav: "Untertitel", name: "Untertitel", parts: [["An den Film anpassen", ["p-subs", "ft-submove", "ft-subseason"]], ["Vorhandene verbessern", ["ft-pace", "ft-subclean", "ft-subconvert", "ft-fonts"]], ["Neue erstellen", ["p-forced", "ft-subforced", "ft-subtwo", "ft-subheard"]]] },
  { over: "Spuren", nav: "Spuren und Titel", name: "Spuren und Titel", parts: [["Ton und Untertitel", ["ft-add", "ft-extract", "ft-comments"]], ["Angaben zum Film", ["ft-cover"]]] },
  { over: "Dateien", nav: "Retten", name: "Datei retten", parts: [["", ["pr-file", "ft-rescue"]]] },
];
const ALONE = ["p-recent", "p-discs", "p-flows"];          // stehen selbst im Menü, ohne Regal davor
let shelfNow = SHELVES.find(s => s.name === localStorage.getItem("shelf")) || SHELVES[0];
const shelfOf = t => SHELVES.find(s => s.parts.some(x => x[1].includes(t.id))) || (ALONE.includes(t.id) ? null : SHELVES.at(-1));
const shelfMark = name => { for (const b of $("tl-nav").querySelectorAll("button")) { const on = b.dataset.shelf === name; b.toggleAttribute("aria-current", on); const bar = $("tl-nav"); if (on && bar.scrollWidth > bar.clientWidth) bar.scrollLeft = b.offsetLeft - bar.offsetLeft - 16; } };
function shelfPage(title, parts) {
  for (const x of placesOf("tl-nav")) x.hidden = true;
  $("tl-back").hidden = true; $("tl-shelf").hidden = false;
  $("tl-shelf").replaceChildren(h("h2", {}, title), ...parts.filter(x => x[1].length).map(([name, tools]) => h("div", { className: `shelfpart${name ? " named" : ""}` }, name ? h("h3", {}, name) : "", h("ul", { className: "toollist" }, ...tools.map(toolLine)))));
}
function showShelf(s) {
  shelfNow = s; localStorage.setItem("shelf", s.name); localStorage.removeItem("place tl-nav"); $("tl-find").value = "";
  const known = s.parts.flatMap(x => x[1]), rest = placesOf("tl-nav").filter(t => shelfOf(t) === s && !known.includes(t.id));
  shelfPage(s.name, [...s.parts.map(([n, ids]) => [n, ids.map($).filter(Boolean)]), ["", rest]]); shelfMark(s.name);
}
function showTool(t) {
  const s = shelfOf(t); localStorage.setItem("place tl-nav", t.id); $("tl-shelf").hidden = true;
  for (const x of placesOf("tl-nav")) x.hidden = x !== t;
  $("tl-back").hidden = !s; if (s) { shelfNow = s; $("tl-back").replaceChildren(h("button", { type: "button", className: "quiet", onclick: () => showShelf(s) }, s.name)); }
  shelfMark(s ? s.name : t.id); t.opened?.();
  if (!s) return;
  const b = h("button", { type: "button", className: "quiet favour", onclick: () => { const l = favTools(), on = l.includes(t.id); localStorage.setItem("favtools", JSON.stringify(on ? l.filter(x => x !== t.id) : [...l, t.id])); pinned(); drawFavs(); } });
  const pinned = () => { const on = favTools().includes(t.id); b.setAttribute("aria-pressed", String(on)); b.textContent = on ? "Aus den Favoriten nehmen" : "Zu den Favoriten"; };
  pinned(); $("tl-back").append(b);
}
// Favoriten: stehen im Menü ganz oben, sobald es welche gibt
const favTools = () => { try { return JSON.parse(localStorage.getItem("favtools") || "[]"); } catch { return []; } };
function drawFavs() {
  const box = $("tl-favs"), list = favTools().map($).filter(t => t?.closest(".tools")); box.hidden = !list.length;
  box.replaceChildren(h("p", {}, "Favoriten"), ...list.map(t => h("button", { type: "button", onclick: () => { showTool(t); if (scrollY > 200) scrollTo({ top: 0 }); } }, t.querySelector("h2").textContent)));
}
function buildShelves() {
  const go = (label, key, f) => h("button", { type: "button", "data-shelf": key, onclick: () => { f(); if (scrollY > 200) scrollTo({ top: 0 }); } }, label);
  $("tl-nav").replaceChildren(h("div", { id: "tl-favs", role: "group", "aria-label": "Favoriten", hidden: true }), h("div", { role: "group", "aria-label": "DVD und Blu-ray" }, h("p", {}, "DVD und Blu-ray"), go("DVDs auslesen", "p-discs", () => showTool($("p-discs")))), ...[...new Set(SHELVES.map(s => s.over))].map(o => h("div", { role: "group", "aria-label": o }, h("p", {}, o), ...SHELVES.filter(s => s.over === o).map(s => go(s.nav, s.name, () => showShelf(s))))), h("div", { className: "tl-last" }, go("Abläufe", "p-flows", () => showTool($("p-flows"))), go("Zuletzt geschrieben", "p-recent", () => showTool($("p-recent")))));
  drawFavs();
  const last = $(localStorage.getItem("place tl-nav") || ""); if (last?.closest(".tools")) showTool(last); else showShelf(shelfNow);
}
// Sammlung und Prüfen: ebenso, die Bereiche stehen in Gruppen. Je Seite bleibt der zuletzt gewählte offen
const placeButton = new Map(), placesOf = nav => [...$(nav).closest("section").querySelectorAll(".place")];
function pickPlace(t) {
  const nav = t.closest("section:has(.topics)").querySelector("nav").id;
  if (nav === "tl-nav") return showTool(t);
  localStorage.setItem("place " + nav, t.id);
  for (const x of placesOf(nav)) { x.hidden = x !== t; placeButton.get(x).toggleAttribute("aria-current", x === t); }
  const bar = $(nav), b = placeButton.get(t); if (bar.scrollWidth > bar.clientWidth) bar.scrollLeft = b.offsetLeft - bar.offsetLeft - 16;      // schmal: die Bereiche stehen in einer Zeile zum Schieben
}
function buildNav(nav) {
  $(nav).replaceChildren();
  const all = placesOf(nav);
  for (const g of new Set(all.map(t => t.dataset.group)))
    $(nav).append(h("div", { role: "group", "aria-label": g }, h("p", {}, g), ...all.filter(t => t.dataset.group === g).map(t => { const b = h("button", { type: "button", onclick: () => { pickPlace(t); if (scrollY > 200) scrollTo({ top: 0 }); } }, t.querySelector("h2").textContent); placeButton.set(t, b); return b; })));
  pickPlace(all.find(t => t.id === localStorage.getItem("place " + nav)) || all[0]);
}
for (const nav of ["co-nav", "vs-nav"]) buildNav(nav);
buildShelves();
for (const b of document.querySelectorAll(".to-stock")) b.addEventListener("click", () => { pickPlace($("stock")); $("sk-folder").focus(); });
const reveal = e => { needPro(e); const t = e?.closest(".topic"), c = e?.closest(".place"); if (t) pickTopic(t); if (c?.matches(".adapt")) startWith(c.id); else if (c) pickPlace(c); if (e?.closest("#set-body")) openSet(true); const m = e?.closest(".drop, #more-tests"); if (m) m.open = true; };
for (const t of topicList) { const b = h("button", { type: "button", className: t.classList.contains("pro") ? "pro" : "", onclick: () => { pickTopic(t); if (scrollY > 200) scrollTo({ top: 0 }); } }, t.querySelector("h2").textContent); topicButton.set(t, b); $("set-nav").append(b); }
$("set-find").addEventListener("input", () => {
  const words = $("set-find").value.toLowerCase().split(/\s+/).filter(Boolean); let n = 0;
  if (!words.length) return pickTopic(topicNow);
  for (const t of topicList) {
    let some = 0; const name = t.querySelector("h2").textContent.toLowerCase();
    for (const s of t.querySelectorAll(".set")) { const hit = !s.hidden && words.every(w => (name + " " + s.textContent.toLowerCase()).includes(w)); s.classList.toggle("nomatch", !hit); some += hit; }
    t.hidden = !some; n += some; topicButton.get(t).toggleAttribute("aria-current", false);
  }
  $("set-none").hidden = !!n;
});
pickTopic(topicNow);
const MODES = ["adapt", "jobs", "compare", "tools", "collection", "program"];
// Zwei Ansichten: „Einfach“ zeigt den Weg von zwei Fassungen zum fertigen Film, „Profi“ alles. Gemerkt in diesem Browser. Wer DubSplice schon kennt, behält „Profi“
const viewNow = () => document.body.dataset.look;
function setView(v, tell) {
  document.body.dataset.look = v; localStorage.setItem("look", v);
  for (const k of ["simple", "pro"]) $("view-" + k).setAttribute("aria-pressed", String(k === v));
  if (v === "simple" && $("mode-" + document.body.dataset.mode)?.classList.contains("pro")) openMode("adapt");
  if (v === "simple" && topicNow?.classList.contains("pro")) pickTopic(topicList[0]);
  if (tell) banner("Dafür ist jetzt die Ansicht „Profi“ an. Zurück geht es oben rechts mit „Einfach“.", true);
}
const needPro = e => { if (viewNow() === "simple" && e?.closest(".pro")) setView("pro", true); };
for (const k of ["simple", "pro"]) $("view-" + k).addEventListener("click", () => { banner(""); setView(k); });
document.body.dataset.look = localStorage.getItem("look") === "simple" ? "simple" : "pro";
for (const k of ["simple", "pro"]) $("view-" + k).setAttribute("aria-pressed", String(k === viewNow()));
function openMode(m) {
  needPro($("mode-" + m));
  document.body.dataset.mode = m;
  for (const x of MODES) $("mode-" + x).toggleAttribute("aria-current", false);
  $("mode-" + m).setAttribute("aria-current", "page");
  if (m === "adapt") startWith("new");
  if (m === "jobs") attempt(drawPast)();
  if (m === "program") cacheSize();
  if (m === "collection") { attempt(drawPlaces)(); stockResume().catch(() => {}); }
  scrollTo({ top: 0 });
}
for (const m of MODES) $("mode-" + m).addEventListener("click", () => openMode(m));
// Wo eine Nebenarbeit angezeigt wird: Ein Klick oben führt dorthin, auch nach dem Neuladen der Seite
const SIDE_AT = { "Folgen zuordnen": ["adapt", "se-go"], "Folgen auslesen": ["adapt", "se-go"], "Grafikkarte testen": ["program", "gpubox"], "Neue Filme": ["collection", "sk-places"], "Titel lesen": ["adapt", "name-open"], "Filmtitel": ["program", "titles-imdb"], "Neue Version": ["program", "update"], "Selbsttest": ["program", "update"], "NVIDIA-Unterstützung": ["program", "cudabox"], "Filmbestand": ["collection", "stock"], "Auswertung": ["collection", "sk-advice"], "Sammlung": ["compare", "co-go"], "Filme zuordnen": ["adapt", "fo-go"],
  "Namen vorschlagen": ["tools", "ti-go"], "Vergleich": ["compare", "vs-go"], "Dub Doctor": ["compare", "dr-go"], "Bewertung": ["compare", "rt-go"], "Datei prüfen": ["tools", "fi-go"], "Untertitel": ["tools", "su-go"], "Tonspur auffrischen": ["tools", "rf-go"], "Spuren ordnen": ["tools", "ts-go"], "Tempo begradigen": ["jobs"], "DVDs ansehen": ["tools", "di-go"], "DVDs auslesen": ["tools", "di-go"], "Ablauf": ["tools", "fl-new"], "Hörprobe": ["tools", "rf-go"] };
let sideNow = null;
$("live").addEventListener("click", () => {
  const [mode, id] = sideNow ? SIDE_AT[sideNow] || [] : ["jobs"];
  if (!mode) return;
  openMode(modeOf($(id)) || mode);
  if (id) { reveal($(id)); $(id).scrollIntoView({ block: "center" }); }
});
// Läuft noch etwas vom letzten Besuch? Dann Fortschritt und Ergebnis wieder dort zeigen, wo es begonnen wurde
async function sideResume() {
  const s = await get("side").catch(() => ({}));
  if (!s.running) return;
  if (s.what === "Filmtitel") { openMode("program"); reveal($("titles-imdb")); $("titles-imdb").scrollIntoView({ block: "center" }); await titlesFollow(); }
  else if (s.what === "Filmbestand") openMode("collection");
  else if (s.what === "Folgen auslesen") { openMode("adapt"); startWith("season"); const d = await seasonRun(() => follow($("se-bar"), $("se-text"))); if (d) seasonDone(d); }
  else if (s.what === "Vergleich") { openMode("compare"); pickPlace($("p-versus")); await versusRun(() => follow($("vs-bar"), $("vs-text"))); }
  else if (s.what === "Dub Doctor") { openMode("compare"); await doctor(null); }
}
$("resume").addEventListener("click", attempt(async () => { await post("resume"); await poll(); }));

$("past-page").addEventListener("click", attempt(async () => { await post("overview", { english: ENGLISH }); }));
$("past-q").addEventListener("input", () => filterPast());
$("past-by").addEventListener("change", attempt(() => drawPast()));
$("past-adopt").addEventListener("click", () => browse("dir", "Ordner mit fertigen Filmen wählen", conf.last_dir, async p => {
  const n = (await post("history_adopt", { folder: p })).names.length;
  $("past-adopted").textContent = !n ? "Hier liegt kein weiterer fertiger Film mit Projektdatei." : n === 1 ? "Ein Film aufgenommen." : `${n} Filme aufgenommen.`;
  await drawPast();
}));
// Links zur Seite des Films bei TMDB und IMDb, soweit bekannt, und zur Suche bei OFDb und Schnittberichte. where: { id } aus dem Verlauf oder { path } aus dem Bestand
// Was der Benutzer bei den Filmen ausgeblendet hat
const LINKS = ["data", "dubs", "cuts", "discs", "own"], hides = k => (conf.film_info_off || []).includes(k);
function drawFilmInfo() { for (const b of document.querySelectorAll("#film-info input")) b.checked = !hides(b.value); }
$("film-info").addEventListener("change", attempt(async () => {
  try { conf.film_info_off = (await post("film_info", { off: [...document.querySelectorAll("#film-info input:not(:checked)")].map(b => b.value) })).off; } finally { drawFilmInfo(); }
}));
function filmLinks(box, where) {
  if (LINKS.every(hides)) return box;
  get("film_pages", where).then(r => {
    // Nach dem geordnet, was man dort sucht
    const groups = [["Filmdaten", !hides("data") && [["TMDB", r.tmdb], ["IMDb", r.imdb], ["OFDb", r.ofdb]]], ["Synchronisation", !hides("dubs") && [["Synchronkartei", r.dubs]]], ["Schnittfassungen", !hides("cuts") && [["Schnittberichte", r.cuts], ["DVDCompare", r.runs]]],
      ["Ausgaben", !hides("discs") && [["Blu-ray.com", r.discs], ["Videotapes", r.tapes]]], ["Eigene Links", !hides("own") && r.own]].map(([t, xs]) => [t, (xs || []).filter(x => x[1])]).filter(g => g[1].length);
    box.replaceChildren(...groups.map(([t, xs]) => h("span", { className: "linkset", role: "group", "aria-label": t }, h("span", { className: "what" }, t), h("span", { className: "them" }, ...xs.map(([n, u]) => h("a", { href: u, target: "_blank", rel: "noopener", "data-own": "" }, n))))));
  }).catch(() => {});
  return box;
}
// Eigene Links: je Zeile Name und Adresse mit Platzhaltern, gespeichert wird beim Verlassen des Felds
function drawOwnLinks(rows) {
  const line = ([n, u]) => h("li", { className: "row" }, h("input", { type: "text", value: n, maxLength: 30, placeholder: "Name", "aria-label": "Name des Links" }), h("input", { type: "text", value: u, spellcheck: false, placeholder: "https://…?q={titel}", "aria-label": "Adresse mit Platzhalter" }),
    h("button", { type: "button", className: "quiet", onclick: attempt(async e => { e.currentTarget.closest("li").remove(); await save(); }) }, "Entfernen"));
  const box = $("links-own"), save = async () => {
    const got = [...box.children].map(li => [...li.querySelectorAll("input")].map(i => i.value.trim()));
    $("links-text").textContent = "";
    if (got.some(([n, u]) => !n !== !u)) return;          // erst speichern, wenn beides da steht
    try { conf.links = (await post("links", { links: got })).links; $("links-text").textContent = "Gespeichert."; } catch (e) { $("links-text").textContent = e.message; }
  };
  box.replaceChildren(...rows.map(line)); box.onchange = save;
  $("links-add").onclick = () => { box.append(line(["", ""])); box.lastChild.querySelector("input").focus(); };
}
// Alle Plakate zum Film, ein Klick nimmt eines
async function pickPoster(x, pic) {
  const box = $("posters-body"), say = t => { $("posters-text").textContent = t; }; box.replaceChildren(); say("Plakate werden geholt …"); $("posters").showModal();
  try {
    const { posters } = await get("film_posters", { id: x.id }); say(posters.length ? "Daten und Bilder von TMDB. Ein Klick nimmt das Plakat." : "TMDB hat zu diesem Film kein Plakat.");
    box.replaceChildren(...posters.map(p => {
      const img = h("img", { alt: "", loading: "lazy" }), b = h("button", { type: "button", "aria-label": `Plakat ${p.lang || "ohne Schrift"}`, onclick: async () => { try { await post("film_poster", { id: x.id, path: p.path }); pictures.delete(x.id); const n = await get("picture", { id: x.id }); URL.revokeObjectURL(pic.src); pic.src = URL.createObjectURL(n); $("posters").close(); } catch (e) { say(e.message); } } }, img, h("small", {}, p.lang ? p.lang.toUpperCase() : "ohne Schrift"));
      new IntersectionObserver((es, o) => { if (es.some(e => e.isIntersecting)) { o.disconnect(); get("film_poster", { id: x.id, path: p.path }).then(n => { img.src = URL.createObjectURL(n); }, () => b.remove()); } }, { root: box, rootMargin: "300px" }).observe(b);
      return b; }));
  } catch (e) { say(e.message); }
}
$("posters-close").addEventListener("click", () => $("posters").close());
$("posters").addEventListener("click", e => { if (e.target === e.currentTarget) e.currentTarget.close(); });
const linkBox = () => h("span", { className: "links", "data-own": "" });
// Bild zu einem Film, geladen erst, wenn es in Sicht kommt. box bekommt die Klasse „pic“, sobald eines da ist
function filmPicture(box, path) {
  const links = linkBox();
  const pic = h("img", { className: "poster", alt: "", hidden: true });
  pic.addEventListener("load", () => { pic.hidden = false; box.classList.add("pic"); });
  new IntersectionObserver((es, o) => { if (es.some(e => e.isIntersecting)) { o.disconnect(); get("film_picture", { path }).then(b => { pic.src = URL.createObjectURL(b); }).catch(() => {}).then(() => filmLinks(links, { path })); } }, { rootMargin: "300px" }).observe(box);
  box.querySelector("h3").after(links);
  box.prepend(pic);
  return box;
}
$("past-find").addEventListener("click", () => browse("dir", "Wo soll gesucht werden?", conf.last_dir, async p => {
  $("past-bar").hidden = false;
  try { const { found, sources, left } = await side("history_find", { folder: p }, $("past-bar"), $("past-text")), all = [...found, ...sources], drives = [...new Set(left.map(x => x.drive).filter(Boolean))], rest = left.filter(x => !x.drive); await drawPast();
    $("past-text").replaceChildren(h("span", {}, all.length ? `${all.length} wiedergefunden: ${all.map(x => x.name).slice(0, 4).join(", ")}` : "Dort liegt nichts von dem, was vermisst wird."), drives.length ? h("span", {}, ` Nicht angeschlossen, mit Quellen darauf: ${drives.join(", ")}.`) : "", rest.length ? h("span", {}, ` Es fehlen noch: ${rest.map(x => x.name).slice(0, 6).join(", ")}.`) : ""); }
  catch (e) { $("past-text").textContent = e.message; }
  $("past-bar").hidden = true;
}));
function filterPast() {
  const q = $("past-q").value.trim().toLowerCase(); let n = 0;
  for (const li of $("past").children) {
    if (li.matches(".shelf, .season")) { li.hidden = !!q || !!picking && li.matches(".season"); continue; }
    li.hidden = q ? !q.split(/\s+/).every(w => li.dataset.words.includes(w)) : !!li.dataset.part && !picking && !seasonShown.has(li.dataset.id); n += !li.hidden;
  }
  if (q) $("past-text").textContent = n ? `${n} gefunden` : "Nichts gefunden."; else if (/gefunden|found/.test($("past-text").textContent)) $("past-text").textContent = "";
}
// Vorschlag eines KI-Programms: Was geschieht, sagt DubSplice, die Begründung stammt von der KI
function tipBox(t, play) {
  const end = on => attempt(async () => { await post("tip", { id: t.id, on }); await poll(); await drawPast(); if (on) scrollTo({ top: 0 }); });
  return h("div", { className: "aitip" }, h("h4", {}, "Vorschlag der KI"), h("ul", { className: "notes" }, ...t.what.map((w, i) => h("li", {}, w + " ", t.places[i] ? h("button", { type: "button", className: "quiet", onclick: () => play(t.places[i][0]) }, "Anhören") : null))),
    t.reason ? h("p", { className: "soft" }, "Begründung der KI: ", h("span", { "data-own": "" }, t.reason)) : null,
    h("div", { className: "row" }, h("button", { type: "button", className: "primary", onclick: end(true) }, "Annehmen und neu schreiben"), h("button", { type: "button", onclick: end(false) }, "Ablehnen"), h("span", { className: "soft" }, "Der neue Film entsteht daneben, der bisherige bleibt.")));
}
// ---- Klang auswählen: dieselbe Stelle in mehreren Bearbeitungen, gleich laut, Umschalten mitten im Hören
function soundLab(x) {
  const at = h("input", { type: "text", size: 9, value: clock(Math.min(x.dur / 3, 1200)), "aria-label": "Stelle für die Hörproben" }), text = h("p", { className: "soft", role: "status" }), bar = h("progress", { max: 1, value: 0, hidden: true, "aria-label": "Fortschritt" });
  const out = h("div", {}), go = h("button", { type: "button" }, "Hörproben rechnen");
  go.addEventListener("click", async () => {
    const t = parseClock(at.value);
    if (Number.isNaN(t) || t < 0 || t > x.dur) { text.textContent = `Gib eine Zeit im Film an, zum Beispiel 0:19:33. Er ist ${clock(x.dur)} lang.`; return; }
    go.disabled = true; bar.hidden = false; out.replaceChildren(); text.textContent = "Startet …";
    try {
      const r = await side("lab", { id: x.id, t }, bar, text), sound = {};
      text.textContent = "Alle Proben sind gleich laut. Du kannst mitten im Hören umschalten.";
      const audio = h("audio", { controls: true, loop: true }), take = h("button", { type: "button", className: "primary" }, "Film mit diesem Klang neu schreiben");
      let now = null;
      const pick = async i => {
        const b = sound[i.key] ||= URL.createObjectURL(await get("lab_wav", { key: i.key })), pos = audio.currentTime || 0;
        now = i.key; audio.src = b;
        audio.addEventListener("loadedmetadata", () => { audio.currentTime = Math.min(pos, audio.duration - .1); audio.play().catch(() => {}); }, { once: true });
        for (const [k, el] of keys) el.setAttribute("aria-pressed", k === now);
        take.disabled = now === "orig";
      };
      const keys = r.items.map(i => [i.key, h("button", { type: "button", "aria-pressed": "false", onclick: attempt(() => pick(i)) }, i.name)]);
      take.disabled = true;
      take.addEventListener("click", attempt(async () => { const j = await post("lab_take", { id: x.id, key: now }); text.textContent = `Eingereiht: ${j.name}. Der bisherige Film bleibt daneben stehen.`; await poll(); }));
      out.replaceChildren(h("div", { className: "row" }, ...keys.map(k => k[1])), audio, h("div", { className: "row" }, take, h("span", { className: "soft" }, "Der Schnitt bleibt, geändert wird nur der Klang.")));
    } catch (e) { text.textContent = e.message; }
    go.disabled = false; bar.hidden = true;
  });
  return h("details", { className: "lab" }, h("summary", {}, "Klang auswählen"), h("p", { className: "soft" }, "Rechnet 20 Sekunden in mehreren Bearbeitungen, vom unbearbeiteten Ton bis kräftig entrauscht und aufgehellt. Am besten eine Stelle mit Dialog und Musik nehmen."),
    h("div", { className: "row" }, h("label", { className: "row" }, "Stelle", at), go), text, bar, out);
}
// ---- Frühere Schnittpläne: Was war besser? Zurückholen schreibt den Film daneben neu
function planBox(x, play) {
  const list = h("ul", { className: "lines" }), said = h("p", { className: "soft", role: "status" });
  const box = h("details", { className: "lab" }, h("summary", {}, "Frühere Schnittpläne"), h("p", { className: "soft" }, "Passt du einen Film neu an, bleibt der bisherige Schnittplan hier erhalten, bis zu zwölf je Film."), list, said);
  box.addEventListener("toggle", async () => {
    if (!box.open) return;
    try {
      const { items } = await get("plans", { id: x.id });
      list.replaceChildren(...items.map(p => h("li", {}, h("strong", {}, p.now ? "Jetziger Stand" : p.time || "Ohne Datum"), h("span", {}, ` ${[p.grade !== null ? `Note ${p.grade}` : "ohne Note", `${p.cuts} Schnitte`, `${Math.round(p.orig)} s Originalton`].join(", ")}`),
        p.now ? null : h("div", { className: "soft" }, p.places.length ? `Anders an ${p.places.length} Stelle(n), zusammen ${Math.round(p.secs)} s` : "Kein hörbarer Unterschied im Schnitt"),
        p.now ? null : h("div", { className: "row" }, ...p.places.slice().sort((a, b) => b[1] - b[0] - a[1] + a[0]).slice(0, 6).map(([a]) => h("button", { type: "button", className: "quiet", title: "Stelle im jetzigen Film abspielen", onclick: () => play(a) }, clock(a))),
          h("button", { type: "button", onclick: attempt(async () => { const j = await post("plan_take", { id: x.id, plan: p.id }); said.textContent = `Eingereiht: ${j.name}. Der bisherige Film bleibt daneben stehen.`; await poll(); }) }, "Damit neu schreiben")))));
      said.textContent = items.length > 1 ? "" : "Noch kein früherer Stand.";
    } catch (e) { said.textContent = e.message; }
  });
  return box;
}
let tipCount = null;
function proofButton(id) {
  const has = () => proof.some(p => p.id === id), text = () => has() ? "Aus dem Prüfsatz nehmen" : "In den Prüfsatz";
  const b = h("button", { type: "button", title: "Nach Änderungen am Programm nachrechnen und melden, wenn das Ergebnis schlechter wird", onclick: attempt(async () => { drawProof(await post("proof", { id, on: !has() })); b.textContent = text(); }) }, text());
  return b;
}
// Einmal geholte Bilder bleiben, damit beim Neuzeichnen nichts flackert
const pictures = new Map(), pictureOf = id => { if (!pictures.has(id)) { const p = get("picture", { id }).then(b => URL.createObjectURL(b)); pictures.set(id, p); p.catch(() => pictures.delete(id)); } return pictures.get(id); };
function pastView(kind) {
  const wall = kind === "wall"; $("past").classList.toggle("wall", wall);
  $("past-list").setAttribute("aria-pressed", !wall); $("past-wall").setAttribute("aria-pressed", wall);
}
for (const k of ["list", "wall"]) $("past-" + k).addEventListener("click", () => { localStorage.setItem("past", k); pastView(k); if (k === "wall") foldAll(); });
pastView(localStorage.getItem("past"));
// Ein Projekt für das eigene Schnittprogramm: Hier gibt es nichts abzuspielen, nur den Ordner und, wenn jemand doch will, den Editor
function cutterCard(x) {
  const todo = x.diag.filter(d => d.level !== "Gut zu wissen").length, name = conf.cutters.find(c => c[0] === x.cutter)?.[1] || "", go = what => attempt(() => post("history_open", { id: x.id, what })), known = x.cutter !== "other";
  const li = h("li", { className: "handed" }, h("div", { className: "film" }, h("div", { className: "film-text" }, h("h3", { "data-own": "" }, x.label[0], x.label[1] ? h("span", { className: "year" }, ` ${x.label[1]}`) : null),
    h("p", { className: "soft" }, x.there ? `Projekt für ${name}, ${new Date(x.time * 1000).toLocaleString(ENGLISH ? "en-GB" : "de-DE", { dateStyle: "medium", timeStyle: "short" })}` : "Der Ordner ist nicht mehr da."),
    x.there ? h("p", {}, todo ? `${todo === 1 ? "Ein Punkt steht" : `${todo} Punkte stehen`} als Marker im Projekt und in der Prüfliste.` : "Nichts Auffälliges gefunden.") : null,
    h("div", { className: "row" }, x.there && known ? h("button", { type: "button", className: "primary", onclick: go("file") }, "Projekt öffnen") : null, x.there ? h("button", { type: "button", className: known ? "" : "primary", onclick: go("folder") }, "Ordner zeigen") : null, x.there ? h("button", { type: "button", onclick: go("list") }, "Prüfliste") : null,
      x.editable ? h("button", { type: "button", className: "quiet", title: "Ohne neue Analyse, daraus wird ein fertiger Film", onclick: attempt(async () => { await intoEditor(x.project); }) }, "Doch hier im Editor fertigstellen") : null,
      h("button", { type: "button", className: "quiet", onclick: attempt(async () => { await forgetFilms([x.id]); }) }, "Aus der Liste entfernen")))));
  li.dataset.id = x.id; li.dataset.title = x.label[0]; li.dataset.words = [x.name, x.adj, x.ref, ...x.label].join(" ").toLowerCase(); return li;
}
const pastTab = new Map(), pastOpen = new Set(), seasonOpen = new Set(), seasonShown = new Set();          // aufgeklappte Staffeln, und welche ihrer Folgen gerade darunter stehen
// Die Folgen einer Staffel stehen als eine Karte in der Liste. Ein Klick auf eine Folge zeigt ihre eigene Karte darunter
function seasonCards(items, waits) {
  const groups = new Map(); for (const x of items) if (x.season) groups.set(x.season.key, [...groups.get(x.season.key) || [], x]);
  const row = new Map([...$("past").children].map(li => [li.dataset.id, li]));
  for (const [key, xs] of groups) {
    if (xs.length < 3) continue;
    const eps = [...xs].sort((a, b) => a.season.no - b.season.no), first = row.get(xs[0].id), { show, season } = eps[0].season, open = eps.filter(x => x.there && waits(x)), marks = eps.filter(x => x.grade).map(x => x.grade.total), secs = eps.reduce((n, x) => n + x.long, 0);
    const pic = h("img", { className: "poster", alt: "", hidden: true }), bar = h("button", { type: "button", className: "toggle", "aria-expanded": "false" }, h("span", { "data-own": "" }, show), h("span", { className: "year" }, `, Staffel ${season}`)), tiles = new Map();
    const draw = () => { for (const x of eps) { const on = seasonShown.has(x.id); row.get(x.id).hidden = !on; tiles.get(x.id).setAttribute("aria-pressed", on); } };
    const showOne = (x, only) => { const on = only || !seasonShown.has(x.id); for (const y of eps) seasonShown.delete(y.id); if (on) seasonShown.add(x.id); draw(); const li = row.get(x.id); if (on) { if (li.classList.contains("shut")) li.querySelector(".arrow").click(); li.scrollIntoView({ block: "nearest" }); } };
    const next = open.length ? h("button", { type: "button", className: "primary", onclick: () => { const at = open.findIndex(x => seasonShown.has(x.id)); showOne(open[(at + 1) % open.length], true); } }, "Nächste offene Folge") : null;
    const grid = h("div", { className: "episodes" }, ...eps.map(x => { const n = x.there ? waits(x) : 0, b = h("button", { type: "button", "aria-pressed": "false", title: x.there ? x.verdict || "" : "Datei fehlt", onclick: () => showOne(x) }, h("span", { className: "num" }, String(x.season.no)), h("span", { className: "name", "data-own": "" }, x.season.title || x.season.code), !x.there ? h("small", {}, "Datei fehlt") : n ? h("small", {}, `${n} offen`) : null, hides("grade") ? null : h("strong", { className: "num" }, x.grade ? String(x.grade.total) : "–")); tiles.set(x.id, b); return b; }));
    const li = h("li", { className: "season" }, pic, h("div", { className: "film" }, h("div", { className: "film-text" }, h("h3", {}, bar), h("p", { className: "soft brief" }, `${eps.length} Folgen, ${clock(secs)}`, open.length ? h("span", { className: "tag" }, `${open.length} mit offenen Stellen`) : null)),
      hides("grade") || !marks.length ? null : h("p", { className: "score", title: "Schwächste und beste Note" }, h("strong", {}, Math.min(...marks) === Math.max(...marks) ? String(marks[0]) : `${Math.min(...marks)}–${Math.max(...marks)}`)), h("span", { className: "arrow", "aria-hidden": "true" })), h("div", { className: "rest" }, next ? h("div", { className: "row" }, next) : null, grid));
    const wide = on => { li.classList.toggle("shut", !on); bar.setAttribute("aria-expanded", on); seasonOpen[on ? "add" : "delete"](key); if (!on) { for (const x of eps) seasonShown.delete(x.id); } draw(); };
    li.querySelector(".film").addEventListener("click", () => wide(li.classList.contains("shut")));
    li.dataset.season = key; li.dataset.words = ""; if (first.dataset.shelf) li.dataset.shelf = first.dataset.shelf;
    first.before(li); li.after(...eps.map(x => { const r = row.get(x.id); r.dataset.part = key; if (li.dataset.shelf) r.dataset.shelf = li.dataset.shelf; return r; })); wide(seasonOpen.has(key));
    const face = eps.find(x => x.there); if (face) new IntersectionObserver((es, o) => { if (es.some(e => e.isIntersecting)) { o.disconnect(); pictureOf(face.id).then(u => { pic.src = u; pic.hidden = false; }).catch(() => {}); } }, { rootMargin: "300px" }).observe(li);
  }
} let pastSeen = false;
// Mehrere Einträge auf einmal aus der Liste nehmen. Beim Auswählen setzt ein Klick irgendwo in die Zeile den Haken
let folding = false; const foldAll = () => { folding = true; for (const li of $("past").querySelectorAll("li:not(.shut) .arrow")) li.click(); folding = false; };
let picking = null;                          // Menge der gewählten Nummern, sonst null
const pickRows = () => [...$("past").querySelectorAll("li[data-id]")].filter(li => !li.hidden);
function drawPicks() {
  $("past").classList.toggle("picking", !!picking); $("past-picks").hidden = !picking; $("past-pick").setAttribute("aria-pressed", !!picking);
  for (const li of $("past").querySelectorAll("li[data-id]")) {
    let c = li.querySelector(".pick"); if (!picking) { c?.remove(); continue; }
    if (!c) { c = h("input", { type: "checkbox", className: "pick", "aria-label": `${li.dataset.title} auswählen` }); li.querySelector(".film").prepend(c); }
    c.checked = picking.has(li.dataset.id);
  }
  if (!picking) return;
  const rows = pickRows(); $("past-drop").disabled = !picking.size; $("past-drop").textContent = picking.size ? `Aus der Liste entfernen (${picking.size})` : "Aus der Liste entfernen";
  $("past-all").textContent = rows.length && rows.every(li => picking.has(li.dataset.id)) ? "Keinen auswählen" : "Alle auswählen";
}
function setPicking(on) {
  picking = on ? new Set() : null;
  if (on) foldAll();
  filterPast(); drawPicks();
}
async function forgetFilms(ids) {
  const r = await post("history_drop", { ids }); if (r.quiet) $("log").textContent = "";
  for (const id of ids) { pastOpen.delete(id); pastTab.delete(id); }
  await poll(); await drawPast(); return r.n;
}
$("past-pick").addEventListener("click", () => setPicking(!picking));
$("past-done").addEventListener("click", () => setPicking(false));
$("past-all").addEventListener("click", () => { const rows = pickRows(), all = rows.every(li => picking.has(li.dataset.id)); for (const li of rows) if (all) picking.delete(li.dataset.id); else picking.add(li.dataset.id); drawPicks(); });
$("past-drop").addEventListener("click", attempt(async () => {
  const ids = [...picking]; if (!confirm(ids.length === 1 ? "Einen Film aus der Liste entfernen? Die Dateien bleiben." : `${ids.length} Filme aus der Liste entfernen? Die Dateien bleiben.`)) return;
  setPicking(false); const n = await forgetFilms(ids); $("past-adopted").textContent = n === 1 ? "Ein Film entfernt." : `${n} Filme entfernt.`;
}));
$("past").addEventListener("click", e => {
  const li = picking && !folding && e.target.closest("li[data-id]"); if (!li) return;
  e.stopPropagation(); if (!e.target.matches(".pick")) e.preventDefault();
  const id = li.dataset.id; if (!picking.delete(id)) picking.add(id); setTimeout(drawPicks);
}, true);
const amount = items => { const e = items.filter(x => x.season).length, f = items.length - e; return [f || !e ? f === 1 ? "1 Film" : `${f} Filme` : "", e ? e === 1 ? "1 Folge" : `${e} Folgen` : ""].filter(Boolean).join(" und "); };
async function drawPast() {
  // Beim ersten Mal steht schon da, wo gleich die Filme stehen
  if (!pastSeen && !$("past").children.length) { $("past-empty").hidden = true; $("past").replaceChildren(...Array.from({ length: 4 }, () => h("li", { className: "ghost", "aria-hidden": "true", "data-words": "" }, h("i", {}), h("i", {})))); }
  let items;
  try { drawProof(await get("proof")); ({ items } = await get("history")); } catch (e) { for (const g of $("past").querySelectorAll(".ghost")) g.remove(); throw e; }
  const by = $("past-by").value, pts = x => x.grade?.total;
  if (by === "name") items.sort((a, b) => a.name.localeCompare(b.name, "de"));
  const waits = x => x.diag.filter(d => d.level !== "Gut zu wissen" && ["open", "later"].includes(d.state)).length;
  if (by === "todo") items.sort((a, b) => !waits(a) - !waits(b));
  // Nach Genre und Jahrzehnt gibt es Überschriften. Was noch nie nachgeschlagen wurde, holt der Knopf
  const shelf = x => by === "genre" ? x.card?.genres[0] || "Ohne Angabe" : (y => y ? `${Math.floor(y / 10) * 10}er` : "Ohne Jahr")(x.label[1] || x.card?.year);
  const empty = x => ["Ohne Angabe", "Ohne Jahr"].includes(shelf(x));
  if (by === "genre" || by === "decade") items.sort((a, b) => empty(a) - empty(b) || shelf(a).localeCompare(shelf(b), "de") || a.label[0].localeCompare(b.label[0], "de"));
  const lost = by === "genre" ? items.filter(x => !x.card && x.there) : [];
  $("past-look").hidden = !lost.length; $("past-look").onclick = attempt(async e => { const b = e.currentTarget; b.disabled = true; for (const [i, x] of lost.entries()) { $("past-text").textContent = `${i + 1} von ${lost.length}`; await get("film_card", { id: x.id }).catch(() => {}); } $("past-text").textContent = ""; b.disabled = false; await drawPast(); });
  if (by === "low" || by === "high") items.sort((a, b) => (pts(a) === undefined) - (pts(b) === undefined) || (by === "low" ? pts(a) - pts(b) : pts(b) - pts(a)) || 0);
  $("past-tools").hidden = $("past-view").hidden = items.length < 2; $("past-find").hidden = !items.length;
  $("past-empty").hidden = items.length > 0;
  const open = items.filter(x => x.there && waits(x)).length; $("past-sum").textContent = !items.length ? "" : `${amount(items)}${open ? `, bei ${open} wartet noch etwas auf dich` : ", nichts offen"}`;
  $("past").replaceChildren(...items.map(x => {
    if (x.cutter) return cutterCard(x);
    const day = new Date(x.time * 1000).toLocaleString(ENGLISH ? "en-GB" : "de-DE", { dateStyle: "medium", timeStyle: "short" });
    // Befunde auf der Spur: Ein Klick auf Marke oder Zeit spielt die Stelle im fertigen Film
    const spots = x.there ? x.diag.filter(d => d.level !== "Gut zu wissen").flatMap(d => (d.places || []).map(([a, b]) => ({ a, b: Math.max(b, a + 1), title: d.title }))) : [];
    const { box, play, home } = clipBox((t, which, ear) => get("history_clip", { id: x.id, t, which, ...ear, ...x.clip ? { n: Math.ceil(x.dur) + 1 } : {} }), [["dub", x.adj_name], ["orig", x.ref_name], ...(x.has_project ? [["other", "Andere Fassung"], ["pair", "Beide nebeneinander"]] : [])], (t, which) => get("spectrum", { id: x.id, t, which: which === "other" ? "dub" : which }),
      t => x.segs.find(s => s.a <= t && t < s.b)?.src === "en", t => { needle.hidden = t === null; needle.style.left = `${(t || 0) / x.dur * 100}%`; },
      !x.clip && x.there ? { ...x.has_project ? {} : { bare: true }, pin: (t, note) => keepPins([...x.pins, { t, note }]), seen: (t, end, now) => { if (!now && Date.now() - lastSeen < 15000) return; lastSeen = Date.now(); x.seen = t < end - 120 && t > 30 ? t : 0; drawGoOn(); post("seen", { id: x.id, t: x.seen }).catch(() => {}); }, shift: (t, ms) => { const f = fixes(); f.shifts = [...f.shifts.filter(k => Math.abs(k[0] - t) > 1), [t, ms]]; keep(f); }, place: (a, b) => { const f = fixes(); f.places.push([a, b]); keep(f); }, lines: t => get("history_lines", { id: x.id, t }), tell: async (t, note) => conf.keys.includes("report") ? openReport({ id: x.id, t, note }, note) : saveJson(await get("history_spot", { id: x.id, t, note }), "DubSplice-Stelle.json") } : null, x.dur);
    // Weiterschauen und eigene Lesezeichen: Das merkt sich DubSplice zum Film, auch nach dem Verschieben
    let lastSeen = 0;
    const goOn = h("button", { type: "button", hidden: true, onclick: () => play(x.seen, null, null, true) }), drawGoOn = () => { goOn.hidden = !x.seen; goOn.textContent = `Weiter ab ${clock(x.seen || 0)}`; };
    const pinBox = h("ul", { className: "pinned", "aria-label": "Lesezeichen", hidden: true });
    const keepPins = attempt(async xs => { x.pins = (await post("pins", { id: x.id, pins: xs })).pins; drawPins(); });
    const drawPins = () => {
      pinBox.hidden = !x.pins.length;
      pinBox.replaceChildren(...x.pins.map((p, i) => h("li", {}, h("button", { type: "button", onclick: () => play(p.t, null, null, true) }, clock(p.t)), h("span", { "data-own": "" }, p.note), h("button", { type: "button", className: "quiet", "aria-label": `Lesezeichen bei ${clock(p.t)} entfernen`, onclick: () => keepPins(x.pins.filter((_, k) => k !== i)) }, "×"))));
      const zone = pinBox.closest("li")?.querySelector(".scrub"); if (!zone) return;
      zone.querySelectorAll(".pinmark").forEach(e => e.remove()); zone.append(...x.pins.map(p => h("i", { className: "pinmark", style: `left:${p.t / x.dur * 100}%`, "aria-hidden": "true" })));
    };
    // Vorgemerkte Korrekturen: bleiben bis zum Einbauen im Browser, auch über ein Neuladen
    const key = "fix:" + x.id, fixes = () => JSON.parse(localStorage.getItem(key) || '{"places":[],"shifts":[]}'), keep = f => { if (f.places.length + f.shifts.length) localStorage.setItem(key, JSON.stringify(f)); else localStorage.removeItem(key); drawFixes(); };
    const fixBox = h("div", { className: "fixes", hidden: true });
    const drawFixes = () => {
      const f = fixes(), n = f.places.length + f.shifts.length; fixBox.hidden = !n; if (!n) return;
      const row = (text, a, drop) => h("li", {}, h("button", { type: "button", className: "quiet", onclick: () => play(a) }, clock(a)), h("span", {}, text), h("button", { type: "button", className: "quiet", onclick: () => { drop(); keep(f); } }, "Entfernen"));
      fixBox.replaceChildren(h("strong", {}, n === 1 ? "Eine Korrektur vorgemerkt" : `${n} Korrekturen vorgemerkt`), h("ul", {}, ...f.shifts.map((k, i) => row(`Ton der Szene ${Math.abs(k[1])} ms ${k[1] > 0 ? "später" : "früher"}`, k[0], () => f.shifts.splice(i, 1))), ...f.places.map((k, i) => row(`Originalton für ${(k[1] - k[0]).toFixed(1).replace(".", ",")} s`, k[0], () => f.places.splice(i, 1)))),
        h("div", { className: "row" }, h("button", { type: "button", className: "primary", onclick: attempt(async () => { const j = await post("history_fix", { id: x.id, ...f }); localStorage.removeItem(key); fixBox.hidden = true; await poll(); banner(`Eingereiht: ${j.name}. Der bisherige Film bleibt daneben stehen.`, true); scrollTo({ top: 0 }); }) }, "Zusammen einbauen"), h("span", { className: "soft" }, "Ohne neue Analyse, der bisherige Film bleibt.")));
    };
    const needle = h("i", { className: "needle", hidden: true, "aria-hidden": "true" });
    const whole = x.there && !x.clip, plan = whole && x.has_project;
    const go = (what, end = "") => async () => { await post("history_open", { id: x.id, what, english: ENGLISH }); return end; };
    // Zu tun: eine Zeile je Befund, das Wichtigste zuerst. Vorn die Aussage, dann die Zeiten, rechts der Stand. Ursache, Rat und Notiz klappen darunter auf
    const isOpen = d => d.level !== "Gut zu wissen" && (!d.id || ["open", "later"].includes(d.state)), rank = d => d.level === "Bitte handeln" ? 0 : d.places?.length ? 1 : 2;
    const spot = d => {
      const all = x.there ? d.places || [] : [], time = ([a]) => h("button", { type: "button", title: "Stelle abspielen", "data-t": a, onclick: e => play(a, e.currentTarget) }, clock(a)), few = all.slice(0, 4).map(time);
      const rest = all.length > 4 ? h("button", { type: "button", className: "quiet", onclick: e => { e.currentTarget.replaceWith(...all.slice(4).map(time)); } }, `${all.length - 4} weitere`) : null;
      const more = h("div", { className: "why", hidden: true }, h("dl", {}, ...[["Ursache", d.cause], ["Was tun", d.advice]].filter(k => k[1]).flatMap(([k, t]) => [h("dt", {}, k), h("dd", {}, t)])), noteBox(d, { id: x.id }));
      const tell = h("button", { type: "button", className: "quiet", "aria-expanded": "false", onclick: () => { more.hidden = !more.hidden; tell.setAttribute("aria-expanded", !more.hidden); } }, "Warum?"), even = d.title === PACED && x.has_project && x.there && !x.clip ? deed("Begradigen und neu anpassen", "Dauert so lange wie ein neuer Film. Der bessere von beiden bleibt.", [["Starten", work("even", { id: x.id }, async r => { await poll(); return r.text; })]]) : null, mend = x.has_project && x.there && d.places?.length && !x.clip && !conf.phone ? fixButton(x.project, d.places) : null;
      return h("li", { className: "task" + (d.level === "Bitte handeln" ? " must" : "") }, h("div", { className: "what" }, h("strong", {}, d.title), h("div", { className: "row" }, tell, mend), even),
        h("div", { className: "places" }, ...few, rest, !all.length && d.where ? h("span", { className: "soft" }, d.where) : null), stateBox(d, { id: x.id }, () => attempt(drawPast)()), more);
    };
    const todo = x.diag.filter(isOpen).sort((a, b) => rank(a) - rank(b)), done = x.diag.filter(d => d.level !== "Gut zu wissen" && !isOpen(d)), known = x.diag.filter(d => d.level === "Gut zu wissen");
    const wait = x.there ? todo.flatMap(d => (d.places || []).map(([a]) => ({ a, title: d.title, must: d.level === "Bitte handeln" }))) : [];
    const fold = (title, ds) => ds.length ? h("details", { className: "known-list" }, h("summary", {}, `${title} (${ds.length})`), h("ul", { className: "tasks" }, ...ds.map(spot))) : null;
    const must = todo.filter(d => d.level === "Bitte handeln"), rest = todo.filter(d => d.level !== "Bitte handeln"), list = (title, ds) => ds.length ? h("section", { className: "tasklist" }, h("h4", {}, title, h("span", { className: "count" }, String(ds.length))), h("ul", { className: "tasks" }, ...ds.map(spot))) : null;
    const all = todo.length + done.length, facts = x.diag.length ? h("div", {}, all ? h("div", { className: "progressline" }, h("progress", { max: all, value: done.length, "aria-label": "Erledigt" }), h("span", {}, todo.length ? `${done.length} von ${all} erledigt` : "Alles durchgesehen")) : null,
      h("p", { className: "soft" }, todo.length ? "Klick auf eine Zeit, dann läuft die Stelle direkt darunter. Passt sie, stell den Befund rechts auf „Erledigt“ oder „Kein Fehler“." : "Hier wartet nichts auf dich."),
      list("Zuerst ansehen", must), list("Zum Nachhören", rest), fold("Erledigt", done), fold("Gut zu wissen", known)) : x.hints?.length ? h("ul", { className: "notes" }, ...x.hints.map(t => h("li", {}, t))) : null;
    const memo = x.there ? h("textarea", { rows: 2, value: x.memo, placeholder: "Was willst du dir zu diesem Film merken?", "aria-label": "Notiz", onchange: attempt(async () => { await post("memo", { id: x.id, text: memo.value }); note.textContent = memo.value; note.hidden = !memo.value; }) }) : null;
    const note = h("p", { className: "memo", "data-own": "", hidden: !x.memo }, x.memo);
    // Fünf Rubriken: was auf dich wartet, was den Film besser macht, was hinausgeht, was ihn beschreibt, und die Datei selbst. Gezeichnet wird eine erst, wenn sie geöffnet wird
    const orig = x.segs.reduce((n, q) => n + (q.src === "en" ? q.b - q.a : 0), 0) / Math.max(1, x.dur);
    const page = (...xs) => { xs = xs.filter(Boolean); return xs.length ? h("div", {}, ...xs) : null; };
    // In „Einfach“ steht das Nacharbeiten gleich hier, in „Profi“ unter „Verbessern“
    const again = whole && x.editable ? h("div", { className: "row plain" }, h("button", { type: "button", className: "primary", onclick: attempt(async () => { await intoEditor(x.project); }) }, "Im Editor nacharbeiten"), h("span", { className: "soft" }, "Ohne neue Analyse. Dein Film bleibt liegen, das Ergebnis kommt daneben.")) : null;
    const parts = [["Zu tun", (facts || again) && (() => page(again, facts)), "tasks"],
      ["Verbessern", plan && (() => choices(x, play, orig > .08)), "tune", "pro"],
      ["Export", whole && (() => page(
        group("cut", "Für dein Schnittprogramm", plan ? deed("Paket fürs Tonstudio", "Bild, Originalton und jedes Stück der Synchronfassung einzeln, mit fertigem Projekt für DaVinci Resolve, Premiere Pro, Nuendo, Cubase, Shotcut, Reaper und Samplitude. In anderen Programmen legst du die gleich langen Dateien untereinander. Braucht einige Gigabyte.", [["Erstellen", work("studio", { id: x.id }, r => `${r.text} In Nuendo und Cubase kommt das Bild nicht von selbst mit: Hole es dort über „Datei“, „Importieren“, „Videodatei“ dazu.`)], ["Anderer Ordner", async (bar, said) => new Promise((ok, no) => browse("dir", "Wohin mit dem Paket?", x.folder, async p => { work("studio", { id: x.id, folder: p })(bar, said).then(t => { said.textContent = t; }, e => { said.textContent = e.message; }); ok(); }))]]) : null,
          whole && spots.length ? deed("Marker", "Alle offenen Stellen als Marken für Audacity, DaVinci Resolve oder LosslessCut, oder als Tabelle.", [[markerPick({ id: x.id })]]) : null),
        forPro(group("share", "Für andere", whole ? deed("Befunde als ZIP", "Zum Zeigen oder Nachfragen: alle Befunde mit kurzen Ausschnitten, ohne den ganzen Film.", [[handoff({ id: x.id }, x.has_project)]]) : null,
          plan ? deed("Vorher und nachher", "Kurzer Clip: dieselbe Stelle erst in der Quelle, dann im fertigen Film.", [["Erstellen", work("demo", { id: x.id })]]) : null,
          plan ? deed("Zuordnung", "Nur die Zeiten, für andere mit denselben zwei Fassungen. Ohne Namen, Ordner und Ton.", [["Speichern", async () => { saveJson(await get("history_times", { id: x.id }), "DubSplice-Zuordnung.json"); return "Gespeichert. Wer beide Fassungen hat, wählt sie unter „Neuer Film“ und lädt dort diese Datei."; }]]) : null,
          plan ? deed("Sammelbericht für Tester", "Ein Paket für den, der helfen soll: alle Befunde und Notizen zum Lesen, dazu das Projekt und Angaben zum Rechner. Ohne Namen, Ordner, Ton und Bild.", [["Erstellen", work("bundle", { id: x.id }, r => `${r.name} liegt neben dem Film.`)]]) : null,
          plan ? deed("Projekt zum Einschicken", "Wenn etwas nicht stimmt: der ganze Schnittplan mit deinen Antworten und Notizen. Ohne Ordner, Dateinamen, Titel und Sätze aus dem Film.", [["Speichern", async () => { saveJson(await get("history_times", { id: x.id, whole: 1 }), "DubSplice-Projekt-ohne-Namen.json"); return "Gespeichert. Diese Datei kannst du weitergeben."; }]]) : null)))), "share"],
      ["Berichte", (x.has_report || whole) && (() => page(
        group("file", "Ansehen", x.has_report ? deed("Bericht", "Alle Befunde, Hörproben und technischen Angaben.", [["Öffnen", go("report")]]) : null,
          plan ? deed("Schnittbericht", "Beide Fassungen im Vergleich: Szene für Szene mit Bild, was fehlt und was zusätzlich ist.", [["Erstellen", work("cuts", { id: x.id, texts: false, english: ENGLISH }, r => `${r.missing} Szenen fehlen, ${r.extra} sind zusätzlich. Der Bericht ist geöffnet.`)], ["Auch andere Schrift im Bild", work("cuts", { id: x.id, texts: true, english: ENGLISH }, r => `${r.missing} Szenen fehlen, ${r.extra} sind zusätzlich, ${r.texts} Stellen mit anderer Schrift. Der Bericht ist geöffnet.`)]]) : null),
        group("check", "Prüfen", whole && /\.mkv$/i.test(x.name) ? deed("Neu benoten", "Der Dub Doctor prüft den Film noch einmal, etwa eine halbe Minute lang.", [["Doctor fragen", async () => { openMode("compare"); scrollTo({ top: 0 }); doctor(x.path); }]]) : null,
          whole ? deed("Mit deinem Dub vergleichen", "Zeigt nur, wo DubSplice von deiner eigenen Fassung abweicht, und spielt beide nacheinander.", [["Dub wählen", async () => { browse("file", "Deinen eigenen Dub wählen", x.folder, async p => { openMode("compare"); $("vs-own").checked = true; await versusSet("a", p); await versusSet("b", x.path); pickPlace($("p-versus")); $("vs-go").click(); }); }]]) : null,
          plan ? proofDeed(x) : null, plan ? absentDeed(x) : null, plan ? diffDeed(x) : null,
          plan ? deed("Prüfsatz", "DubSplice rechnet diesen Film nach jeder Änderung am Programm nach.", [[proofButton(x.id)]]) : null))), "file", "pro"],
      ["Datei", () => page(group("file", "Wo sie liegt", h("li", { className: "deed" }, ico("folder"), h("div", {}, h("strong", { "data-own": "" }, x.name), h("small", { "data-own": "" }, x.folder), x.bytes ? h("small", {}, size(x.bytes)) : null),
          x.there ? h("div", { className: "row" }, h("button", { type: "button", onclick: attempt(go("folder")) }, "Im Ordner zeigen"), whole ? h("button", { type: "button", className: "quiet", onclick: () => browse("dir", "Wohin verschieben?", x.folder, async p => { await post("history_move", { id: x.id, folder: p }); await drawPast(); }) }, "Verschieben") : null) : null)),
        x.before ? group("sound", "Zwei Fassungen", deed("Bisherige Fassung ersetzen", "Diese Fassung bekommt den Namen der bisherigen. Die bisherige kommt samt Bericht in den Papierkorb. Höre vorher hinein.", [["Ersetzen", async () => { if (!confirm(`„${x.before}“ in den Papierkorb legen und durch diese Fassung ersetzen?`)) return ""; const r = await post("history_take", { id: x.id }); banner(`Ersetzt: ${r.name}`, true); await drawPast(); return ""; }]])) : null,
        memo ? h("section", { className: "group" }, h("h4", {}, ico("note"), "Notiz"), memo) : null,
        h("div", { className: "row leave" }, h("button", { type: "button", className: "quiet", onclick: attempt(async () => { await forgetFilms([x.id]); }) }, "Aus der Liste entfernen"), h("span", { className: "soft" }, "Die Datei selbst bleibt."))), "folder"]].filter(p => p[1]);
    const area = h("div", { className: "area", hidden: true }), 
      // Erst die Arbeit am Film, dann abgesetzt, was hinausgeht oder ihn beschreibt
      apart = parts.findIndex(p => ["Export", "Berichte", "Datei"].includes(p[0])),
      tabs = parts.map(([name, make, sign, pro], i) => h("button", { type: "button", className: [i && i === apart ? "apart" : "", pro || ""].join(" ").trim(), "aria-expanded": "false", onclick: () => open(i) }, ico(sign), h("span", {}, name), name === "Zu tun" && todo.length ? h("span", { className: "count" }, String(todo.length)) : null)), drawn = [];
    // Der geöffnete Bereich bleibt offen, auch wenn die Liste neu gezeichnet wird. Noch ein Klick schließt ihn
    const open = (i, stay) => {
      const shut = !stay && tabs[i].getAttribute("aria-expanded") === "true"; home(); drawn[i] ||= parts[i][1]();
      tabs.forEach((b, k) => b.setAttribute("aria-expanded", !shut && k === i)); area.hidden = shut; area.replaceChildren(...shut ? [] : [drawn[i]]);
      if (shut) pastTab.delete(x.id); else pastTab.set(x.id, parts[i][0]);
    };
    const walk = x.there ? tour(x.diag, t => get("history_clip", { id: x.id, t: Math.max(0, t), which: "dub", n: 6 }), (d, m) => post("issue", { id: x.id, issue: d.id, title: d.title, ...m }), () => attempt(drawPast)()) : null;
    const pic = h("img", { className: "poster", alt: "", hidden: true }), links = linkBox();
    pic.addEventListener("load", () => { pic.classList.toggle("wide", pic.naturalWidth > pic.naturalHeight); pic.hidden = false; });
    // Zugeklappt ist ein Film eine Zeile: Bild, Titel, Stand, Note
    const twin = items.some(y => y !== x && y.label.join() === x.label.join()), [name, year] = x.label;
    const bar = h("button", { type: "button", className: "toggle", "data-own": "", "aria-expanded": "false" }, twin ? x.name.replace(/\.(mkv|mp4)$/i, "") : name, !twin && year ? h("span", { className: "year" }, ` ${year}`) : null);
    // Links steht der Film, rechts die Datei, die daraus entstanden ist
    const about = h("div", { hidden: true }); let told = false;
    const made = h("div", { className: "about" }, h("dl", {}, ...[["Datei", x.name, 1], ["Bild aus", x.ref, 1], ["Ton aus", x.adj, 1], ["Laufzeit", clock(x.long)], ["Erstellt", day]].filter(r => r[1]).flatMap(([k, v, own]) => [h("dt", {}, k), h("dd", own ? { "data-own": "" } : {}, v)])));
    const tellAbout = async () => {
      if (told || !x.there || hides("facts")) return; told = true;
      const { card: c } = await get("film_card", { id: x.id }).catch(() => ({})); if (!c) return;
      const rows = [["Titel", c.title && c.title !== name ? c.title : ""], ["Genre", c.genres.join(", ")], ["Regie", c.director.join(", ")], ["Mit", c.cast.join(", ")], ["Freigabe", c.age ? `FSK ${c.age}` : ""], ["Filmreihe", c.series?.[1] || ""]].filter(k => k[1]);
      about.replaceChildren(h("dl", {}, ...rows.flatMap(([k, v]) => [h("dt", {}, k), h("dd", { "data-own": "" }, v)])), c.plot ? (e => pressable(e, "", () => { e.setAttribute("aria-expanded", e.classList.toggle("all")); }))(h("p", { className: "plot", "data-own": "", "aria-expanded": "false" }, c.plot)) : ""); about.hidden = false;
    };
    // Nur das, was im Original läuft, eine Stelle nach der anderen
    const kept = whole ? x.segs.filter(s => s.src === "en" && s.b - s.a >= 1) : [], hops = kept.map(s => h("button", { type: "button", "data-t": Math.min(x.dur, s.a + 1.5), "data-n": Math.ceil(s.b - s.a) + 3 }));
    const only = kept.length ? h("button", { type: "button", title: "Spielt nacheinander, was nicht synchronisiert ist, von langen Szenen den Anfang", onclick: () => play(+hops[0].dataset.t, hops[0], hops) }, kept.length === 1 ? "Stelle im Originalton" : `${kept.length} Stellen im Originalton`) : null;
    const badge = !x.there ? h("span", { className: "tag-off" }, "Datei fehlt") : todo.length ? h("span", { className: "tag" }, `${todo.length} zu tun`) : null;
    const first = walk?.firstChild, film = h("button", { type: "button", disabled: !x.there, onclick: x.clip ? () => play(0) : attempt(go("file")) }, x.clip ? "Hier ansehen" : "Film abspielen");
    (first || film).classList.add("primary");
    const li = h("li", {}, pic, h("div", { className: "film" }, h("div", { className: "film-text" }, h("h3", {}, bar), h("p", { className: "soft brief" }, `${clock(x.long)}, ${[...new Set([x.adj_name, x.ref_name])].join(" und ")}`, badge),
        h("div", { className: "facts" }, h("div", { className: "about" }, about), made, links),
        x.changed.length ? h("p", { className: "light gelb" }, `Seitdem verändert: ${x.changed.join(", ")}. Neu schreiben geht damit nicht, nur neu anpassen.`) : null,
        x.diag.length && !todo.length ? h("p", { className: "advice" }, h("strong", {}, "Fertig."), " Hier wartet nichts mehr auf dich.") : !(x.verdict || x.why) && x.light === "grün" ? null : h("p", { className: "advice " + x.light }, x.light === "grün" ? null : h("strong", {}, { gelb: "Bitte prüfen", rot: "Unsicher" }[x.light] || x.light), ` ${x.verdict || x.why}`), sinceBox(x), usedBox(x), proofBox(x), note, x.there ? null : h("p", { className: "soft" }, `Die Datei liegt nicht mehr in ${x.folder}.`),
        h("div", { className: "row deeds" }, first, film, x.there ? goOn : null, only, x.there && x.clip ? h("button", { type: "button", onclick: attempt(go("file")) }, "Im eigenen Player") : null)),
      hides("grade") ? null : x.grade ? h("p", { className: "score", title: "Note des Dub Doctors, höchstens 100" }, h("strong", {}, String(x.grade.total)), h("span", { className: "soft" }, " von 100"), sidesLine(x.grade)) : h("p", { className: "score-none" }, h("span", { className: "soft" }, "ohne Note")), h("span", { className: "arrow", "aria-hidden": "true" })),
      h("div", { className: "rest" }, walk, ...x.tips.map(t => tipBox(t, play)),
      h("div", {}, wait.length ? flagRow(wait, x.dur, play) : null, ...cutLane(x.segs, x.dur, x.ref_name, x.adj_name, [], whole && !x.gone.length ? () => levelsOf(x.path, 0) : null), pinBox, box, fixBox),
      h("div", { className: "tabs", role: "group", "aria-label": "Bereiche" }, ...tabs), area));
    const wide = on => { li.classList.toggle("shut", !on); pic.tabIndex = on ? 0 : -1; bar.setAttribute("aria-expanded", on); if (on) { pastOpen.add(x.id); tellAbout(); } else { pastOpen.delete(x.id); home(); } };
    li.querySelector(".film").addEventListener("click", e => { if (li.classList.contains("shut") || e.target.closest(".toggle, .arrow")) wide(li.classList.contains("shut")); });
    pressable(pic, "Anderes Plakat wählen", () => li.classList.contains("shut") ? wide(true) : pickPoster(x, pic));
    pic.title = "Anderes Plakat wählen";
    walk?.lastChild.addEventListener("at", e => { needle.hidden = e.detail === null; needle.style.left = `${(e.detail || 0) / x.dur * 100}%`; });
    li.querySelector(".cut").append(needle);
    if (x.there) seekable(li.querySelector(".cut"), li.querySelector(".cut + .ticks"), x.dur, x.segs, [x.adj_name, x.ref_name], spots, (t, on) => play(t, null, null, on && !x.clip), whole && x.name.match(/\.(mkv|mp4)$/i) ? t => get("history_still", { id: x.id, t }) : null, () => x.pins.map(p => ({ a: p.t, b: p.t, title: p.note || "Lesezeichen" })));
    drawPins(); drawGoOn();
    if (!pastSeen && x === items[0] && !x.season && localStorage.getItem("past") !== "wall") pastOpen.add(x.id);
    wide(pastOpen.has(x.id));
    const last = parts.findIndex(p => p[0] === (pastTab.get(x.id) || (todo.some(d => d.level === "Bitte handeln") ? "Zu tun" : "")));
    if (last >= 0) open(last, true);
    if (whole) new IntersectionObserver((es, o) => { if (es.some(e => e.isIntersecting)) { o.disconnect(); pictureOf(x.id).then(u => { pic.src = u; }).catch(() => {}).then(() => filmLinks(links, { id: x.id })); } }, { rootMargin: "300px" }).observe(li);
    drawFixes();
    if (wait.length) li.querySelector(".key").append(h("span", { className: "you" }, "Offene Stellen"));
    if (x.there) li.querySelector(".key").append(h("span", { className: "howto" }, "Klick in die Leiste spielt ab dort"));
    if (by === "genre" || by === "decade") li.dataset.shelf = shelf(x);
    li.dataset.id = x.id; li.dataset.title = twin ? x.name.replace(/\.(mkv|mp4)$/i, "") : name;
    li.dataset.words = [...x.card?.genres || [], x.name, x.adj, x.ref, x.memo, x.grade?.grade].join(" ").toLowerCase();
    return li;
  }));
  seasonCards(items, waits);
  let lastShelf = null; for (const li of [...$("past").children]) if (li.dataset.shelf && li.dataset.shelf !== lastShelf) { lastShelf = li.dataset.shelf; li.before(h("li", { className: "shelf", "data-words": "" }, h("h3", {}, lastShelf))); }
  pastSeen = true;
  $("past-pick").hidden = !items.length; if (picking) { for (const id of [...picking]) if (!items.some(x => x.id === id)) picking.delete(id); if (!items.length) picking = null; }
  drawPicks(); filterPast();
}
const TABS = [...document.querySelectorAll("[role=tab]")];
function openTab(t) {
  for (const x of TABS) { x.setAttribute("aria-selected", x === t); x.tabIndex = x === t ? 0 : -1; $(x.getAttribute("aria-controls")).hidden = x !== t; }
  drawUsual();
}
TABS.forEach((t, i) => {
  t.addEventListener("click", () => openTab(t));
  t.addEventListener("keydown", e => {
    const d = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[e.key];
    if (d) { e.preventDefault(); const n = TABS[(i + d + TABS.length) % TABS.length]; openTab(n); n.focus(); }
  });
});

// ---------------------------------------------------------------- Hineinziehen: Der Browser verrät nur den Namen, DubSplice sucht die Datei in den üblichen Ordnern
document.addEventListener("dragover", e => { if (e.dataTransfer?.types.includes("Files")) { e.preventDefault(); e.dataTransfer.dropEffect = "copy"; } });
const DISC = /\.(iso|img)$/i;
async function whereIs(f) {
  banner(`„${f.name}“ wird gesucht …`);
  const places = [...new Set([pick.en?.dir, pick.de?.dir, conf.last_dir, ...(await get("browse", { path: "" })).places.map(p => p.path)].filter(Boolean))];
  for (const path of places) {
    const hit = (await get("search", { path, q: f.name }).catch(() => ({ files: [] }))).files.find(x => x.name === f.name && x.size === f.size);
    if (hit) { banner(""); return hit.path; }
  }
  banner(`„${f.name}“ wurde nicht gefunden. Aus Sicherheitsgründen verrät der Browser nicht, wo die Datei liegt. Wähle sie bitte über den Dateidialog.`);
}
// Beide Dateien auf einmal: DubSplice schlägt vor, welche das Bild liefert, und sagt warum
async function dropBoth(fs) {
  if (fs.some(f => DISC.test(f.name))) return banner("Zieh Abbilder von DVDs bitte einzeln hinein, dort ist noch der Titel zu wählen.");
  const a = await whereIs(fs[0]), b = a && await whereIs(fs[1]);
  if (!b) return;
  const r = await get("roles", { a, b, adj: lang.de });
  pick.de = pick.de2 = null;
  await choose("en", r.en_path); await choose("de", r.de_path);
  $("roles").firstElementChild.textContent = r.why ? `Das Bild kommt von „${pick.en.name}“. ${r.why}` : "Welche Datei das bessere Bild hat, ist nicht zu erkennen. Bitte prüfe, ob die richtige oben steht.";
  $("roles").classList.toggle("ask", !r.why); $("roles").hidden = false;
}
$("swap").addEventListener("click", attempt(async () => { $("swap").disabled = true; try { await swap(); } finally { $("swap").disabled = false; } }));
document.addEventListener("drop", attempt(async e => {
  const fs = [...e.dataTransfer?.files || []], f = fs[0];
  if (!f) return;
  e.preventDefault();
  openMode("adapt");
  if (fs.length === 2) return dropBoth(fs);
  if (fs.length > 2) return banner("Zieh höchstens zwei Dateien zugleich hinein: die mit dem guten Bild und die mit dem gewünschten Ton.");
  const lane = e.target.closest?.(".lane")?.id.replace("lane-", ""), to = lane && (lane !== "de2" || pick.de) ? lane : !pick.en ? "en" : "de";
  const path = await whereIs(f), use = p => to === "de2" ? chooseSecond(p) : choose(to, p);
  if (path) return DISC.test(path) ? browse("file", "Titel der DVD wählen", path, use) : use(path);
}));
// Kurzhilfen: stehen unter der Einstellung und gelten auch für Vorleseprogramme
for (const [id, t] of Object.entries({
  speech_cuts: "Legt Schnitte dorthin, wo gerade niemand spricht.", dialog_check: "Vergleicht am Schluss, wann im Original und in der neuen Spur gesprochen wird.",
  video_match: "Vergleicht die Bilder beider Fassungen. Macht das Zuordnen deutlich sicherer.", sensitivity: "Tolerant nimmt mehr Unterschiede hin, etwa bei alten Filmen mit schwankender Geschwindigkeit.",
  loudness: "Gleicht nur die eingefügten Stücke an, nicht die ganze Spur.", match_sound: "Eingefügte Stücke bekommen Klangfarbe und Rauschen ihrer Umgebung.",
  air: "Für Bänder, auf denen oben nur noch Rauschen ist. Nur wo niemand spricht und beide Spuren dieselbe Musik und dieselben Geräusche haben.", clearer: "Hebt Sprachverständlichkeit und Höhen an, gemessen am Klang des Originals an denselben Stellen.", fix_hum: "Misst das Brummen an den leisesten Stellen und nimmt nur diese Töne heraus. Ohne deutliches Brummen geschieht nichts.", fix_clicks: "Nur einzelne Knackser, ohne die Spur zu entrauschen.", fix_balance: "Für Stereo-Aufnahmen, bei denen Stimmen zu weit links oder rechts sitzen. Wird gemessen und nur bei klarer Schieflage geändert.", declip: "Rekonstruiert Spitzen, die beim Aufnehmen abgeschnitten wurden.", de2_better: "Ersetzt Stellen ab 30 Sekunden, wenn die zweite Fassung dort deutlich besser klingt.",
  dynamics: "Macht Sätze lauter, die deutlich leiser sind als die übrigen.", restore: "Mindert Rauschen, Brummen und Knackser. Vorher anhören lohnt sich.",
  boost: "Ändert die Lautstärke der ganzen neuen Spur. Seltene Spitzen fängt ein Limiter ab.", trim: "Entfernt zum Beispiel Trailer vor dem Film. Es wird nichts neu kodiert.",
  channel_map: "Gilt nur für diesen Film.", media_files: "Damit zeigen Kodi, Jellyfin, Emby und Plex sofort den richtigen Titel und das richtige Bild. Plakate kommen von TMDB, wenn du sie eingeschaltet hast.", manifest: "Eine JSON-Datei mit Quellen, Einstellungen, jedem Stück der Spur und allen Änderungen. Ohne Ordnernamen.",
  checksum: "Damit lässt sich später prüfen, ob die Datei noch unverändert ist.", film_folder: "Legt im Zielordner einen Unterordner mit Titel und Jahr an.",
  container: "MP4 nimmt nicht alles auf, zum Beispiel keine Bild-Untertitel.", review: "Hält vor dem Schreiben an und zeigt Stellen, bei denen DubSplice unsicher ist.",
  follow_picture: "Gilt nur für diesen Film, und nur wo Ton und Bild klar Verschiedenes sagen. Hilft, wenn der Ton des Films selbst nicht zu seinem Bild passt. Sonst lieber im Editor je Stelle entscheiden.",
  no_cuts: "Gleicht nur Tempo und Beginn an, setzt nichts ein und ist etwa dreimal so schnell. Bei Videobändern liegt der Ton dafür bis zu einer Zehntelsekunde daneben. Fehlt irgendwo eine Szene, läuft er danach versetzt.", min_insert_s: "Dort läuft die Tonquelle weiter. 0 behält alle.",
  keep_better: "Liegt am Zielort schon eine Fassung aus denselben Dateien, benotet DubSplice beide und behält die bessere. Eigene Entscheidungen in der Kontrolle gehen vor.",
  grade: "Dauert etwa eine Minute. Die Note steht danach bei den fertigen Filmen.",
  keep_pitch: "Aus: Stimmen und Musik werden zusammen tiefer, richtig für Kino-Synchros. An: für Video-Synchros, die auf schnelleres PAL-Material gesprochen wurden, sonst klingen die Stimmen zu tief. Im Zweifel 30 Sekunden mit einer bekannten Stimme testen.", err_mode: "Nur bei TV-Aufnahmen.", whisper_model: "Größere Modelle hören genauer, brauchen aber deutlich länger und werden beim ersten Mal geladen.",
  subs_text: "Für übernommene Untertitel von DVD und Blu-ray. Die Texterkennung verliest sich selten.",
  video_path: "Sie muss genauso lang sein wie der Film.", dub_subs: "Mit Spracherkennung, dauert einige Minuten und enthält Hörfehler.", azimuth: "Für Bandaufnahmen: links und rechts werden zeitgleich.",
  maxshift_min: "So weit darf eine Szene in der anderen Fassung verschoben sein.", debug: "Hilft bei der Fehlersuche. Enthält Datei- und Ordnernamen.",
 shift_ms: "Verschiebt die ganze neue Tonspur. Positiv heißt später." })) {
  const e = $(id); e.setAttribute("aria-description", t); e.closest(".f").append(h("small", { "aria-hidden": "true" }, t));
}
// ---------------------------------------------------------------- Ganze Ordner und Medienserver
for (const b of document.querySelectorAll("[data-pick]")) b.addEventListener("click", () => browse("dir", "Ordner wählen", $(b.dataset.pick).value || conf.last_dir, p => { $(b.dataset.pick).value = p; if (b.dataset.pick === "home-out") $("home-out").dispatchEvent(new Event("change")); }));
$("pick-subs").addEventListener("click", () => browse("text", "Untertitel-Datei wählen", pick.en?.dir || conf.last_dir, p => { $("subs_file").value = p; }));
$("pick-video").addEventListener("click", () => browse("file", "Datei mit dem Bild wählen", pick.en?.dir || conf.last_dir, p => { $("video_path").value = p; summary(); }));
$("adj-add").addEventListener("click", () => browse("subs", "Untertitel-Datei wählen", adjSubs.findLast(x => x.path)?.path || pick.de?.dir || conf.last_dir, addAdjSubs));
$("adj-own").addEventListener("click", () => { adjSubs.push(...ownSubs().filter(x => !adjHas(x))); drawAdjSubs(); });
$("adj-near").addEventListener("click", async () => { for (const x of adjNear.filter(x => !adjSubs.some(y => y.path === x.path))) await addAdjSubs(x.path); });
const titlesSay = s => { $("titles-text").textContent = s.ready ? `Stand ${new Date(s.time * 1000).toLocaleDateString()}, ${s.mb} MB auf diesem Rechner.` : ""; };
$("titles-auto").addEventListener("change", attempt(() => post("titles", { what: "auto", on: $("titles-auto").checked }).then(() => { autoName.key = null; })));
$("titles-poster").addEventListener("change", attempt(async () => { await post("titles", { what: "poster", on: $("titles-poster").checked }); pictures.clear(); await drawPast(); }));
$("titles-imdb").addEventListener("change", attempt(async () => {
  const s = await post("titles", { what: "imdb", on: $("titles-imdb").checked }).catch(e => { $("titles-imdb").checked = false; throw e; });
  titlesSay(s);
  if (s.started) await titlesFollow();
}));
async function titlesFollow() {
  $("titles-bar").hidden = false;
  try { const r = await follow($("titles-bar"), $("titles-text")); conf = await get("config"); titlesSay(conf.titles); $("titles-text").prepend(r.text + " "); }
  catch (e) { $("titles-imdb").checked = false; await post("titles", { what: "imdb", on: false }); $("titles-text").textContent = e.message; }
  finally { $("titles-bar").hidden = true; }
}
$("gentle").addEventListener("change", () => post("gentle", { on: $("gentle").checked }).catch(() => {}));
const settingsNow = () => ({ ...profileNow(), subs_mode: $("subs_mode").value === "auto" ? "auto" : "none", ref_lang: lang.en, adj_lang: lang.de });
$("fo-go").addEventListener("click", async () => {
  $("fo-error").textContent = ""; $("fo-result").replaceChildren(); $("fo-text").textContent = "Startet …";
  $("fo-go").disabled = true; $("fo-busy").hidden = $("fo-stop").hidden = false;
  try { drawPairs(await side("pairs", { ref: $("fo-ref").value, adj: $("fo-adj").value }, $("fo-bar"), $("fo-text"))); }
  catch (e) { $("fo-error").textContent = e.message; }
  $("fo-go").disabled = false; $("fo-busy").hidden = $("fo-stop").hidden = true;
});
$("fo-stop").addEventListener("click", attempt(() => post("side_stop")));
function drawPairs(r) {
  const boxes = r.pairs.map(p => h("input", { type: "checkbox", checked: p.sure }));
  $("fo-result").replaceChildren(
    r.pairs.length ? h("ul", { className: "pairs" }, ...r.pairs.map((p, i) => h("li", {}, h("label", {}, boxes[i], h("span", {}, p.ref_name, h("span", { className: "soft" }, `Ton aus ${p.adj_name}${p.sure ? "" : ", am Ton nicht sicher bestätigt"}`))))))
      : h("p", {}, "Keine zusammengehörigen Filme gefunden."),
    r.left.length ? h("p", { className: "soft" }, `Ohne Gegenstück: ${r.left.join(", ")}`) : "",
    r.pairs.length ? h("div", { className: "row" }, h("button", { type: "button", className: "primary", onclick: async () => {
      $("fo-error").textContent = "";
      try {
        const a = await post("pairs_add", { pairs: r.pairs.filter((_, i) => boxes[i].checked), out: $("fo-out").value, settings: settingsNow() });
        $("fo-result").replaceChildren(h("p", {}, a.added === 1 ? "Ein Film wurde eingereiht." : `${a.added} Filme wurden eingereiht.`), ...a.errors.map(t => h("p", { className: "error" }, t)));
        await poll();
      } catch (e) { $("fo-error").textContent = e.message; }
    } }, "Ausgewählte einreihen")) : "");
}
// Ganze Staffel: ein eigener Einstieg auf der ersten Seite. Am Ton zuordnen, ansehen, auslesen und einreihen
const startWith = id => { for (const x of ["new", "season", "folders"]) $(x).hidden = x !== id; };
const startAt = (id, first) => { startWith(id); scrollTo({ top: 0 }); $(first).focus(); };
$("season-open").addEventListener("click", () => startAt("season", "se-ref"));
$("folders-open").addEventListener("click", () => startAt("folders", "fo-ref"));
for (const id of ["season", "folders"]) $(id).querySelector(".start-back").addEventListener("click", () => { startWith("new"); $(id + "-open").focus(); });
$("se-names").checked = localStorage.getItem("seasonnames") === "1"; $("se-names").addEventListener("change", () => { localStorage.setItem("seasonnames", $("se-names").checked ? "1" : ""); $("se-result").replaceChildren(); });
$("se-add").addEventListener("click", () => { $("se-more").hidden = false; $("se-add").hidden = true; $("se-ref2").focus(); });
$("se-stop").addEventListener("click", attempt(() => post("side_stop")));
const season = (what, extra = {}) => seasonRun(() => side("season", { what, folder: $("se-adj").value, refs: [$("se-ref").value, $("se-ref2").value], out: $("se-out").value, names: $("se-names").checked, settings: settingsNow(), ...extra }, $("se-bar"), $("se-text")));
async function seasonRun(work) {
  $("se-error").textContent = ""; $("se-text").textContent = "Startet …"; $("se-go").disabled = true; $("se-busy").hidden = $("se-stop").hidden = false;
  try { return await work(); }
  catch (e) { $("se-error").textContent = e.message; return null; }
  finally { $("se-go").disabled = false; $("se-busy").hidden = $("se-stop").hidden = true; }
}
const seasonDone = async d => { $("se-result").replaceChildren(h("p", {}, d.n === 1 ? "Eine Folge wurde eingereiht." : `${d.n} Folgen wurden eingereiht.`, d.stopped ? " Den Rest hast du abgebrochen." : "", " ", h("button", { type: "button", className: "quiet", onclick: () => openMode("jobs") }, "Zu den Aufträgen")), ...d.bad.map(t => h("p", { className: "error" }, t))); await poll(); };
$("se-go").addEventListener("click", async () => {
  const box = $("se-result"); box.replaceChildren(); const r = await season("plan"); if (!r) return;
  if (r.swapped) { $("se-ref").value = r.refs[0]; $("se-adj").value = r.folder; $("se-ref2").value = ""; r.notes.unshift("Die beiden Ordner waren vertauscht, DubSplice hat sie umgedreht."); }
  const on = r.rows.map(x => h("input", { type: "checkbox", checked: x.sure && !x.done, onchange: () => count() })), go = h("button", { type: "button", className: "primary" }), count = () => { const n = on.filter(c => c.checked).length; go.disabled = !n; go.textContent = n === 1 ? "Eine Folge anpassen" : `${n} Folgen anpassen`; };
  go.addEventListener("click", async () => {
    const d = await season("read", { codes: r.rows.filter((_, i) => on[i].checked).map(x => x.code) }); if (!d) return;
    await seasonDone(d);
  });
  count();
  box.replaceChildren(r.rows.length ? h("ul", { className: "pairs" }, ...r.rows.map((x, i) => h("li", {}, h("label", {}, on[i], h("span", {}, h("strong", { "data-own": "" }, x.code), h("span", { "data-own": "" }, x.ref_name), h("span", { className: "soft" }, `Ton aus ${x.name}`), x.name_new ? h("span", { className: "soft more" }, "wird ", h("span", { "data-own": "" }, x.name_new)) : "", x.done ? h("span", { className: "soft more" }, `Gibt es schon fertig: ${x.done}`) : "", x.warn ? h("span", { className: "soft more" }, x.warn) : ""))))) : h("p", {}, "Keine Folge passt zu einer anderen."),
    r.missing.length ? h("p", { className: "soft" }, `Ohne Ton geblieben: ${r.missing.join(", ")}`) : "", r.left.length ? h("p", { className: "soft" }, `Ohne Gegenstück: ${r.left.join(", ")}`) : "", ...r.notes.map(t => h("p", { className: "soft" }, t)),
    r.rows.length ? h("div", { className: "row" }, go) : "");
});
$("fo-watch").addEventListener("change", async e => {
  $("fo-error").textContent = "";
  try { await post("watch", { on: e.target.checked, ref: $("fo-ref").value, adj: $("fo-adj").value, out: $("fo-out").value, settings: settingsNow() }); }
  catch (x) { e.target.checked = false; $("fo-error").textContent = x.message; }
});
// Medienserver, Handy und eigene Adresse: drei Zeilen, ein Ablauf
const TELL = { sv: () => $("sv-kind").value, nt: () => "ntfy", wh: () => "webhook" };
function drawServer(p) {
  const s = conf.servers.find(x => x.kind === TELL[p]());
  $(p + "-url").value = s ? s.url : ""; $(p + "-token").value = ""; $(p + "-token").placeholder = s ? "gespeichert" : "";
  $(p + "-drop").hidden = !s; $(p + "-text").textContent = "";
}
function drawServers() {
  const m = conf.servers.find(x => ["jellyfin", "emby", "plex"].includes(x.kind));
  if (m) $("sv-kind").value = m.kind;
  Object.keys(TELL).forEach(drawServer);
}
async function saveServer(p, url) {
  const say = t => { $(p + "-text").textContent = t; };
  say("Wird geprüft …");
  try { conf.servers = (await post("server", { kind: TELL[p](), url, token: $(p + "-token").value })).servers; drawServer(p); say(!url ? "Gelöscht." : p === "nt" ? "Gespeichert. Auf dem Handy sollte jetzt eine Testmeldung stehen." : "Verbindung klappt, gespeichert."); }
  catch (e) { say(e.message); }
}
$("sv-kind").addEventListener("change", () => drawServer("sv"));
for (const p of Object.keys(TELL)) {
  $(p + "-save").addEventListener("click", () => { if ($(p + "-url").value.trim()) saveServer(p, $(p + "-url").value); else $(p + "-text").textContent = "Gib zuerst die Adresse ein."; });
  $(p + "-drop").addEventListener("click", () => saveServer(p, ""));
}
// Sind beide Dienste eingetragen, übersetzt der gewählte
function drawTranslator() {
  const box = $("translate-with"), names = { deepl: "DeepL", deepseek: "DeepSeek" }, both = conf.keys.includes("deepl") && conf.keys.includes("deepseek"); box.hidden = !both; if (!both) return;
  const other = conf.translates === "deepl" ? "deepseek" : "deepl";
  box.replaceChildren(h("span", { className: "soft" }, `Zurzeit übersetzt ${names[conf.translates]}.`), h("button", { type: "button", className: "quiet", onclick: attempt(async () => { conf.translates = (await post("translate_with", { kind: other })).translates; drawTranslator(); }) }, `Zu ${names[other]} wechseln`));
}
const cacheSize = attempt(async () => { $("cache-size").textContent = `Belegt: ${size((await get("cache")).bytes)}`; });
for (const k of ["deepl", "deepseek", "tmdb", "report"]) {
  const said = $("said-" + k), test = async () => {
    said.textContent = "Wird geprüft …"; $("test-" + k).disabled = true;
    try { const r = await post("key_test", { kind: k }); said.textContent = r.text; said.className = r.ok ? "soft" : "error"; }
    catch (e) { said.textContent = e.message; said.className = "error"; }
    $("test-" + k).disabled = false;
  };
  $("test-" + k).addEventListener("click", test);
  const field = $("key-" + k), keep = value => attempt(async () => {
    { const r = await post("key", { kind: k, value: value() }); conf.keys = r.keys; conf.translates = r.translates; } drawKeys(); said.className = "soft";
    if (conf.keys.includes(k)) await test(); else said.textContent = "Gelöscht.";
  })();
  field.addEventListener("input", () => { $("save-" + k).disabled = !field.value.trim(); });
  field.addEventListener("keydown", e => { if (e.key === "Enter" && field.value.trim()) { e.preventDefault(); keep(() => field.value); } });
  $("save-" + k).addEventListener("click", () => keep(() => field.value));
  $("drop-" + k).addEventListener("click", () => keep(() => ""));
}
function drawKeys() { drawTranslator(); $("report-open").hidden = $("wish-row").hidden = !conf.keys.includes("report"); for (const k of ["deepl", "deepseek", "tmdb", "report"]) { $("key-" + k).value = ""; $("key-" + k).placeholder = conf.keys.includes(k) ? "Gespeichert" : "Noch nicht hinterlegt"; $("save-" + k).disabled = true; $("test-" + k).hidden = $("drop-" + k).hidden = !conf.keys.includes(k); } }
$("cache-clear").addEventListener("click", attempt(async () => { await post("cache_clear"); cacheSize(); }));
$("pause").addEventListener("click", attempt(async e => { await post("pause", { on: e.currentTarget.getAttribute("aria-pressed") !== "true" }); await poll(); }));

// ---------------------------------------------------------------- Programm
const tellProgram = (...t) => $("program-text").replaceChildren(...t.map(x => x instanceof Node ? x : h("p", {}, x)));
// Neuigkeiten liegen in beiden Sprachen vor und werden nicht übersetzt
const newsList = xs => xs.flatMap(x => (ENGLISH && x.en.length ? x.en : x.de).map(t => h("li", {}, t)));
async function installUpdate() {
  const bar = h("progress", { max: 1, value: 0, ariaLabel: "Fortschritt" }), text = h("p", { role: "status" }, "Startet …"), stop = h("button", { type: "button", onclick: attempt(() => post("side_stop", {})) }, "Abbrechen");
  tellProgram(text, bar, stop);
  try { await side("update_load", {}, bar, text); } catch (e) { return tellProgram(e.message); }
  tellProgram("Die neue Version ist geladen und geprüft.", h("div", { className: "row" }, h("button", { type: "button", className: "primary", onclick: attempt(async () => {
    await post("update_restart", {}); stopped = true;
    document.querySelector("main").replaceChildren(h("p", { id: "banner", className: "calm" }, "DubSplice wird ausgetauscht und öffnet sich gleich in einem neuen Tab. Diesen kannst du schließen."));
    document.querySelectorAll(".top nav, .look").forEach(n => { n.hidden = true; }); $("live").hidden = true;
  }) }, "Neu starten"), h("span", { className: "soft" }, "Dauert etwa eine Minute. Einstellungen, Verlauf und Modelle bleiben.")));
}
const TOPICS = [["cut", "Bild und Schnitt"], ["sound", "Ton"], ["player", "Player"], ["collection", "Filme und Sammlung"], ["look", "Oberfläche"], ["settings", "Einstellungen"], ["program", "Programm"]];
// Je Ausgabe nach Rubriken: links die Rubrik, rechts, was dort neu ist
function newsTopics(x) {
  const t = ENGLISH && x.en.length ? x.en : x.de, of = i => TOPICS.some(k => k[0] === x.in?.[i]) ? x.in[i] : "program";
  return h("dl", {}, ...TOPICS.flatMap(([k, name]) => { const own = t.filter((_, i) => of(i) === k); return own.length ? [h("dt", {}, name), h("dd", {}, h("ul", { "data-own": "" }, ...own.map(s => h("li", {}, s))))] : []; }));
}
function showNews(xs) {
  $("whatsnew-body").replaceChildren(...xs.flatMap(x => [
    h("h3", {}, new Date(x.time * 1000).toLocaleDateString(ENGLISH ? "en-GB" : "de-DE", { dateStyle: "long" })), newsTopics(x)]));
  $("whatsnew").showModal(); $("whatsnew-body").scrollTop = 0;
}
const newsSeen = async () => { $("fresh").hidden = true; await post("news_seen", {}); };
$("news").addEventListener("click", () => showNews(conf.news.all)); $("ver").addEventListener("click", () => $("news").click());
$("fresh-show").addEventListener("click", attempt(async () => { showNews(conf.news.new); await newsSeen(); }));
$("fresh-ok").addEventListener("click", attempt(newsSeen));
$("whatsnew-close").addEventListener("click", () => $("whatsnew").close());
$("whatsnew").addEventListener("click", e => { if (e.target === e.currentTarget) e.currentTarget.close(); });
for (const [id, fn] of [["update", async () => {
  const u = await get("update");
  if (!u.new) return tellProgram("Du hast die neueste Fassung.");
  tellProgram(h("h3", {}, "Es gibt eine neue Fassung"), h("div", { className: "news" }, ...u.news.map(newsTopics)),
    u.packaged ? h("div", { className: "row" }, h("button", { type: "button", className: "primary", onclick: installUpdate }, "Jetzt einspielen"), h("span", { className: "soft" }, `rund ${u.mb} MB, Prüfsumme wird verglichen`)) :
      h("p", {}, "Du benutzt den Quelltext. Hol dir den neuen Stand mit „git pull“ oder als ZIP: ", h("a", { href: "https://github.com/Mrhexan/DubSplice", target: "_blank", rel: "noopener" }, "Zur Projektseite")));
}], ["selftest", async () => {
  $("st-text").textContent = "Startet …"; $("st-busy").hidden = false;
  try { const r = await side("selftest", {}, $("st-bar"), $("st-text")); tellProgram(h("strong", {}, r.ok ? "Selbsttest bestanden, alles funktioniert." : "Selbsttest nicht bestanden. Speichere bitte einen Fehlerbericht."), ...r.lines); }
  finally { $("st-busy").hidden = true; }
}], ["bugreport", async () => {
  await saveReport();
  tellProgram(h("p", {}, "Gespeichert, in der Regel im Ordner Downloads. Anhängen kannst du ihn unter ", h("a", { href: "https://github.com/Mrhexan/DubSplice/issues", target: "_blank", rel: "noopener" }, "Fehler melden"), "."));
}]]) $(id).addEventListener("click", async e => {
  const b = e.currentTarget; b.disabled = true; tellProgram();
  try { await fn(); } catch (x) { tellProgram(h("p", { className: "error" }, x.message)); }
  b.disabled = false;
});

// ---------------------------------------------------------------- Filmbestand
// Neue Filme, bei denen auch die beste Tonspur schwach ist
function drawWeak(r) {
  $("sk-weak").hidden = !r.weak.length;
  $("sk-weak").replaceChildren(h("h3", {}, "Neu, mit auffälligem Ton"), h("ul", { className: "notes" }, ...r.weak.map(x => h("li", {}, h("strong", { "data-own": "" }, x.name), ` ${x.points} von 100. `, x.why, " ",
    h("button", { type: "button", className: "quiet", onclick: () => { openMode("compare"); doctor(x.path); } }, "Dub Doctor"), " ", h("button", { type: "button", className: "quiet", onclick: attempt(async () => drawWeak(await post("newcomers", { drop: x.path }))) }, "Erledigt")))));
}
async function drawPlaces() {
  get("newcomers").then(drawWeak).catch(() => {});
  const { places } = await get("stock");
  $("sk-places").replaceChildren(...places.map(p => h("li", {}, h("span", {}, p.path, h("span", { className: "soft" }, ` ${p.films === 1 ? "1 Film" : p.films + " Filme"}${p.here ? "" : ", nicht angeschlossen"}`)),
    h("button", { type: "button", title: "Aus dem Bestand nehmen, die Dateien bleiben", onclick: attempt(async () => { await post("stock_forget", { folder: p.path }); await drawPlaces(); }) }, "Vergessen"))));
  $("sk-read").textContent = places.length && !$("sk-folder").value ? "Alle auffrischen" : "Einlesen";
  const none = !places.length;
  for (const b of document.querySelectorAll("#sk-pairs, #sk-news, #sk-versions, #sk-wish, #sk-advice button")) b.disabled = none || !$("sk-busy").hidden;
  for (const e of document.querySelectorAll(".need-stock")) e.hidden = !none;
  if (!$("sk-lang").options.length) $("sk-lang").replaceChildren(...conf.langs.map(([c, n]) => h("option", { value: c, selected: c === lang.de }, n)));
}
// Auswertungen: je Frage eine Zeile, das Ergebnis steht darunter
const ADVICE = [["Was fehlt", ["missing", "Filme ohne Ton in deiner Sprache", "Die Sprache wählst du unter „Passende Fassungen“."], ["series", "Serien", "Fehlende und schwache Folgen."], ["sagas", "Filmreihen", "Fehlende Teile."]],
  ["Was sich lohnt", ["again", "Neu rechnen", "Filme, bei denen sich ein neuer Lauf lohnt."], ["second", "Zweite Fassung", "Für fertige Filme, in denen noch Originalton läuft."], ["recut", "Neuer Bildschnitt", "Wenn sonst viel im Originalton bliebe."]],
  ["Zustand", ["check", "Dateischäden", "Prüft die fertigen Filme."], ["patterns", "Muster", "Was sich über alle Filme wiederholt."]]];
$("sk-advice").append(...ADVICE.map(([name, ...rows]) => h("section", {}, h("h3", {}, name), h("ul", {}, ...rows.map(([kind, t, text]) => h("li", {}, h("div", {}, h("strong", {}, t), h("small", {}, text)), h("button", { type: "button", onclick: e => { const li = e.currentTarget.closest("li"); stock("advice", stockLines, false, { kind }); li.append($("sk-run")); } }, "Zeigen")))))));
const stockLines = r => {
  const hide = x => r.kind === "missing" && x.path ? h("span", { className: "row" }, ...[["done", "Erledigt"], ["no", "Will ich nicht"]].map(([s, t]) => h("button", { type: "button", className: "quiet", onclick: attempt(async e => { const li = e.currentTarget.closest("li"); await post("stock_hide", { path: x.path, state: s }); li.remove(); }) }, t))) : null;
  $("sk-result").replaceChildren(r.kind === "missing" && r.lines.some(x => x.path) ? h("p", {}, `${r.lines.length} Filme. Ausgeblendetes findest du über die Suche unten wieder.`) : "",
    h("ul", { className: "lines" }, ...r.lines.map(x => h("li", {}, x.text, x.path && r.kind === "missing" ? h("div", { className: "soft" }, x.path) : null, hide(x)))));
};
const STOCK_AT = { pairs: "pairs", news: "pairs", versions: "pairs", advice: "advice" };
const stockAt = id => { if ($("sk-run").parentElement !== $(id)) { $("sk-result").replaceChildren(); $("sk-all").hidden = true; if (id === "stock") $("sk-weak").after($("sk-run")); else $(id).append($("sk-run")); } };      // Fortschritt und Ergebnis stehen dort, wo gedrückt wurde
stockAt("stock");
async function stock(what, done, running, extra = {}) {
  stockAt(STOCK_AT[what] || "stock"); $("sk-result").replaceChildren();
  $("sk-error").textContent = ""; $("sk-text").textContent = "Startet …"; for (const b of document.querySelectorAll("#sk-read, #sk-pairs, #sk-news, #sk-versions, #sk-advice button")) b.disabled = true; $("sk-all").hidden = true; $("sk-busy").hidden = $("sk-stop").hidden = false;
  try { done(await (running ? follow($("sk-bar"), $("sk-text")) : side("stock", { what, folder: $("sk-folder").value, lang: $("sk-lang").value, eye: $("sk-eye").checked, ...extra }, $("sk-bar"), $("sk-text")))); }
  catch (e) { $("sk-error").textContent = e.message; }
  $("sk-read").disabled = false; $("sk-busy").hidden = $("sk-stop").hidden = true;
  await drawPlaces().catch(() => {});
}
$("sk-folder").addEventListener("input", () => { $("sk-read").textContent = "Einlesen"; });
$("sk-stop").addEventListener("click", attempt(() => post("side_stop")));
const stockRead = r => {
  $("sk-folder").value = "";
  $("sk-result").replaceChildren(h("p", {}, r.text), r.bad.length ? h("details", {}, h("summary", {}, "Hinweise"), h("ul", { className: "lines" }, ...r.bad.map(t => h("li", {}, t)))) : "");
};
// ---- Dateinamen eines Ordners aufräumen: Vorschläge ansehen, ankreuzen, umbenennen, alles zurücknehmen
$("ti-stop").addEventListener("click", attempt(() => post("side_stop")));
// Eigener Aufbau: Felder zum Anklicken, darunter ein Beispiel
const TIDY_FIELDS = { title: ["Titel", "Der Titel"], original: ["Originaltitel", "The Title"], year: ["Jahr", "1989"], edition: ["Schnittfassung", "Uncut"], language: ["Sprache", "GERMAN"], resolution: ["Auflösung", "1080p"], source: ["Quelle", "BluRay"], audio: ["Ton", "DD5.1"], codec: ["Codec", "H.264"], minutes: ["Laufzeit", "96min"], group: ["Gruppenname", "GRP"] };
const tidyParts = () => [...document.querySelectorAll("input[name=ti-part]:checked")].map(b => b.value);
function tidyForm() {
  const t = $("ti-form").value.trim();
  for (const b of document.querySelectorAll("#ti-parts input, #ti-dots")) b.disabled = !!t;
  // So sähe ein Name damit aus
  const on = tidyParts(), dot = $("ti-dots").checked, marks = ["edition", "language", "resolution", "source", "audio", "codec"].filter(k => on.includes(k)).map(k => TIDY_FIELDS[k][1]);
  $("ti-own").hidden = !t; $("ti-sample").hidden = !!t; $("ti-sample").replaceChildren("Beispiel: ", h("strong", { "data-own": "" }, [TIDY_FIELDS.title[1].replace(" ", dot ? "." : " "), dot ? "1989" : "(1989)", ...marks].join(dot ? "." : " ") + (on.includes("group") ? "-GRP" : "") + ".mkv"));
  $("ti-form-out").replaceChildren(...t ? ["Beispiel: ", h("span", { "data-own": "" }, t.replace(/{(\w+)}/g, (m, k) => TIDY_FIELDS[k]?.[1] ?? m) + ".mkv")] : ["Leer: die übliche Form. Felder ohne Angabe fallen samt Klammern weg."]);
}
$("ti-fields").append(...Object.entries(TIDY_FIELDS).map(([k, [n]]) => h("button", { type: "button", className: "quiet", onclick: () => { const e = $("ti-form"); e.setRangeText(`{${k}}`, e.selectionStart, e.selectionEnd, "end"); e.focus(); tidyForm(); } }, n)));
$("ti-form").addEventListener("input", tidyForm);
try { const old = JSON.parse(localStorage.getItem("tidy")); if (old) { for (const b of document.querySelectorAll("input[name=ti-part]")) b.checked = old.parts.includes(b.value); $("ti-dots").checked = old.dots; $("ti-seasons").checked = !!old.seasons; } } catch { /* nichts gemerkt */ }
for (const b of document.querySelectorAll("#ti-parts input, #ti-dots, #ti-seasons")) b.addEventListener("change", () => { localStorage.setItem("tidy", JSON.stringify({ parts: tidyParts(), dots: $("ti-dots").checked, seasons: $("ti-seasons").checked })); tidyForm(); });
$("ti-go").addEventListener("click", async () => {
  const box = $("ti-result"), busy = on => { $("ti-busy").hidden = $("ti-stop").hidden = !on; $("ti-go").disabled = on; };
  $("ti-error").textContent = ""; $("ti-text").textContent = "Startet …"; box.replaceChildren(); busy(true);
  try {
    const r = await side("tidy", { folder: $("ti-folder").value, parts: tidyParts(), dots: $("ti-dots").checked, seasons: $("ti-seasons").checked, online: $("ti-net").checked, listen: $("ti-listen").checked, template: $("ti-form").value.trim() }, $("ti-bar"), $("ti-text"));
    tidyList(r.files);
  } catch (e) { $("ti-error").textContent = e.message; }
  busy(false);
});
function tidyList(files) {
  const box = $("ti-result"), good = files.filter(x => x.new), rest = files.filter(x => !x.new);
  const rows = good.map(x => ({ x, on: h("input", { type: "checkbox", checked: !x.why, "aria-label": `Umbenennen: ${x.old}`, onchange: () => count() }), name: h("input", { type: "text", value: x.new, spellcheck: false, "aria-label": `Neuer Name für ${x.old}` }) }));
  const go = h("button", { type: "button", className: "primary" }), said = h("p", { role: "status" });
  const count = () => { const n = rows.filter(r => r.on.checked).length; go.textContent = n === 1 ? "Eine Datei umbenennen" : `${n} Dateien umbenennen`; go.disabled = !n; };
  const all = on => { for (const r of rows) r.on.checked = on && !r.x.why; count(); };
  go.addEventListener("click", async () => {
    go.disabled = true;
    try {
      const r = await post("tidy_do", { files: rows.filter(r => r.on.checked).map(r => ({ path: r.x.path, new: r.name.value })) });
      const back = h("button", { type: "button", onclick: async () => {
        back.disabled = true;
        try { const u = await post("tidy_do", { undo: r.batch }); box.replaceChildren(h("p", { role: "status" }, `${u.done} Datei(en) heißen wieder wie vorher.`), failed(u.failed)); }
        catch (e) { $("ti-error").textContent = e.message; back.disabled = false; }
      } }, "Alles rückgängig machen");
      box.replaceChildren(h("p", { role: "status" }, `${r.done.length} Datei(en) umbenannt.`), failed(r.failed), r.done.length ? h("div", { className: "row" }, back) : "");
    } catch (e) { said.textContent = e.message; go.disabled = false; }
  });
  const failed = xs => xs.length ? h("ul", { className: "lines" }, ...xs.map(([n, why]) => h("li", {}, h("span", { "data-own": "" }, n), h("div", { className: "soft" }, why)))) : "";
  count();
  box.replaceChildren(good.length ? h("div", { className: "row" }, go, h("button", { type: "button", className: "quiet", onclick: () => all(true) }, "Alle ankreuzen"), h("button", { type: "button", className: "quiet", onclick: () => all(false) }, "Keine"))
    : h("p", {}, files.length ? "Zu keiner Datei fand sich ein eindeutiger Film oder eine Folge." : "Hier gibt es nichts aufzuräumen."), said,
  h("ul", { className: "tidy" }, ...rows.map(r => h("li", {}, r.on, h("p", { "data-own": "" }, r.x.old), r.name, r.x.where ? h("p", { className: "soft" }, "nach ", h("span", { "data-own": "" }, r.x.where + "/")) : null, r.x.why || r.x.source ? h("p", { className: "soft" }, r.x.why || r.x.source) : null, r.x.note ? h("p", { className: "soft" }, r.x.note) : null))),
  rest.length ? h("details", {}, h("summary", {}, `Ohne Vorschlag: ${rest.length}`), h("ul", { className: "lines" }, ...rest.map(x => h("li", {}, h("span", { "data-own": "" }, x.old), h("div", { className: "soft" }, x.why))))) : "");
}
const stockPairs = r => {
  const names = c => conf.langs.find(l => l[0] === c)?.[1] || c, open = r.pairs.filter(p => !p.done), done = r.pairs.filter(p => p.done);
  const card = p => {
    const use = h("button", { type: "button", className: "primary", disabled: !p.here || p.disc, onclick: attempt(async () => {
      lang.de = p.langs[0]; lang.en = p.langs[1] || lang.en; openMode("adapt"); await choose("en", p.ref); await choose("de", p.adj);
    }) }, "Übernehmen");
    const li = h("li", { className: "withpic" }, h("div", { className: "pictext" }, h("h3", {}, p.name), p.also.length ? h("p", { className: "soft" }, p.also.join(", ")) : "", h("p", {}, `${p.langs.map(names).join(" und ")}, Passung ${p.fit} %${p.sure ? "" : ", bitte prüfen"}${p.how === "Bild" ? ", am Bild erkannt" : p.how === "IMDb" ? ", gleiche IMDb-Nummer, am Ton nicht zu erkennen" : ""}`),
      h("dl", {}, h("dt", {}, "Bild und Originalton"), h("dd", {}, p.ref, h("div", { className: "soft" }, p.ref_text)),
        h("dt", {}, `Ton in ${names(p.langs[0])}`), h("dd", {}, p.adj, h("div", { className: "soft" }, p.adj_text)),
        ...(p.more.length && !p.done ? [h("dt", {}, "Auch möglich"), h("dd", {}, ...p.more.map(x => h("div", {}, x)))] : []),
        ...(p.warn.length ? [h("dt", {}, "Achtung"), h("dd", { className: "error" }, ...p.warn.map(x => h("div", {}, x)))] : []),
        ...(p.done ? [h("dt", {}, "Schon fertig"), h("dd", {}, p.done)] : [])),
      p.done ? "" : h("div", { className: "row" }, use, h("span", { className: "soft" }, !p.here ? "Eine Festplatte ist gerade nicht angeschlossen." : p.disc ? "DVD oder Blu-ray: Wähle sie unter „Neuer Film“, dort wird sie ausgelesen." : ""))));
    return p.disc ? li : filmPicture(li, p.ref);
  };
  $("sk-result").replaceChildren(open.length ? h("ul", { className: "duo" }, ...open.map(card)) : h("p", {}, r.news ? "Nichts Neues seit dem letzten Mal." : "Keine neuen Paare gefunden."),
    ...((stockOpen = open.filter(p => p.sure && p.here && !p.disc).map(p => ({ ref: p.ref, adj: p.adj }))), ($("sk-all").hidden = stockOpen.length < 2), []),
    done.length ? h("details", {}, h("summary", {}, `Schon fertig (${done.length})`), h("ul", { className: "duo" }, ...done.map(card))) : "");
};
// Fassungen desselben Films nebeneinander: je Datei eine Zeile, das Beste jeder Spalte hervorgehoben
function versionCard(g) {
  const top = Math.max(...g.films.map(f => f.same_speed), 1), base = p => p.split(/[\\/]/).pop(), here = g.films.filter(f => f.here && !f.bad);
  const cell = (label, win, ...x) => h("td", { "data-label": label }, win ? h("span", { className: "win", title: "Am besten von allen" }, x[0]) : x[0], ...x.slice(1));
  const row = f => {
    const bar = h("i", { className: "length", "aria-hidden": "true" }), slow = Math.abs(f.same_speed - f.dur) > 30;
    bar.style.setProperty("--v", `${f.same_speed / top * 100}%`);
    return h("tr", { className: f.here ? "" : "away" }, h("th", { scope: "row" }, h("span", { "data-own": "" }, base(f.path)), h("small", { "data-own": "", title: f.path }, f.path.slice(0, -base(f.path).length - 1)),
      f.bad ? h("small", { className: "error" }, "Beschädigt") : null, f.here ? null : h("small", {}, "Nicht angeschlossen"),
      f.copies.length ? h("details", {}, h("summary", {}, f.copies.length === 1 ? "Eine Kopie" : `${f.copies.length} Kopien`), ...f.copies.map(p => h("small", { "data-own": "" }, p))) : null),
    cell("Länge", f.wins.includes("long"), clock(f.dur), bar, slow ? h("small", {}, `läuft schneller, sonst ${clock(f.same_speed)}`) : null),
    cell("Bild", f.wins.includes("picture"), f.picture, f.rate ? h("small", {}, `${(f.rate / 1e6).toFixed(1).replace(".", ENGLISH ? "." : ",")} Mbit/s`) : null),
    cell("Ton", f.wins.includes("sound"), f.sound.length ? h("span", { className: "langs2" }, ...f.sound.map(a => h("span", {}, h("span", {}, a.lang), " " + a.ch))) : "Kein Ton"),
    cell("Größe", false, f.size ? size(f.size) : "–"));
  };
  const li = h("li", { className: "withpic" }, h("div", { className: "pictext" }, h("h3", { "data-own": "" }, g.name),
    h("table", {}, h("thead", {}, h("tr", {}, ...["Datei", "Länge", "Bild", "Ton", "Größe"].map(t => h("th", { scope: "col" }, t)))), h("tbody", {}, ...g.films.map(row))),
    ...g.tips.map(t => h("p", { className: "hint" }, t)),
    here.length > 1 && here.length < 5 ? h("div", { className: "row" }, ...here.length === 2 ? [h("button", { type: "button", onclick: attempt(() => versusOf(here[0].path, here[1].path)) }, "Tonspuren genau vergleichen")]
      : [versusPick(here, base)]) : null));
  li.classList.add("vcard");
  return here.length ? filmPicture(li, (here.find(f => /\(\d{4}\)/.test(base(f.path))) || here[0]).path) : li;
}
function versusPick(films, base) {
  const pick = n => h("select", { "aria-label": n ? "Zweite Fassung" : "Erste Fassung" }, ...films.map((f, i) => h("option", { value: f.path, selected: i === n }, base(f.path)))), a = pick(0), b = pick(1);
  return h("details", {}, h("summary", {}, "Tonspuren genau vergleichen"), h("div", { className: "row" }, a, b, h("button", { type: "button", onclick: attempt(() => { if (a.value === b.value) throw new Error("Wähle zwei verschiedene Fassungen."); return versusOf(a.value, b.value); }) }, "Vergleichen")));
}
async function versusOf(a, b) {
  for (const [k, p] of [["a", a], ["b", b]]) await versusSet(k, p);
  openMode("compare"); pickPlace($("p-versus")); $("vs-go").focus();
}
const stockVersions = r => {
  const list = h("ul", { className: "vcards" }, ...r.versions.map(g => { const li = versionCard(g); li.dataset.words = [g.name, ...g.films.map(f => f.path)].join(" ").toLowerCase(); return li; }));
  const seek = h("input", { type: "search", placeholder: "Titel oder Ordner", "aria-label": "Fassungen durchsuchen", oninput: () => { const w = seek.value.toLowerCase(); for (const li of list.children) li.hidden = !li.dataset.words.includes(w); } });
  $("sk-result").replaceChildren(r.versions.length ? h("div", { className: "row vhead" }, h("p", {}, r.versions.length === 1 ? "Ein Film liegt in mehreren Fassungen vor." : `${r.versions.length} Filme liegen in mehreren Fassungen vor.`), h("span", { className: "soft" }, "Hervorgehoben ist jeweils die beste."), r.versions.length > 5 ? seek : null)
    : h("p", {}, "Kein Film liegt in mehreren Fassungen vor."), list);
};
$("sk-versions").addEventListener("click", () => stock("versions", stockVersions));
let stockOpen = [];
$("sk-queue").addEventListener("click", async () => {
  $("sk-error").textContent = "";
  try {
    const a = await post("pairs_add", { pairs: stockOpen, out: $("sk-out").value, settings: settingsNow() });
    $("sk-all").hidden = true;
    $("sk-result").replaceChildren(h("p", {}, a.added === 1 ? "Ein Film wurde eingereiht." : `${a.added} Filme wurden eingereiht.`), ...a.errors.map(t => h("p", { className: "error" }, t)));
    await poll();
  } catch (e) { $("sk-error").textContent = e.message; }
});
$("sk-read").addEventListener("click", () => stock("read", stockRead));
$("sk-pairs").addEventListener("click", () => stock("pairs", stockPairs));
$("sk-news").addEventListener("click", () => stock("news", stockPairs));
$("sk-imdb-go").addEventListener("click", async () => {
  $("titles-bar").hidden = false; $("sk-imdb-go").disabled = true;
  try { const r = await side("stock", { what: "imdb", folder: $("sk-imdb").value }, $("titles-bar"), $("titles-text")); $("titles-text").textContent = r.text; }
  catch (e) { $("titles-text").textContent = e.message; }
  $("titles-bar").hidden = true; $("sk-imdb-go").disabled = false;
});
// Läuft noch etwas vom letzten Besuch? Dann wieder anzeigen
async function stockResume() {
  const s = await get("side");
  if (s.running && s.what === "Filmbestand" && $("sk-busy").hidden) stock("", r => { const at = r.pairs || r.versions ? "pairs" : r.lines ? "advice" : "stock"; stockAt(at); pickPlace($(at)); (r.pairs ? stockPairs : r.versions ? stockVersions : r.lines ? stockLines : stockRead)(r); }, true);
}
$("sk-wish").addEventListener("click", attempt(async () => {
  const a = h("a", { href: URL.createObjectURL(await get("wishlist", { lang: $("sk-lang").value })), download: `Suchliste ${$("sk-lang").selectedOptions[0]?.textContent || ""}.csv` });
  a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 5000);
}));
// ---- Aufräumen: ansehen, ankreuzen, bestätigen
const CLEAN = { old: ["Überholte Fassungen", "Aus denselben Quellen gibt es eine bessere oder neuere. Projekt, Bericht und Hörproben gehen mit."], dvd: ["Ausgelesene DVD-Ordner", "Die MKV daneben ist vollständig und so lang wie der Hauptfilm."], free: ["Von keinem fertigen Film gebraucht", "Soweit DubSplice weiß. Sieh nach, ob du sie noch anpassen willst."], used: ["Noch gebraucht", "Ohne diese Dateien lassen sich die Filme nicht neu schreiben."] };
$("cl-stop").addEventListener("click", attempt(() => post("side_stop")));
async function clean(what, extra = {}) {
  $("cl-error").textContent = ""; $("cl-text").textContent = "Startet …"; $("cl-busy").hidden = $("cl-stop").hidden = false; for (const k of ["cl-scan", "cl-plan", "cl-group"]) $(k).disabled = true;
  try { return await side("clean", { what, folder: $("cl-folder").value, ...extra }, $("cl-bar"), $("cl-text")); }
  catch (e) { $("cl-error").textContent = e.message; return null; }
  finally { $("cl-busy").hidden = $("cl-stop").hidden = true; for (const k of ["cl-scan", "cl-plan", "cl-group"]) $(k).disabled = false; }
}
const ROOM = { done: "Fertige Filme", used: "Noch gebraucht", remake: "Tonstudio-Pakete und Hörproben, neu erzeugbar", old: "Überholte Fassungen", dvd: "Ausgelesene DVD-Ordner", free: "Von keinem fertigen Film gebraucht", rest: "Übriges" };
// Wofür der Platz draufgeht: ein Balken, darunter die Zahlen
function roomBox(s) {
  const pct = x => `${(x.size / Math.max(1, s.total) * 100).toFixed(2)}%`;
  return h("div", { className: "room" }, h("p", {}, h("strong", {}, `${size(s.total)} in diesem Ordner`), h("span", { className: "soft" }, `, auf der Platte sind noch ${size(s.free)} frei`)),
    h("div", { className: "roombar", "aria-hidden": "true" }, ...s.parts.map(x => h("i", { className: "r-" + x.kind, style: `width:${pct(x)}` }))),
    h("ul", {}, ...s.parts.map(x => h("li", {}, h("i", { className: "r-" + x.kind, "aria-hidden": "true" }), h("span", {}, ROOM[x.kind]), h("span", { className: "num" }, size(x.size))))),
    h("p", { className: "soft" }, `Dazu kommen Zwischenstände (${size(s.cache)}) und Sprachmodelle (${size(s.models)}) von DubSplice selbst.`));
}
// Gebrauchte Quellen auf eine andere Platte: ankreuzen, Ziel wählen, verschieben
function offloadBox(xs, head) {
  const on = new Map(xs.filter(x => x.move).map(x => [x.path, h("input", { type: "checkbox", onchange: () => count() })])), sum = h("span", { className: "soft", role: "status" }), all = h("button", { type: "button", className: "quiet", onclick: () => { const v = ![...on.values()].every(c => c.checked); for (const c of on.values()) c.checked = v; count(); } });
  const to = h("input", { type: "text", spellcheck: false, value: localStorage.getItem("offload") || "", oninput: () => count() }), go = h("button", { type: "button", className: "primary" }, "Auslagern"), picked = () => xs.filter(x => on.get(x.path)?.checked);
  const count = () => { const ys = picked(); go.disabled = !ys.length || !to.value.trim(); all.textContent = ys.length === on.size ? "Keine" : "Alle"; sum.textContent = ys.length ? `${ys.length} ausgewählt, ${size(ys.reduce((n, x) => n + x.size, 0))}` : ""; };
  go.addEventListener("click", async () => {
    const d = await clean("offload", { paths: picked().map(x => x.path), to: to.value }); if (!d) return; localStorage.setItem("offload", to.value);
    $("cl-result").replaceChildren(h("p", {}, `${d.n === 1 ? "Eine Quelle liegt" : `${d.n} Quellen liegen`} jetzt auf der anderen Platte, ${size(d.bytes)} sind hier frei geworden.${d.stopped ? " Den Rest hast du abgebrochen, er liegt noch hier." : ""}`), ...d.bad.map(t => h("p", { className: "error" }, t)));
  });
  count();
  return h("details", { open: true, className: "clean" }, head, on.size ? h("div", { className: "offload" }, all, h("label", {}, "Auslagern nach", h("span", { className: "with-button" }, to, h("button", { type: "button", onclick: () => browse("dir", "Ordner wählen", to.value || conf.last_dir, p => { to.value = p; count(); }) }, "Wählen"))), go, sum,
      h("p", { className: "soft" }, "Deine Projekte finden die Quellen dort, solange die Platte angeschlossen ist. Gelöscht wird hier erst, wenn die Kopie geprüft ist.")) : null,
    h("ul", {}, ...xs.map(x => h("li", {}, h("label", {}, on.get(x.path), h("span", {}, h("span", { "data-own": "" }, x.name), h("small", {}, x.why)), h("span", { className: "num" }, size(x.size)))))));
}
$("cl-group").addEventListener("click", async () => { const d = await clean("group"); if (d) $("cl-text").textContent = d.n ? `Zu ${d.films} Filmen gruppiert, ${d.n} Dateien und Ordner verschoben.` : "Hier ist schon alles gruppiert."; });
$("cl-scan").addEventListener("click", async () => {
  const box = $("cl-result"); box.replaceChildren(); const r = await clean("scan"); if (!r) return;
  if (!r.rows.length) { box.replaceChildren(roomBox(r.space), h("p", {}, "Hier liegen keine Quellen.")); return; }
  const on = new Map(), go = h("button", { type: "button", className: "primary", disabled: true }, "In den Papierkorb"), sum = h("span", { className: "soft", role: "status" });
  const count = () => { const xs = r.rows.filter(x => on.get(x.path)?.checked); go.disabled = !xs.length; sum.textContent = xs.length ? `${xs.length} ausgewählt, ${size(xs.reduce((n, x) => n + x.size, 0))}` : ""; };
  const part = k => { const xs = r.rows.filter(x => x.kind === k), head = h("summary", {}, h("strong", {}, `${CLEAN[k][0]} (${xs.length}, ${size(xs.reduce((n, x) => n + x.size, 0))})`), h("span", { className: "soft" }, ` ${CLEAN[k][1]}`)); return !xs.length ? null : k === "used" ? offloadBox(xs, head) : h("details", { open: true, className: "clean" }, head,
    h("ul", {}, ...xs.map(x => { const c = h("input", { type: "checkbox", onchange: count }); on.set(x.path, c); return h("li", {}, h("label", {}, c, h("span", {}, h("span", { "data-own": "" }, x.name), h("small", {}, x.why)), h("span", { className: "num" }, size(x.size)))); }))); };
  go.addEventListener("click", attempt(async () => {
    const xs = r.rows.filter(x => on.get(x.path)?.checked);
    if (!confirm(`${xs.length === 1 ? "Diese Datei" : `Diese ${xs.length} Dateien`} in den Papierkorb legen?\n\n${xs.slice(0, 12).map(x => x.name).join("\n")}${xs.length > 12 ? `\nund ${xs.length - 12} weitere` : ""}`)) return;
    const d = await post("clean_drop", { paths: xs.map(x => x.path) }); box.replaceChildren(h("p", {}, `${d.n === 1 ? "Eine Datei liegt" : `${d.n} Dateien liegen`} im Papierkorb, ${size(d.bytes)}. Der Platz wird frei, wenn du ihn leerst.`), ...d.bad.map(t => h("p", { className: "error" }, t)));
  }));
  box.replaceChildren(roomBox(r.space), ...["old", "dvd", "free"].map(part).filter(Boolean), on.size ? h("div", { className: "row" }, go, sum) : "", part("used") || "");
});
$("cl-plan").addEventListener("click", async () => {
  const box = $("cl-result"); box.replaceChildren(); const r = await clean("plan"); if (!r) return;
  if (!r.rows.length) { box.replaceChildren(h("p", {}, "Hier liegen keine losen Filme. Was schon in einem Unterordner liegt, bleibt dort.")); return; }
  const on = r.rows.map(() => h("input", { type: "checkbox", checked: true }));
  box.replaceChildren(h("p", { className: "soft" }, "Projekte und die Liste der fertigen Filme finden alles am neuen Platz. Überschrieben wird nichts."), h("ul", { className: "clean" }, ...r.rows.map((x, i) => h("li", {}, h("label", {}, on[i], h("span", {}, h("span", { "data-own": "" }, x.name), h("small", {}, "nach ", h("span", { "data-own": "" }, x.to + "/"))))))),
    h("div", { className: "row" }, h("button", { type: "button", className: "primary", onclick: async () => { const d = await clean("sort", { paths: r.rows.filter((_, i) => on[i].checked).map(x => x.path) }); if (d) box.replaceChildren(h("p", {}, d.n === 1 ? "Ein Film einsortiert." : `${d.n} Filme einsortiert.`), ...d.bad.map(t => h("p", { className: "error" }, t))); } }, "Einsortieren")));
});
let stockTimer;
$("sk-find").addEventListener("input", () => { clearTimeout(stockTimer); stockTimer = setTimeout(attempt(async () => {
  const text = $("sk-find").value.trim();
  const { films } = text ? await post("stock_find", { text }) : { films: [] };
  $("sk-films").replaceChildren(...(text && !films.length ? [h("li", {}, "Nichts gefunden.")] : films.map(f => h("li", {}, f.text, h("div", { className: "soft" }, f.path + (f.here ? "" : " (nicht angeschlossen)"))))));
}), 250); });

// ---------------------------------------------------------------- Sammlung
const CO = { archive: ["Diese Sprachen soll jeder Film haben (Kürzel, darf leer bleiben)", "Liest jede Datei ganz, das dauert bei großen Ordnern. Beim nächsten Mal zeigt sich, was sich verändert hat."],
  catalog: ["Suchworte", "Durchsucht, was beim letzten „Bestand prüfen“ gefunden wurde."], doctor: ["", "Etwa eine halbe Minute je Film. Nennt Ausreißer und was schlechter wurde."],
  same: ["", "Länge und Jahr grenzen ein, der Ton entscheidet."], matrix: ["", "Etwa 20 Sekunden je Paar, höchstens 40 Paare."], find: ["Gesuchter Satz", "Beim ersten Mal wird jeder Film mitgeschrieben, das dauert mehrere Minuten je Film. Danach geht es sofort."] };
const coWhat = () => document.querySelector("input[name=co]:checked").value;
const coForm = () => { const [label, hint] = CO[coWhat()]; $("co-words").hidden = !label; $("co-label").textContent = label; $("co-hint").textContent = hint; $("co-second").hidden = coWhat() !== "matrix"; };
$("co-pick").addEventListener("change", () => { coForm(); $("co-text").value = ""; $("co-result").replaceChildren(); });
coForm();
$("co-stop").addEventListener("click", attempt(() => post("side_stop")));
$("co-go").addEventListener("click", async () => {
  const q = { what: coWhat(), folder: $("co-folder").value, folder2: $("co-folder2").value, text: $("co-text").value };
  $("co-error").textContent = ""; $("co-result").replaceChildren(); $("co-text2").textContent = "Startet …";
  $("co-go").disabled = true;
  try {
    let r;
    if (q.what === "catalog") r = await post("collection", q);
    else { $("co-busy").hidden = $("co-stop").hidden = false; r = await side("collection", q, $("co-bar"), $("co-text2")); }
    $("co-result").replaceChildren(...r.lines.map(t => typeof t === "object" ? h("li", {}, t.text, " ", h("button", { type: "button", className: "quiet", onclick: attempt(async e => {
      const b = e.currentTarget, v = h("video", { controls: true, playsInline: true }); b.disabled = true;
      try { v.src = URL.createObjectURL(await get("peek", { path: t.path, track: t.track, t: Math.max(0, t.t - 2) })); b.replaceWith(v); await v.play().catch(() => {}); } finally { b.disabled = false; } }) }, "Ansehen")) : h("li", { className: t.startsWith("✗") || t.startsWith("Schlechter") ? "bad" : "" }, t)));
  } catch (e) { $("co-error").textContent = e.message; }
  $("co-go").disabled = false; $("co-busy").hidden = $("co-stop").hidden = true;
});

// ---------------------------------------------------------------- Laufend aktualisieren
// Meldungen des Browsers: nur, wenn die Seite gerade nicht zu sehen ist
let known = null, askedFor = null;
const wantsNote = () => localStorage.getItem("notify") === "1" && "Notification" in window && Notification.permission === "granted";
function tell(title, body) {
  if (!wantsNote() || document.visibilityState === "visible" && document.hasFocus()) return;
  const n = new Notification(title, { body, icon: "/icon.png", tag: title + body });
  n.onclick = () => { window.focus(); openMode("jobs"); n.close(); };
}
function watchJobs(s) {
  const now = new Map(s.jobs.map(j => [j.id, j.status]));
  if (known) for (const j of s.jobs) if (known.get(j.id) !== j.status && known.has(j.id)) {
    if (j.status === "fertig") tell("Film ist fertig", j.name); else if (j.status === "Fehler") tell("Auftrag fehlgeschlagen", j.name);
  }
  if (s.pending && s.pending.id !== askedFor) tell("DubSplice braucht dich", s.pending.kind === "review" ? "Bitte die Stellen prüfen." : "Eine Entscheidung wartet.");
  known = now; askedFor = s.pending?.id ?? null;
}
// Prüfsatz: ausgewählte Filme nach Änderungen am Programm nachrechnen
let proof = [];
function drawProof(r) {
  proof = r.items;
  $("proof-list").replaceChildren(...proof.length ? proof.map(x => h("li", { className: x.bad ? "bad" : "" }, x.text + " ", h("button", { type: "button", className: "quiet", onclick: attempt(async () => drawProof(await post("proof", { id: x.id, on: false }))) }, "Herausnehmen"))) : [h("li", {}, "Noch kein Film aufgenommen.")]);
  $("proof-go").disabled = !proof.length;
}
$("proof-go").addEventListener("click", async () => {
  const run = on => { $("proof-go").disabled = on; $("proof-stop").hidden = $("proof-bar").hidden = !on; };
  $("proof-text").textContent = "Startet …"; run(true);
  try { await side("proof_now", {}, $("proof-bar"), $("proof-text")); $("proof-text").textContent = "Fertig."; } catch (e) { $("proof-text").textContent = e.message; }
  run(false); await attempt(async () => drawProof(await get("proof")))();
});
$("proof-stop").addEventListener("click", attempt(() => post("side_stop", {})));
// Rechenzeit
const sendHours = attempt(async () => { await post("hours", { on: $("hours").checked, from: $("hours-from").value, to: $("hours-to").value }); await poll(); });
for (const id of ["mark-good", "mark-weak"]) $(id).addEventListener("change", attempt(async () => { conf.marks = (await post("marks", { good: $("mark-good").value, weak: $("mark-weak").value })).marks; }));
const tolShow = () => { [$("tol-early").value, $("tol-late").value] = conf.sync_limits; }, tolSave = attempt(async (a, b) => { try { conf.sync_limits = (await post("tolerance", { early: a, late: b })).sync_limits; } finally { tolShow(); } });
for (const k of ["early", "late"]) $("tol-" + k).addEventListener("change", () => tolSave($("tol-early").value, $("tol-late").value));
$("tol-usual").addEventListener("click", () => tolSave(45, 125));
$("newcomers").addEventListener("change", attempt(() => post("newcomers", { on: $("newcomers").checked })));
$("proof-auto").addEventListener("change", attempt(() => post("proof_auto", { on: $("proof-auto").checked })));
$("spot").addEventListener("change", attempt(() => post("spot", { on: $("spot").checked })));
$("limit").addEventListener("change", attempt(() => post("limit", { hours: $("limit").value })));
$("rightclick").addEventListener("change", attempt(async () => { const b = $("rightclick"); try { b.checked = conf.rightclick = (await post("rightclick", { on: b.checked })).on; } catch (e) { b.checked = !b.checked; throw e; } }));
$("mains").addEventListener("change", attempt(() => post("mains", { on: $("mains").checked })));
const TELLS = ["done", "error", "waiting", "progress"];
for (const id of [...TELLS, "quiet", "from", "to"]) $("tell-" + id).addEventListener("change", async () => {
  $("tell-text").textContent = "";
  try { conf.tell = await post("tell", { ...Object.fromEntries([...TELLS, "quiet"].map(k => [k, $("tell-" + k).checked])), from: $("tell-from").value, to: $("tell-to").value }); } catch (e) { $("tell-text").textContent = e.message; }
});
$("update-auto").addEventListener("change", attempt(async () => { conf.update_new = (await post("update_auto", { on: $("update-auto").checked })).new; newDot(); }));
const newDot = () => { $("mode-program").classList.toggle("dot", !!conf.update_new); $("mode-program").title = conf.update_new ? "Es gibt eine neue Version" : ""; };
// 1 bis 5 wechseln die Bereiche. In der Kontrolle gehören die Ziffern den Antworten
document.addEventListener("keydown", e => {
  const k = "12345".indexOf(e.key);
  if (k < 0 || e.key.length !== 1 || e.ctrlKey || e.metaKey || e.altKey || /INPUT|SELECT|TEXTAREA/.test(e.target.tagName) || document.querySelector("dialog[open]") || document.body.dataset.mode === "jobs" && $("mode-jobs").classList.contains("needs")) return;
  e.preventDefault(); openMode(MODES[k]);
});
for (const id of ["hours", "hours-from", "hours-to"]) $(id).addEventListener("change", () => { if (id === "hours" || $("hours").checked) sendHours(); });
$("notify").checked = wantsNote();
$("notify").addEventListener("change", async e => {
  const say = t => { $("notify-text").textContent = t; };
  say("");
  if (!e.target.checked) return localStorage.removeItem("notify");
  if (!("Notification" in window)) { e.target.checked = false; return say("Dieser Browser kann keine Meldungen zeigen."); }
  if (await Notification.requestPermission() !== "granted") { e.target.checked = false; return say("Der Browser erlaubt keine Meldungen. Das lässt sich in den Einstellungen der Seite ändern."); }
  localStorage.setItem("notify", "1"); say("Eingeschaltet. Gemeldet wird, solange diese Seite offen und im Hintergrund ist.");
});

// ---------------------------------------------------------------- Untertitel ausrichten
const su = { film: null, subs: [], pics: [] };
function drawSubs() {
  $("su-files").hidden = !su.film && !su.subs.length; $("su-go").disabled = !su.film || !su.subs.length;
  const base = f => f.split(/[\\/]/).pop();
  $("su-files").replaceChildren(...su.film ? [h("li", {}, "Film: " + base(su.film))] : [], ...su.subs.map(f => h("li", {}, base(f), " ", h("button", { type: "button", className: "quiet", onclick: () => { su.subs = su.subs.filter(x => x !== f); drawSubs(); } }, "Entfernen"))));
  // Untertitel als Bilder (DVD, Blu-ray): Text daraus machen, dann lassen sie sich wie jede andere Datei prüfen
  $("su-files").append(...su.pics.map(t => h("li", {}, `${t.text}${t.lang ? `, ${conf.langs.find(l => l[0] === t.lang)?.[1] || t.lang}` : ""}${t.title ? `, ${t.title}` : ""} `, h("button", { type: "button", className: "quiet", disabled: su.busy, onclick: () => readSubs(t) }, "In Text umwandeln"))));
}
// Umgewandelte Untertitel neben ihrem Bild durchsehen, die unsichersten zuerst
function fixBox() {
  const list = h("ol", { className: "fix" }), said = h("span", { className: "soft", role: "status" }); let at = 0, total = 0;
  const load = attempt(async () => {
    const r = await get("ocr_list", { at }); total = r.total; at = r.at;
    said.textContent = `${at + 1} bis ${at + r.rows.length} von ${total}`; back.disabled = !at; next.disabled = at + 20 >= total;
    list.replaceChildren(...r.rows.map(x => { const img = h("img", { alt: `Bild des Untertitels bei ${clock(x.a)}` }), t = h("textarea", { rows: 2, value: x.text, "aria-label": `Text bei ${clock(x.a)}`, onchange: attempt(async () => { await post("ocr_fix", { i: x.i, text: t.value }); ok.textContent = "Gespeichert"; }) }), ok = h("small", { className: "soft" }, clock(x.a));
      get("ocr_pic", { i: x.i }).then(b => { img.src = URL.createObjectURL(b); img.onload = () => URL.revokeObjectURL(img.src); }, () => { img.hidden = true; });
      return h("li", {}, img, h("div", {}, t, ok)); }));
  });
  const back = h("button", { type: "button", onclick: () => { at = Math.max(0, at - 20); load(); } }, "Zurück"), next = h("button", { type: "button", onclick: () => { at += 20; load(); } }, "Weiter");
  return h("details", { ontoggle: e => { if (e.currentTarget.open && !total) load(); } }, h("summary", {}, "Durchsehen und berichtigen, die unsichersten zuerst"), list, h("div", { className: "row" }, back, next, said));
}
async function readSubs(t) {
  $("su-error").textContent = ""; $("su-busy").hidden = $("su-stop").hidden = false; su.busy = true; drawSubs(); $("su-go").disabled = true;
  try { const r = await side("read_subs", { film: su.film, track: t.rel }, $("su-bar"), $("su-text")); su.subs.push(r.path); $("su-result").replaceChildren(h("p", {}, r.text + " Gespeichert neben dem Film."), fixBox()); }
  catch (e) { $("su-error").textContent = e.message; }
  su.busy = false; $("su-busy").hidden = $("su-stop").hidden = true; drawSubs();
}
$("su-film").addEventListener("click", () => browse("file", "Film wählen", su.film || conf.last_dir, async p => { su.film = p; su.pics = (await get("inspect", { path: p })).tracks.filter(t => t.kind === "sub" && /^Bild/.test(t.text)); drawSubs(); }));
$("su-add").addEventListener("click", () => browse("text", "Untertitel-Datei wählen", su.subs[0] || su.film || conf.last_dir, p => { if (!su.subs.includes(p)) su.subs.push(p); drawSubs(); }));
$("su-stop").addEventListener("click", attempt(() => post("side_stop")));
$("su-go").addEventListener("click", async () => {
  $("su-error").textContent = ""; $("su-result").replaceChildren(); $("su-text").textContent = "Startet …";
  $("su-go").disabled = true; $("su-busy").hidden = $("su-stop").hidden = false;
  try {
    const r = await side("subs", { film: su.film, paths: su.subs }, $("su-bar"), $("su-text")), best = r.filter(x => x.score !== null).sort((a, b) => b.score - a.score)[0];
    $("su-result").replaceChildren(...r.map(x => h("div", { className: "spot" }, h("h3", {}, x.name + (r.length > 1 && x === best ? " (passt am besten)" : "")), h("p", {}, x.text), x.out ? h("p", {}, `Berichtigt gespeichert: ${x.out}`) : null,
      x.items.length ? h("ul", { className: "notes" }, ...x.items.map(i => h("li", {}, `${i.title}. ${i.cause}${i.where ? ` Stellen: ${i.where}` : ""}`))) : null)));
  } catch (e) { $("su-error").textContent = e.message; }
  $("su-busy").hidden = $("su-stop").hidden = true; drawSubs();
});

let logNo = 0, sigs = new Map(), stopped = false, polling = null, doneSeen = 0;
function poll() { return polling ||= refresh().finally(() => { polling = null; }); }
async function refresh() {
  const s = await get("state", { since: logNo });
  logNo = s.log_no;
  watchJobs(s);
  if (s.log.length) {
    const l = $("log"), end = l.scrollTop + l.clientHeight >= l.scrollHeight - 20;
    l.append(s.log.join("\n") + "\n");
    if (end) l.scrollTop = l.scrollHeight;
  }
  // Fertiges steht unter „Fertig“ (mit Verlauf früherer Tage), hier nur, was noch offen ist
  const done = s.jobs.filter(j => j.status === "fertig").length, run = s.jobs.find(j => j.status === "läuft"),
    now = s.jobs.filter(j => j.status !== "fertig" && j.id !== s.pending?.job);       // was auf dich wartet, steht schon darüber
  if (done !== doneSeen) { doneSeen = done; if (document.body.dataset.mode === "jobs") attempt(drawPast)(); }
  $("open").hidden = !now.length;
  const waits = now.filter(j => j.status === "gemerkt").length;
  $("jobs-state").textContent = s.pending ? "bitte prüfen" : waits ? `${waits} offen` : "";
  sideNow = !run && s.side ? s.side.what : null;
  $("live").hidden = (!run || run.id === s.pending?.job) && !s.side;
  if (sideNow) { $("live-name").textContent = sideNow; $("live-bar").value = s.side.progress; $("live-text").textContent = `${Math.round(s.side.progress * 100)} %`; }
  if (run) { $("live-name").textContent = run.name.replace(/\.[a-z0-9]{2,4}$/i, ""); $("live-bar").value = run.progress?.overall || 0; $("live-text").textContent = `${Math.round((run.progress?.overall || 0) * 100)} %`; }
  $("mode-jobs").classList.toggle("needs", !!s.pending);
  if (s.pending) s.pending.name = s.jobs.find(j => j.id === s.pending.job)?.name || "";
  $("pause").hidden = !run || !!s.pending; $("pause").setAttribute("aria-pressed", s.paused); $("pause").textContent = s.paused ? "Weiterrechnen" : "Pause";
  if (document.activeElement !== $("fo-watch")) $("fo-watch").checked = s.watch.on;
  $("fo-watch-text").textContent = s.watch.on ? `Überwacht: ${s.watch.text || "schaut nach …"}` : "";
  for (const k of ["ref", "adj", "out"]) if (s.watch.on && !$("fo-" + k).value) $("fo-" + k).value = s.watch[k];
  $("unplugged").hidden = !s.unplugged;
  $("hours-text").textContent = s.resting && s.hours ? `Wartende Aufträge beginnen um ${s.hours[0]} Uhr. Ein laufender Auftrag wird immer zu Ende gerechnet.` : "";
  $("resume").hidden = s.jobs.filter(j => j.status === "gemerkt").length < 2;
  // nur geänderte Aufträge neu zeichnen, damit Fokus und aufgeklappte Hinweise bleiben
  const ul = $("jobs"), old = new Map([...ul.children].map(e => [e.dataset.id, e]));
  for (const j of now) {
    j.ends = s.ends[j.id];
    const id = String(j.id), sig = JSON.stringify(j), e = old.get(id);
    old.delete(id);
    if (e && sigs.get(id) === sig) continue;
    const p = e?.querySelector("progress");
    const n = drawJob(j);
    n.dataset.id = id; sigs.set(id, sig);
    if (p && j.status === "läuft") { e.replaceChild(n.children[2], p); e.replaceChild(n.children[2], e.children[3]); e.replaceChild(n.children[2], e.children[4]); }
    else if (e) e.replaceWith(n); else ul.append(n);
  }
  for (const [id, e] of old) { e.remove(); sigs.delete(id); }
  now.forEach(j => { const e = [...ul.children].find(x => x.dataset.id === String(j.id)); if (e && ul.children[now.indexOf(j)] !== e && !dragging) ul.insertBefore(e, ul.children[now.indexOf(j)]); });
  const waiting = now.filter(j => ["wartet", "gemerkt"].includes(j.status)), names = Object.keys(conf.profiles || {});
  $("all-profile").hidden = waiting.length < 2 || !names.length;
  if (!$("all-profile").hidden && $("use-profile").options.length !== names.length + 1) $("use-profile").replaceChildren(h("option", { value: "" }, "wählen …"), ...names.map(n => h("option", { value: n }, n)));
  if (s.tips !== tipCount) {
    if (s.tips > (tipCount || 0)) banner(s.tips === 1 ? "Ein Vorschlag der KI wartet unter „Aufträge“, „Fertig“." : `${s.tips} Vorschläge der KI warten unter „Aufträge“, „Fertig“.`, true);
    else if (!s.tips && $("banner").classList.contains("calm")) banner("");
    if (tipCount !== null) attempt(drawPast)();
    tipCount = s.tips;
  }
  if (tour1) drawGuide(s);
  jobsBusy = s.busy; $("start").textContent = $("mini-start").textContent = goalWord(s.busy);
  if (s.pending?.kind === "review" && s.pending.id === shown) followReview(s.pending);
  drawAttention(s.pending);
}
async function loop() {
  while (!stopped) {
    try { await poll(); } catch (e) {
      banner(e.message);
      if (e.status === 403) return;
      while (e.gone && !stopped) {              // neu gestartet? Dann geht es auf derselben Seite weiter
        await new Promise(r => setTimeout(r, 2000));
        try { await get("side"); location.reload(); return; } catch (x) { if (!x.gone) { banner(x.message); return; } }
      }
    }
    await new Promise(r => setTimeout(r, 700));
  }
}
$("quit").addEventListener("click", attempt(async () => {
  const s = await get("state", { since: logNo });
  if (!confirm(s.busy ? "Es läuft noch ein Auftrag. Trotzdem abbrechen und DubSplice beenden?" : "DubSplice beenden?")) return;
  stopped = true;
  await post("quit", { force: true });
  document.querySelector("main").replaceChildren(h("p", { id: "banner" }, "DubSplice ist beendet. Du kannst diese Seite schließen."));
  document.querySelectorAll(".top nav").forEach(n => { n.hidden = true; }); $("live").hidden = document.querySelector(".look").hidden = true;
}));
// Bericht senden: erst zeigen, was darin steht, dann schicken. what: leer für den letzten Auftrag, { id, t } für eine Stelle
let reportWhat = null;
async function openReport(what = null, note = "") {
  reportWhat = what; $("report-files").replaceChildren(); $("report-note").value = note; $("report-text").textContent = "Wird zusammengestellt …"; $("report-go").disabled = true; $("report-go").textContent = "Jetzt senden"; delete $("report-go").dataset.sure;
  if (!$("report").open) $("report").showModal();
  try {
    const r = await get("report_look", what || undefined); $("report-who").value ||= r.who;
    $("report-files").replaceChildren(...r.files.map(f => h("details", {}, h("summary", {}, f.name, " ", h("span", { className: "soft" }, f.size < 1e6 ? `${Math.ceil(f.size / 1000)} KB` : size(f.size))), h("pre", { "data-own": "" }, f.text))));
    $("report-text").textContent = r.left.length ? `Zu groß und deshalb nicht dabei: ${r.left.join(", ")}` : ""; $("report-go").disabled = false;
  } catch (e) { $("report-text").textContent = e.message; }
}
$("report-open").addEventListener("click", () => openReport());
$("report-close").addEventListener("click", () => $("report").close());
$("report-go").addEventListener("click", async () => {
  if (!$("report-note").value.trim() && !$("report-go").dataset.sure) { $("report-go").dataset.sure = "1"; $("report-text").textContent = "Schreib bitte kurz dazu, was nicht geklappt hat. Ohne Text: noch einmal klicken."; return $("report-note").focus(); }
  $("report-go").disabled = true; $("report-text").textContent = "Wird gesendet …";
  try { const r = await post("report_send", { note: $("report-note").value, who: $("report-who").value, spot: !!reportWhat }); $("report-text").textContent = `Angekommen, danke. Nummer ${r.number}.`; $("report-go").textContent = "Gesendet"; }
  catch (e) { $("report-text").textContent = e.message; $("report-go").disabled = false; }
});
// Wunsch einreichen. Der Text bleibt stehen, bis er angekommen ist
$("wish-open").addEventListener("click", () => { $("wish-who").value ||= conf.report_who || ""; $("wish-text").textContent = ""; $("wish-go").disabled = false; $("wish").showModal(); $("wish-short").focus(); });
$("wish-close").addEventListener("click", () => $("wish").close());
$("wish-go").addEventListener("click", async () => {
  $("wish-go").disabled = true; $("wish-text").textContent = "Wird gesendet …";
  try { const r = await post("wish", { title: $("wish-short").value, text: $("wish-long").value, who: $("wish-who").value }); $("wish-text").textContent = `Angekommen, danke. Nummer ${r.number}.`; $("wish-short").value = $("wish-long").value = ""; conf.report_who = $("wish-who").value; }
  catch (e) { $("wish-text").textContent = e.message; }
  $("wish-go").disabled = false;
});
// Hilfe: Themen mit ihren Fragen. Je Frage: Antwort, Bereich und Stelle, dazu Worte, nach denen man auch suchen könnte
const HELP = [
  ["Erste Schritte", [
    ["Wie komme ich zum fertigen Film?", ["Unter „Neuer Film“ links den Film mit dem guten Bild wählen, rechts die Datei mit dem gewünschten Ton.", "„Film erstellen“ drücken. DubSplice legt den Ton passend zum Bild und öffnet danach den Editor.", "Die gelben Fähnchen durchgehen: anhören, ändern oder „Passt so“. Dann oben rechts „Film erstellen“."], "adapt", "lane-en", "anfang start einstieg anleitung erste schritte besseres bild deutscher ton tonspur wechseln"],
    ["Wie ist der Editor aufgebaut?", "Was du änderst, gilt sofort, zum Anhören auf „Ab hier abspielen“. Unter „Mehr“ lässt sich einstellen, dass Änderungen gleich anspielen. Geschrieben wird erst mit „Film erstellen“, und deine Quellen bleiben unberührt.", "jobs", "attention", "editor zeitleiste übersicht skizze aufbau bereiche ergebnis spuren farben fähnchen"],
    ["Kann ich erst einmal üben?", "Ja. Oben in dieser Hilfe auf „Mit Beispielfilm üben“ drücken. DubSplice zeichnet dafür einen Film von zwei Minuten mit drei eingebauten Fehlern, geladen wird nichts.", "new", "lane-en", "üben probieren beispiel beispielfilm testen lernen anfang"],
    ["Passen die beiden Fassungen überhaupt zusammen?", "Beide wählen, dann „Ist das derselbe Film?“. Nach etwa 20 Sekunden steht da auch, wie viel im Original bleiben wird.", "adapt", "pair", "derselbe film vergleich prognose lohnt"],
    ["Wie teste ich erst ein kurzes Stück?", "Beide Filme wählen, dann unten „Erst testen“ öffnen. Dort eine Stelle wie 12:30 eintragen und „30 Sekunden“ drücken, oder drei Kostproben schreiben lassen.", "adapt", "clip-at", "probe testclip vorschau ausschnitt"],
    ["Wie passe ich eine ganze Staffel an, zum Beispiel von DVD?", "Unter „Neuer Film“ auf „Ganze Staffel“, dann den Ordner mit den DVDs und den mit den Folgen, die das Bild liefern, wählen. Welche Folge es ist, erkennt DubSplice am Ton.", "adapt", "se-ref", "serie folgen staffel dvd episode tv"],
    ["Wie passe ich ganze Ordner auf einmal an?", "Unter „Neuer Film“ auf „Ganzer Ordner“. Für die Nacht lässt sich die Rechenzeit eingrenzen.", "collection", "folders", "stapel mehrere viele ordner nacht automatisch"],
    ["Welche Dateien kann ich verwenden?", "MKV, MP4, AVI, MPG und TS, Aufnahmen vom Receiver (REC, TRP) sowie DVD- und Blu-ray-Ordner. Kopiergeschützte oder verschlüsselte Quellen liest DubSplice nicht.", "adapt", "lane-en", "format mkv avi dvd video_ts iso rec bluray kopierschutz"],
    ["Bleiben meine Originaldateien unverändert?", "Ja. DubSplice liest sie nur und schreibt immer eine neue Datei. Das Bild der Referenz wird kopiert, nicht neu kodiert.", "adapt", "lane-en", "original überschreiben sicher verändert qualität verlust"]]],
  ["Vor dem Start einstellen", [
    ["Wie füge ich eine zweite Synchronfassung hinzu?", "Unter „Neuer Film“ beide Dateien wählen, dann „Zweite Fassung für Lücken“. Sie füllt, was in der ersten fehlt.", "adapt", "gap-add", "lücken füllen zweite fassung"],
    ["Wie bringe ich mehrere Sprachen in einen Film?", "Unter „Neuer Film“ beide Fassungen wählen, dann „Weitere Sprache“, so oft du willst. Alles kommt in denselben Film.", "adapt", "then-add", "mehrsprachig sprachen französisch dual multi audio"],
    ["Wie nehme ich meine eigenen Untertitel mit?", "Unter „Neuer Film“ beide Dateien wählen, dann „Eigene Untertitel“. Es dürfen mehrere sein, jede mit Sprache und Art. Sie werden mit dem Ton angepasst.", "adapt", "adj-add", "srt ass sup idx sub extern mehrere forced sdh"],
    ["Wie ändere ich Reihenfolge und Namen der Tonspuren?", "Unter „Neuer Film“, „Spuren“. Dort wählst du auch, welche Spuren mitkommen und welche von selbst läuft.", "adapt", "tab-tracks", "spuren standard default sortieren benennen reihenfolge"],
    ["Welches der beiden Bilder ist besser?", "Beide Fassungen wählen, dann bei „Welches Bild ist besser?“ auf „Vergleichen“. Mit einem Klick nimmst du das andere.", "adapt", "picture-row", "bildqualität schärfe vergleichen tauschen besseres bild"],
    ["Wie finde ich den Titel, wenn der Dateiname nichts verrät?", "Beide Fassungen wählen, dann „Name suchen“ und „Aus dem Film lesen“. DubSplice liest Vor- und Abspann und sucht den Film über die Personen.", "adapt", "name-open", "titel unbekannt vorspann abspann lesen texterkennung namenlos"],
    ["Was stelle ich bei einer Aufnahme vom Fernseher ein?", "Beide Fassungen wählen und bei „Ist das eine Aufnahme vom Fernseher?“ auf „Ja“ drücken. DubSplice sucht dann auch Empfangsfehler.", "adapt", "simple-tv", "tv aufnahme fernsehen receiver werbung empfangsfehler"],
    ["Wie speichere ich meine Einstellungen für später?", "Bei „Einstellungen“ neben dem Profil auf „Profile verwalten“, dann „Als Profil speichern“.", "adapt", "profile-save", "profil vorlage merken"]]],
  ["Im Editor", [
    ["Muss ich den ganzen Film anhören?", ["Nein. Die gelben Fähnchen zeigen, wo etwas auffällt. „Nächste Stelle“ oder die Taste N führt von einer zur nächsten.", "Unter „Stellen“ setzt „Wichtiges zuerst“ die deutlichsten nach oben. „Alle … so lassen“ erledigt gleiche Befunde auf einmal.", "Wer es genauer will: In der Ansicht „Profi“ zeigen unter „Mehr“ die „Belege“ grün, wo Geräusche oder Bild den Ton bestätigen."], "jobs", "attention", "anhören prüfen sicher belege fähnchen stellen gelb wichtig"],
    ["Wie schließe ich einen Film und mache später weiter?", "Im Editor oben rechts auf „Schließen“. Alles ist gespeichert, auch Lesezeichen und jede einzelne Änderung. Unter „Aufträge“ öffnet „Weiter bearbeiten“ den Film wieder, auch nach einem Neustart.", "jobs", "attention", "schließen später weiter beiseite pause fortsetzen zumachen unterbrechen"],
    ["Wie berichtige ich eine Stelle, die asynchron klingt?", "Dort anhalten und „Hier stimmt’s nicht“ oder H drücken. DubSplice misst neu und spielt den besten Vorschlag. Mit „Vorher“ und „Nachher“ vergleichen, dann „Diese Stelle nehmen“. Rückgängig geht jederzeit.", "jobs", "attention", "asynchron versetzt falsch daneben lippen zu früh zu spät neu messen vorschlag stelle"],
    ["Ein Satz liegt daneben. Wie rücke ich ihn zurecht?", "Das Stück anklicken und bei „Versatz“ auf „+0,1 s“ oder „−0,1 s“ drücken. Nur einen Satz verschiebst du mit gedrückter Umschalttaste direkt in der Wellenform. Die Schnitte bleiben, wo sie sind.", "jobs", "attention", "satz verschieben versatz asynchron lippen früher später zurechtrücken"],
    ["DubSplice findet für einen Satz keine passende Stelle. Was nun?", "Rechtsklick auf das Stück, „Andere Stelle … suchen“, dann „Weiter weg suchen“. Die Suche reicht zwei Minuten in beide Richtungen. Findet sie nichts, hilft Verschieben von Hand.", "jobs", "attention", "andere stelle suchen zuordnen satz falsch weiter weg"],
    ["Wie nehme ich für ein Stück Deutsch statt Englisch?", "Das Stück anklicken und bei „Verwenden“ wählen, was dort laufen soll: Synchronfassung, Original, Stille oder das Original ohne Stimme. Mit der rechten Maustaste geht es auch.", "jobs", "attention", "deutsch englisch original stille verwenden rechtsklick maustaste synchronton quelle ohne stimme"],
    ["In einer Stelle wechselt die Sprache mittendrin. Kann ich sie aufteilen?", "Ja. Im Editor mit der Schere an der Grenze teilen, das Stück anklicken und rechts bei „Verwenden“ wählen, was dort laufen soll.", "jobs", "attention", "teilen aufteilen sekunden abschnitt schere mittendrin"],
    ["Wie lösche ich ein Teilstück und schiebe den Rest heran?", ["Mit der Schere (C) vor und nach dem Teil schneiden.", "Den Teil anklicken und Entf drücken. Dort ist jetzt Stille, alles andere bleibt, wo es ist.", "Mit „Verschieben“ (Y) das Stück daneben in die Lücke ziehen, es rastet an der Kante ein.", "Die Lücke, die übrig bleibt, anklicken: „Grundrauschen hierher“ oder das Original nehmen."], "jobs", "attention", "löschen teilstück schneiden verschieben heranziehen lücke schere entf nachrücken grundrauschen"],
    ["Ein Schnitt sitzt zu früh oder zu spät. Wie verschiebe ich ihn?", "Hineinzoomen und die Grenze zwischen zwei Stücken ziehen. In Sprechpausen rastet sie ein, mit gedrückter Alt-Taste nicht.", "jobs", "attention", "schnitt kante grenze ziehen übergang verschieben zoom"],
    ["Ein Satz kommt doppelt. Was hilft?", "DubSplice meldet solche Stellen. „Wiederholung weglassen“ in der Karte nimmt dort für die Dauer des Satzes das Original.", "jobs", "attention", "doppelt wiederholt zweimal wort satz echo"],
    ["Wie schließe ich alle Lücken nacheinander?", "Rechts bei „Ganzer Film“ auf „Lücken“ drücken. Zu jeder Lücke gibt es Vorschläge. Eingabe übernimmt, W geht weiter, V und N spielen vorher und nachher.", "jobs", "attention", "lücken füllen schließen nacheinander vorschläge"],
    ["Eine Stelle ist zu laut oder zu leise. Was tun?", ["Ein Stück: anklicken und den Regler „Lautstärke“ ziehen.", "Mehrere Stücke: in der Ansicht „Profi“ unter „Mehr“ die „Lautstärkekurve“ einschalten. Ein Doppelklick setzt einen Punkt, Ziehen macht lauter oder leiser.", "Alle Schnitte: „Pegel an allen Übergängen angleichen“."], "jobs", "attention", "lautstärke pegel leiser lauter linie ziehen kurve angleichen"],
    ["Im Original spricht jemand eine andere Sprache. Geht es ohne Stimme?", "Ja, bei „Verwenden“ mit „ohne Stimme“. Musik und Geräusche bleiben. Beim ersten Mal lädt DubSplice dafür ein Modell. Für Gespräche und Lieder eignet es sich nicht.", "jobs", "attention", "ohne stimme musik geräusche sprache entfernen modell"],
    ["Wie schneide ich ein Intro oder Werbung ganz weg?", "Den Block im Ergebnis anklicken, mit Cmd oder Strg weitere dazunehmen, dann „Herausschneiden“. Bild und Ton fehlen im fertigen Film, die Quellen bleiben unberührt. „Zurückholen“ macht es rückgängig.", "jobs", "attention", "intro werbung herausschneiden wegschneiden block bild ton kürzen"],
    ["Welche Tasten gibt es?", ["Leertaste: abspielen und anhalten. N und P: nächste und vorige Stelle.", "Entf: Ton löschen. C: Schere. Y: Verschieben. Strg Z: rückgängig, am Mac mit Cmd.", "Alle Tasten zeigt das „?“ links neben der Zeitskala. Dort änderst du sie auch, oder nimmst die Belegung von Nuendo und Cubase."], "jobs", "attention", "tasten tastatur kürzel shortcuts leertaste belegung nuendo cubase"],
    ["Wie melde ich ein Problem?", "Im Editor an die Stelle gehen und rechts unter „Ganzer Film“ auf „Problem melden“ drücken. Kurz beschreiben und speichern. Die ZIP-Datei enthält Projekt und Protokoll, aber keine Ordner und keinen Benutzernamen. Mit dem Haken „Kurzen Ausschnitt beilegen“ kommt rund eine Minute Bild und Ton dazu, sonst ist vom Film nichts dabei.", "jobs", "attention", "problem melden fehler bericht asynchron tester forum"],
    ["Wie forme ich ein Ein- oder Ausblenden?", ["Stück wählen und an seiner oberen Ecke ziehen, das bestimmt die Länge.", "Auf der Linie erscheint ein gelber Punkt. Nach unten gezogen bleibt es länger leise, nach oben wird es früher laut.", "Ein Doppelklick auf den Punkt macht den Verlauf wieder gerade."], "jobs", "attention", "fade blende einblenden ausblenden kurve verlauf punkt"],
    ["Wie schreibe oder ändere ich Untertitel?", ["Rechts die Liste „Untertitel“ öffnen und wählen, womit du beginnst: den Stellen im Originalton, den Untertiteln des Films, einer SRT-Datei oder leer.", "Eine Zeile anklicken und den Text ändern. Die Eingabetaste geht zur nächsten, mit Umschalt gibt es einen Umbruch.", "Zeiten in der Zeile „Untertitel“ ziehen: in der Mitte verschieben, am Rand kürzen oder verlängern. Eine rote Zahl heißt: zu viel Text für die Zeit.", "Alles kommt als eigene Spur in den fertigen Film. „Als SRT speichern“ schreibt zusätzlich eine Datei."], "jobs", "attention", "untertitel bearbeiten schreiben srt text zeile subtitle edit"],
    ["Wie merke ich mir eine Stelle für später?", "Mit dem Lesezeichen neben der Zeitanzeige oder der Taste M. Auf der Zeitleiste erscheint ein pinkes Band, ein Klick darauf springt hin. Alle Lesezeichen stehen unter „Änderungen“. Noch einmal drücken entfernt es.", "jobs", "attention", "lesezeichen merken markieren später notiz band"],
    ["Was zeigt die Pegelanzeige neben dem Bild?", "Wie laut die Spur ist, die du gerade hörst. Gelb heißt laut, rot fast am Anschlag. Wird das Feld darunter rot, ist der Ton übersteuert: Stell das Stück leiser. Die Taste U blendet sie aus und ein.", "jobs", "attention", "pegel anzeige meter lautstärke übersteuert rot gelb"]]],
  ["Fertiger Film", [
    ["Im fertigen Film passt eine Stelle nicht. Wie berichtige ich das?", "Unter „Aufträge“ den Film aufklappen und „Im Editor nacharbeiten“ drücken. Eine neue Analyse braucht es nicht. Dein Film bleibt liegen, das Ergebnis kommt daneben.", "jobs", "past", "korrigieren berichtigen nacharbeiten asynchron ändern fertig stelle falsch"],
    ["Wo genau fehlt die Synchronfassung?", "Beim fertigen Film unter „Berichte“ auf „Wo fehlt die Synchronfassung?“ gehen. Die Liste nennt jede Stelle mit Zeit, Länge und ob dort gesprochen wird.", "jobs", "past", "liste fehlende szenen lücken deutsch fehlt zweite fassung suchen"],
    ["Viele Szenen laufen im Originalton. Was kann ich tun?", "Beim fertigen Film unter „Verbessern“ hilft „Synchronton ohne Lücke“, oder du nimmst eine zweite Synchronfassung dazu.", "jobs", "past", "original englisch lücke schnitt fehlende szenen"],
    ["Ich habe etwas falsch geändert. Wie nehme ich es zurück?", "Im Editor mit Strg Z, am Mac Cmd Z, oder einzeln unter „Änderungen“. Beim fertigen Film findest du ältere Stände unter „Verbessern“, „Früheren Schnittplan zurückholen“.", "jobs", "past", "rückgängig zurücknehmen falsch fehler undo früher schnittplan"],
    ["Ich habe den Film neu gerechnet. Was ist jetzt anders?", "Das steht beim fertigen Film von selbst unter „Gegenüber vorher“. Andere Ergebnisse vergleichst du unter „Berichte“, „Zwei Ergebnisse vergleichen“. Du hörst nur die Stellen, die sich unterscheiden.", "jobs", "past", "vergleichen unterschied alt neu ergebnis version neu gerechnet"],
    ["Lohnt es sich, ältere Filme neu zu rechnen?", "Unter „Prüfen“ „Fertige Filme nachprüfen“ öffnen und den Ordner wählen. DubSplice nennt Filme, in denen eine frühere Version etwas falsch gemacht hat. Mit „Gleich daneben neu schreiben“ entsteht die bessere Fassung ohne neue Analyse, der alte Film bleibt.", "tools", "ft-review", "alte filme neu rechnen verbessern nachprüfen version update"],
    ["Wie nehme ich für einen fertigen Film ein besseres Bild?", "Beim fertigen Film unter „Verbessern“, „Besseres Bild verwenden“. Deine Änderungen wandern mit.", "jobs", "past", "neue referenz bluray besseres bild austauschen"],
    ["Das Bild ist zu breit oder zu schmal. Was hilft?", "Beim fertigen Film unter „Verbessern“, „Bildformat berichtigen“ 4:3 oder 16:9 wählen. Das Bild wird nicht neu kodiert.", "jobs", "past", "seitenverhältnis verzerrt gestreckt 4:3 16:9 format"],
    ["Wie baue ich eine Langfassung (Composite) aus beiden?", "Beim fertigen Film unter „Verbessern“, „Langfassung“, „Szenen ansehen und auswählen“. Jede Szene, die es nur in der anderen Fassung gibt, lässt sich ansehen und an- oder abwählen. „Kurzfassung“ lässt weg, was im Original läuft.", "jobs", "past", "uncut extended zusätzliche szenen langfassung kurzfassung"],
    ["Wie entferne ich Werbung aus einer Aufnahme?", "Beim fertigen Film unter „Verbessern“, „Werbung herausschneiden“. Vor dem Schneiden siehst du die Stellen und bestätigst sie.", "jobs", "past", "werbeblock werbepause tv herausschneiden"],
    ["Wie bekomme ich 5.1 für eine Stereo-Synchronfassung?", "Beim fertigen Film unter „Verbessern“, „Raumklang 5.1“. Das Original muss selbst 5.1 haben: Von dort kommen Musik und Geräusche, die Stimmen aus der Synchronfassung.", "jobs", "past", "surround raumklang 5.1 stereo mehrkanal"],
    ["Wie bekomme ich Untertitel für Szenen, die im Original laufen?", "Beim fertigen Film unter „Verbessern“, „Untertitel für Szenen im Original“. Vor dem Start geht es unter „Sprache und Untertitel“.", "jobs", "past", "untertitel forced übersetzen automatisch lücken englisch"],
    ["Wie sehe ich, welche Szenen in einer Fassung fehlen?", "Beim fertigen Film unter „Berichte“, „Schnittbericht“. Er zeigt Szene für Szene mit Bild, was fehlt und was zusätzlich ist.", "jobs", "past", "schnittbericht zensur fehlende szenen unterschiede uncut"]]],
  ["Klang und Tempo", [
    ["Der Ton rauscht, brummt oder knackst. Was hilft?", "Unter „Neuer Film“, „Ton“, „Klang verbessern“ die passende Korrektur einschalten. Beim fertigen Film vergleicht „Klang auswählen“ mehrere Bearbeitungen.", "adapt", "tab-sound", "rauschen brummen knacken dumpf klang höhen entrauschen"],
    ["Dialoge sind zu leise. Was hilft?", "Unter „Neuer Film“, „Ton“ die Einstellung „Leise Dialoge“ auf „Anheben“ stellen.", "adapt", "dynamics", "leise lauter lautstärke stimmen"],
    ["Wie mache ich die Synchronspur so laut wie das Original?", "Unter „Neuer Film“, „Ton“ bei „Lautstärke der neuen Spur“ auf „So laut wie der Originalton“ stellen.", "adapt", "boost", "lautstärke lauter leiser angleichen lufs"],
    ["Was mache ich, wenn das Tempo schwankt oder leiert?", "Vor dem Start „Schwankt das Tempo?“ drücken. Beim fertigen Film hilft „Leiernden Ton glätten“ unter „Verbessern“.", "adapt", "straighten", "leiern band kassette vhs geschwindigkeit"],
    ["Wie ändere ich das Tonformat, zum Beispiel AC3 oder FLAC?", "Unter „Neuer Film“, „Ton“, „Format“.", "adapt", "fmt", "ac3 eac3 flac aac bitrate codec"],
    ["Im Film brummt, pfeift oder knackt es. Kann ich nur den Ton verbessern?", "Ja, unter „Werkzeuge“, „Tonspur auffrischen“. Ein zweiter Film ist dafür nicht nötig, das Original bleibt unverändert.", "tools", "rf-file", "brummen pfeifen pfeifton knacken knackser rauschen störgeräusch ton verbessern entfernen"]]],
  ["Prüfen und vergleichen", [
    ["Was bedeutet die Note?", "Der Dub Doctor prüft Lage, Vollständigkeit, Klang, Übergänge und Lautstärke. Die Zahl sagt, wie nah die Spur am Originalton liegt, nicht wie gut dein Dub ist. Stört dich ein Befund nicht, hak ihn mit „Kein Fehler“ ab, dann zählt er nicht mehr.", "compare", "dr-go", "note punkte doctor bewertung schwach"],
    ["Der Dub Doctor meldet zu viel oder zu wenig. Lässt sich das einstellen?", "Unter „Einstellungen“, „Qualität“ bei „Ab wann ein Versatz zählt“ die Millisekunden ändern. Einzelne Befunde hakst du mit „Kein Fehler“ ab.", "program", "tolbox", "toleranz millisekunden streng genau versatz schwelle"],
    ["Wie prüfe ich meinen eigenen Dub, ohne Note?", "Unter „Prüfen“ beim Dub Doctor „Eigener Dub“ einschalten und den Film wählen. Dub und Originalton müssen in derselben Datei liegen.", "compare", "dr-own", "eigener dub selbst gemacht ohne bewertung"],
    ["Wie vergleiche ich meinen Dub mit einer anderen Fassung?", "Unter „Prüfen“, „Tonspuren vergleichen“.", "compare", "vs-go", "eigener dub zwei fassungen versionen unterschied"],
    ["Wie vergleiche ich beide Fassungen im Bild?", "Im Editor mit dem Knopf „Splitscreen“ in der Leiste oder der Taste B. Beim fertigen Film im Player „Beide nebeneinander“, auf Wunsch „Übereinander mit Schieber“. Den ganzen Film vergleicht der Schnittbericht unter „Berichte“.", "jobs", "past", "schnittbericht nebeneinander schieber unterschied"],
    ["Welche von mehreren Tonspuren ist die beste?", "Unter „Prüfen“, „Tonspuren bewerten“ die Dateien hinzufügen.", "compare", "rt-add", "beste tonspur vergleichen bewerten"],
    ["Wie prüfe ich einen Film direkt aus dem Finder oder Explorer?", "Unter „Einstellungen“, „Allgemein“ den Rechtsklick einschalten. Danach steht im Menü jeder Filmdatei „Mit DubSplice prüfen“.", "program", "rightclick-box", "rechtsklick kontextmenü finder explorer schnellaktion"],
    ["Kann DubSplice neue Filme meiner Sammlung von selbst prüfen?", "Unter „Einstellungen“, „Qualität“ einschalten. Gemeldet wird nur, was auffällt.", "program", "newcomers", "neue filme überwachen automatisch mediathek schwach"],
    ["Wie finde ich beschädigte Dateien in meiner Sammlung?", "Unter „Prüfen“, „Ordner prüfen“ den Ordner wählen und starten. Filme werden nur gelesen.", "compare", "co-pick", "defekt kaputt prüfsumme beschädigt verschwunden"]]],
  ["Werkzeuge und Untertitel", [
    ["Wo finde ich das passende Werkzeug?", "„Werkzeuge“ ändern eine Datei, „Prüfen“ sieht nur nach, „Sammlung“ ordnet viele Filme. Das Suchfeld unter „Werkzeuge“ findet alles davon, ein Wort wie „brummt“ oder „teilen“ genügt.", "tools", "tl-find", "werkzeuge übersicht suchen funktionen liste"],
    ["Kann ich nur die Untertitel an einen Film anpassen, ohne den Ton?", "Ja. Unter „Werkzeuge“, „Untertitel aus einer anderen Fassung“ wählst du deinen Film und den, zu dem die Untertitel gehören. DubSplice vergleicht beide und passt nur die Untertitel an, auch von DVD und Blu-ray. Hast du nur eine SRT-Datei, nimm „Untertitel anpassen“.", "tools", "ft-submove", "nur untertitel srt sup idx bild andere fassung schnitt ohne ton"],
    ["Ich habe eine ganze Staffel mit Untertiteln für einen anderen Schnitt. Geht das auf einmal?", "Ja. Unter „Werkzeuge“, „Untertitel für eine ganze Staffel“ wählst du beide Ordner. Zugeordnet wird nach der Folgennummer im Namen.", "tools", "ft-subseason", "serie folgen staffel ordner untertitel alle"],
    ["Untertitel laufen zu früh oder zu spät. Was hilft?", "Unter „Werkzeuge“, „Untertitel anpassen“.", "tools", "su-add", "untertitel srt versatz"],
    ["Wie bekomme ich Untertitel für die Originalstellen in meinem eigenen Dub?", "Unter „Werkzeuge“, „Untertitel für Originalstellen“ den fertigen Film wählen. Dub und Originalton müssen in derselben Datei liegen.", "tools", "fs-go", "forced untertitel eigener dub manuell automatisch"],
    ["Der Ton ist im ganzen Film zu früh oder zu spät. Was hilft?", "Unter „Werkzeuge“, „Ton verschieben“. Es wird nichts neu kodiert.", "tools", "ft-shift", "asynchron versatz delay verzögerung lippen"],
    ["Wie schneide ich Anfang oder Ende ab?", "Unter „Werkzeuge“, „Anfang und Ende abschneiden“. Auf dem Filmstreifen ziehst du die beiden Marken an die richtige Stelle.", "tools", "ft-trim", "kürzen werbung trailer schneiden rand"],
    ["Wie mache ich aus CD1 und CD2 einen Film?", "Unter „Werkzeuge“, „Teile verbinden“. Den zweiten Teil findet DubSplice oft selbst.", "tools", "ft-join", "zusammenfügen verbinden teile cd1 cd2"],
    ["Ein Film bleibt im Player hängen. Lässt er sich reparieren?", "Unter „Werkzeuge“, „Datei reparieren“.", "tools", "fi-go", "hängt stockt reparieren mkv kaputt"],
    ["Wie lese ich mehrere DVDs oder ISO-Dateien auf einmal aus?", "Unter „Werkzeuge“, „DVDs auslesen“ den Ordner wählen. Du siehst alle Titel mit Laufzeit und Größe und kreuzt an, was eine MKV werden soll. Ein Klick auf das Bild spielt den Titel kurz an. Brauchst du nur den Ton, spart „Nur der Ton wird gebraucht“ viel Platz.", "tools", "di-folder", "dvd blu-ray iso video_ts rippen titel mkv exportieren"],
    ["Mein Fernseher spielt den Ton nicht. Was kann ich tun?", "Unter „Prüfen“ zeigt „Läuft das auf meinem Gerät?“, woran es liegen könnte. „Ton umwandeln“ unter „Werkzeuge“ macht daraus zum Beispiel AC3.", "tools", "ft-convert", "stumm kein ton dts truehd ac3 fernseher gerät"],
    ["Wie bekomme ich Plakat und Titel in die Datei?", "Unter „Werkzeuge“, „Plakat und Titel“ die Datei wählen und „Film suchen“ drücken. Dafür braucht es einen kostenlosen TMDB-Schlüssel in den Einstellungen.", "tools", "ft-cover", "cover poster imdb tmdb metadaten kodi plex"],
    ["Kann ich mehrere Werkzeuge hintereinander laufen lassen?", "Ja, unter „Werkzeuge“, „Abläufe“. Ein Ablauf gilt für eine Datei, einen Ordner oder von selbst für jede neue Datei darin.", "tools", "fl-new", "ablauf automatisch stapel kette überwachen"],
    ["Wo liegt, was ein Werkzeug geschrieben hat?", "Neben der Quelle, die Quelle selbst bleibt unverändert. Unter „Werkzeuge“, „Zuletzt geschrieben“ siehst du alles und legst Unnötiges in den Papierkorb.", "tools", "tl-recent", "ergebnis gespeichert ort rückgängig papierkorb kopie"]]],
  ["Sammlung", [
    ["Welche Fassungen in meiner Sammlung passen zusammen?", "Unter „Sammlung“, „Filmbestand“ den Ordner einlesen, dann unter „Passende Fassungen“ Paare vorschlagen lassen.", "collection", "sk-pairs", "bestand paare finden festplatte"],
    ["Welche Quellen kann ich löschen?", "Unter „Sammlung“, „Aufräumen“, „Was wird noch gebraucht?“.", "collection", "cl-folder", "platz speicher löschen papierkorb quellen"],
    ["Wie bekomme ich Quellen auf eine externe Platte, ohne sie zu verlieren?", "Unter „Sammlung“, „Aufräumen“ auf „Was wird noch gebraucht?“. Bei „Noch gebraucht“ ankreuzen, Ziel wählen, „Auslagern“. Die Filme lassen sich weiter bearbeiten, solange die Platte angeschlossen ist.", "collection", "cl-folder", "auslagern verschieben platz extern festplatte nas"],
    ["Wie entferne ich Sprachen oder Untertitel aus vielen Filmen?", "Unter „Sammlung“, „Spuren ordnen“ den Ordner wählen. Du siehst zuerst für jede Datei, was wegfällt.", "tools", "ts-folder", "tonspuren untertitel entfernen löschen mkv stapel sprache benennen atmos forced standard"],
    ["Wie benenne ich eine ganze Staffel für Plex oder Jellyfin?", "Unter „Sammlung“, „Dateinamen“ den Ordner wählen und „Serien in Ordner je Staffel legen“ ankreuzen. Die Folgentitel kommen aus dem Internet, mit einem TMDB-Schlüssel auf Deutsch.", "tools", "ti-folder", "serie folgen staffel season umbenennen plex jellyfin kodi episode titel"],
    ["Wie benenne ich Dateien sauber?", "Unter „Sammlung“, „Dateinamen“. Ein Knopf nimmt alles zurück.", "tools", "ti-folder", "umbenennen name kürzel titel"],
    ["Wie sehe ich meine fertigen Filme als Plakate?", "Bei „Fertig“ von „Liste“ auf „Plakate“ umschalten. Ein Klick auf ein Plakat öffnet den Film.", "jobs", "past-view", "plakatwand ansicht raster cover kacheln"],
    ["Wie bekomme ich Filmplakate und Inhaltsangaben?", "Unter „Einstellungen“, „Filmdaten“ einen kostenlosen TMDB-Schlüssel eintragen und die Plakate einschalten.", "program", "key-tmdb", "plakat cover poster tmdb schlüssel"],
    ["Kann ich bei jedem Film eigene Seiten verlinken?", "Unter „Einstellungen“ bei „Eigene Links“ Name und Adresse eintragen, mit {titel}, {jahr} oder {imdb} als Platzhalter. Der Link steht dann bei jedem Film.", "program", "links-add", "eigene links seite webseite suche verknüpfen datenbank imdb"],
    ["Wie blende ich Links oder Angaben bei den Filmen aus?", "Unter „Einstellungen“ bei „Was bei einem Film steht“ einzeln ausschalten.", "program", "film-info", "ausblenden verstecken tmdb imdb links angaben inhalt darsteller"],
    ["DubSplice findet eine Quelle nicht mehr. Was nun?", "Liegt sie auf einer externen Platte, schließ diese an, DubSplice nennt ihren Namen. Hast du die Datei verschoben oder umbenannt, geh unter „Fertig“ auf „Filme und Quellen wiederfinden“ und wähle den Ordner.", "jobs", "past-find", "quelle fehlt verschoben umbenannt platte laufwerk angeschlossen wiederfinden"],
    ["Wie lösche ich fertige Filme aus der Liste?", "Unter „Aufträge“ bei „Fertig“ auf „Auswählen“, Haken setzen, „Aus der Liste entfernen“. Auch das Protokoll dazu wird vergessen. Filme, Berichte und Projektdateien bleiben auf der Platte.", "jobs", "past-pick", "löschen entfernen verlauf liste projekt auftrag spuren privat datenschutz leeren"]]],
  ["Weitergeben", [
    ["Ich arbeite lieber in meinem Schnittprogramm. Geht das direkt?", "Ja. Bei „Wie fertigstellen?“ auf „Für mein Schnittprogramm“ und das Programm wählen. DubSplice findet die Schnitte und legt einen Ordner mit Bild, Tonstücken, Projekt und Prüfliste an. Editor und Kontrolle entfallen, die Wahl bleibt für den nächsten Film.", "adapt", "goal-cut", "schnittprogramm shotcut resolve premiere nuendo cubase reaper export direkt projekt marker prüfliste ohne editor"],
    ["Wie arbeite ich im Schnittprogramm weiter?", "Beim fertigen Film unter „Export“, „Paket fürs Tonstudio“. Es enthält Bild, Originalton und jedes Stück der Synchronfassung einzeln, mit Projekten für mehrere Programme.", "jobs", "past", "resolve premiere cubase nuendo reaper shotcut export studio schnittprogramm"],
    ["Jemand hat dieselben zwei Fassungen. Wie spart er sich die Analyse?", "Beim fertigen Film unter „Export“ die „Zuordnung“ speichern und weitergeben. Sie enthält nur Zeiten, keinen Ton und keine Namen. Geladen wird sie unter „Neuer Film“, „Zuordnung laden“.", "jobs", "past", "zuordnung zeiten teilen weitergeben laden"],
    ["Wie zeige ich jemandem einzelne Stellen, ohne den ganzen Film?", "Beim fertigen Film unter „Export“, „Befunde als ZIP“. Darin sind alle Befunde mit kurzen Ausschnitten.", "jobs", "past", "zip ausschnitt clip zeigen fragen forum"],
    ["Ich möchte einen Fehler melden. Was schicke ich mit?", "Beim fertigen Film unter „Export“ den „Sammelbericht für Tester“ erstellen. Darin stehen deine Notizen, alle Befunde und der Schnittplan. Namen, Ton und Bild sind nicht dabei.", "jobs", "past", "fehler melden bericht tester einschicken notizen forum"]]],
  ["Programm", [
    ["Wie bekomme ich die neueste Version?", "Unter „Einstellungen“, „Nach neuer Version suchen“.", "program", "update", "update aktualisieren version"],
    ["Wie lege ich einen festen Zielordner fest?", "Unter „Einstellungen“, „Allgemein“.", "program", "home-out", "zielordner speicherort ausgabe"],
    ["Wie rechnet DubSplice nur nachts?", "Unter „Einstellungen“, „Rechnen“, „Nur zu bestimmten Zeiten“.", "program", "hours", "nacht zeit langsam rechner strom"],
    ["Wird meine Grafikkarte wirklich genutzt?", "Unter „Einstellungen“, „Rechnen“ auf „Grafikkarte testen“ drücken. Du siehst dann, wie schnell sie ist und ob sie richtig rechnet.", "program", "gpubox", "nvidia cuda gpu grafikkarte schnell langsam spracherkennung prüfen"],
    ["Wie bekomme ich eine Nachricht aufs Handy?", "Unter „Einstellungen“, „Meldungen“ ein eigenes Thema für die App ntfy eintragen. Daneben wählst du, wofür und wann.", "program", "phonebox", "handy telefon nachricht benachrichtigung ntfy"],
    ["Wie erscheinen fertige Filme von selbst in Plex, Jellyfin oder Emby?", "Unter „Einstellungen“, „Verbindungen“ den Medienserver eintragen. Nach jedem Film liest er seine Mediathek neu ein.", "program", "serverbox", "plex jellyfin emby medienserver mediathek"],
    ["Werden meine Filme irgendwohin hochgeladen?", "Nein. Gerechnet wird auf deinem Rechner. Ins Netz gehen nur Dinge, die du selbst einschaltest, zum Beispiel Titelsuche, Plakate, Übersetzung mit DeepL oder DeepSeek und Meldungen aufs Handy.", "program", "set-links", "datenschutz privat internet cloud hochladen offline"],
    ["Etwas funktioniert nicht. Wie melde ich das?", "Unter „Einstellungen“ zuerst den Selbsttest starten, dann „Fehlerbericht speichern“. Er enthält keine Filmnamen.", "program", "bugreport", "fehler problem melden bericht kaputt"],
    ["Wie wünsche ich mir eine neue Funktion?", "Unter „Einstellungen“, „Programm“ bei „Wünsche“. Dafür brauchst du den Zugangscode für Testende. Ohne ihn geht es über GitHub.", "program", "set-app", "wunsch idee vorschlag funktion entwickler"]]]
];
function showSpot(e, m) {                                     // Stelle zeigen. Ist sie noch verborgen, sagen, wann sie erscheint
  reveal(e);
  const up = !!e?.getClientRects().length && !(e.id === "past" && !e.children.length);
  banner(up ? "" : m === "adapt" ? "Diese Einstellung erscheint, sobald beide Filme gewählt sind." : m === "jobs" ? "Hier erscheinen deine fertigen Filme." : "", true);
  if (!up) return scrollTo({ top: 0 });
  e.closest("details:not([open])")?.setAttribute("open", "");
  e.scrollIntoView({ block: e.offsetHeight > innerHeight * .8 ? "start" : "center" }); e.classList.add("here"); setTimeout(() => e.classList.remove("here"), 2500);
  (e.matches("button, input, select, summary") ? e : e.querySelector("button, input, select, summary"))?.focus({ preventScroll: true });
}
let helpAt = 0;
// Skizze des Editors: fünf nummerierte Bereiche, daneben, wozu sie da sind. Die Farben sind die der Zeitleiste
const EDITOR_Q = "Wie ist der Editor aufgebaut?";
function editorMap() {
  const el = (tag, at, ...kids) => { const e = document.createElementNS(NS, tag); for (const k in at) e.setAttribute(k, at[k]); e.append(...kids); return e; };
  const box = (x, y, w, h2, cls = "m-box") => el("rect", { x, y, width: w, height: h2, rx: 2, class: cls }), no = (x, y, n) => [el("circle", { cx: x, cy: y, r: 9, class: "m-no" }), el("text", { x, y: y + 4, class: "m-num" }, String(n))];
  const svg = el("svg", { viewBox: "0 0 400 236", class: "editor-map", "aria-hidden": "true" }, box(4, 4, 150, 104, "m-pic"), box(160, 4, 106, 104), box(166, 10, 94, 34, "m-de"), box(166, 50, 94, 52, "m-card"), box(272, 4, 124, 104), box(330, 9, 61, 14, "m-go"), box(278, 30, 112, 9, "m-line"), box(278, 44, 112, 9, "m-line"), box(278, 58, 112, 9, "m-line"),
    box(4, 118, 392, 24, "m-strip"), box(4, 150, 118, 34, "m-de"), box(122, 150, 46, 34, "m-en"), box(168, 150, 150, 34, "m-de"), box(318, 150, 22, 34, "m-sil"), box(340, 150, 56, 34, "m-de"), box(4, 190, 392, 16, "m-wave"), box(4, 210, 392, 16, "m-wave"),
    ...[[88, 0], [206, 1], [330, 0]].map(([x, now]) => el("path", { d: `M${x - 7} 132h14v10h-5l-2 4l-2 -4h-5z`, class: now ? "m-now" : "m-flag" })), ...no(79, 56, 1), ...no(213, 76, 2), ...no(334, 88, 3), ...no(303, 16, 4), ...no(60, 167, 5));
  return h("figure", { className: "editor-fig" }, svg, h("ol", {}, ...["Das Bild mit dem neuen Ton", "Das gewählte Stück. Fällt dort etwas auf, steht die Frage gleich darunter", "Was sich ändern lässt, daneben die Listen für den ganzen Film", "„Film erstellen“, wenn alles passt", "Die Zeitleiste: blau die Synchronfassung, rot das Original, gelb Stille. Fähnchen zeigen, was du anhören solltest"].map(t => h("li", {}, t))));
}
function helpItem(x, open, group) {
  const go = () => { $("help").close(); const e = $(x.t); openMode(modeOf(e) || x.m); if (x.m === "adapt" && e?.closest(".fs")) openTab($(e.closest(".fs").getAttribute("aria-labelledby"))); showSpot(e, x.m); };
  return h("li", {}, h("details", { open }, h("summary", {}, x.q, group ? h("small", { className: "soft" }, x.g) : null), x.q === EDITOR_Q ? editorMap() : null, Array.isArray(x.a) ? h("ol", {}, ...x.a.map(t => h("li", {}, t))) : h("p", {}, x.a), h("button", { type: "button", onclick: go }, "Zeig mir die Stelle")));
}
function drawHelp() {
  const ws = $("help-q").value.toLowerCase().split(/[^\p{L}\p{N}]+/u).filter(w => w.length > 2 && !/^(wie|was|ich|der|die|das|ein|eine|kann|mache|how|the|can|what)$/.test(w));
  const all = HELP.flatMap(([g, list], i) => list.map(([q, a, m, t, w]) => { const s = [tr(q), [a].flat().map(tr).join(" "), w + " " + tr(w)].map(x => x.toLowerCase()); return { g, i, q, a, m, t, n: ws.reduce((n, x) => n + (s[0].includes(x) ? 3 : s[2].includes(x) ? 2 : s[1].includes(x) ? 1 : 0), 0) }; }));
  // Beim Suchen zählen alle Themen, sonst steht rechts nur das gewählte
  const hits = ws.length ? all.filter(x => x.n).sort((a, b) => b.n - a.n).slice(0, 8) : all.filter(x => x.i === helpAt);
  $("help-topics").replaceChildren(...HELP.map(([g, list], i) => h("button", { type: "button", "aria-pressed": String(!ws.length && i === helpAt), onclick: () => { helpAt = i; $("help-q").value = ""; drawHelp(); } }, h("span", {}, g), h("span", { className: "num soft" }, String(list.length)))));
  $("help-list").replaceChildren(...hits.length ? hits.map(x => helpItem(x, x === hits[0], ws.length > 0)) : [h("li", {}, "Dazu gibt es noch keine Antwort. Versuche ein anderes Wort, zum Beispiel „leise“ oder „Ordner“.")]);
  $("help-list").scrollTop = 0;
}
const openHelp = () => { $("help-q").value = ""; helpAt = 0; drawHelp(); $("help").showModal(); $("help-q").focus(); };
$("help-q").addEventListener("input", drawHelp);
$("ask-help").addEventListener("click", openHelp);
$("help-close").addEventListener("click", () => $("help").close());
$("help").addEventListener("click", e => { if (e.target === e.currentTarget) e.currentTarget.close(); });
document.addEventListener("keydown", e => { if (e.key === "?" && !/INPUT|SELECT|TEXTAREA/.test(e.target.tagName) && !document.querySelector("dialog[open]")) { e.preventDefault(); openHelp(); } });
// ---------------------------------------------------------------- ffmpeg fehlt: auf Knopfdruck laden
function needFfmpeg() {
  const f = conf.get_ffmpeg;
  $("need-ffmpeg").hidden = false; $("ff-from").textContent = `rund ${f.mb} MB von ${f.source}, Prüfsumme wird verglichen`;
}
// NVIDIA-Karte vorhanden, Bibliotheken fehlen
function drawCuda() {
  $("cudabox").hidden = !conf.get_cuda; $("gpubox").hidden = !conf.gpu_test;
  if (conf.get_cuda) $("cu-text").textContent = `rund ${conf.get_cuda.mb} MB von ${conf.get_cuda.source}, Prüfsumme wird verglichen`;
}
$("gpu-go").addEventListener("click", async () => {
  const said = $("gpu-text"); $("gpu-go").disabled = true; $("gpu-bar").hidden = false; said.className = "soft";
  try { const r = await side("gpu_test", {}, $("gpu-bar"), said); said.textContent = r.text; said.className = r.ok ? "" : "error"; }
  catch (e) { said.textContent = e.message; said.className = "error"; }
  $("gpu-go").disabled = false; $("gpu-bar").hidden = true;
});
$("cu-get").addEventListener("click", async () => {
  const run = on => { $("cu-get").disabled = on; $("cu-stop").hidden = $("cu-bar").hidden = !on; };
  run(true);
  try { await side("get_cuda", {}, $("cu-bar"), $("cu-text")); $("cu-text").textContent = "Fertig. Ob die Karte wirklich rechnet, zeigt „Grafikkarte testen“."; $("cu-get").hidden = true; } catch (e) { $("cu-text").textContent = e.message; }
  run(false);
});
$("cu-stop").addEventListener("click", attempt(() => post("side_stop", {})));
// Eine Meldung verlangt ffmpeg: zum Knopf springen, statt ihn suchen zu lassen
async function showFfmpeg() {
  conf = await get("config");
  if (!conf.get_ffmpeg) return;
  needFfmpeg(); $("need-ffmpeg").scrollIntoView({ block: "center" }); $("ff-get").focus();
}
$("ff-get").addEventListener("click", async () => {
  $("ff-get").disabled = true; $("ff-busy").hidden = false; $("ff-error").textContent = "";
  try { await side("get_ffmpeg", {}, $("ff-bar"), $("ff-text")); conf = await get("config"); $("need-ffmpeg").hidden = true; drawGuide(); }
  catch (e) { $("ff-error").textContent = e.message; }
  $("ff-get").disabled = false; $("ff-busy").hidden = true;
});
// ---------------------------------------------------------------- Einstieg mit einem Beispielfilm: Der Text folgt dem, was gerade geschieht
let tour1 = JSON.parse(sessionStorage.getItem("guide") || "null");
function drawGuide(s) {
  const box = $("guide"), say = (t, x, ...b) => { if (box.dataset.step === t && !box.hidden) return; box.dataset.step = $("guide-title").textContent = t; $("guide-text").textContent = x; $("guide-row").replaceChildren(...b); box.hidden = false; };
  const btn = (t, fn, cls = "quiet") => h("button", { type: "button", className: cls, onclick: attempt(fn) }, t), end = btn("Einstieg beenden", async () => { tour1 = null; sessionStorage.removeItem("guide"); localStorage.setItem("guide", "off"); box.hidden = true; applySetup(); });
  const first = !tour1 && conf.fresh && !conf.get_ffmpeg && !conf.problem && localStorage.getItem("guide") !== "off";
  if (!tour1 && !first) { box.hidden = true; return; }
  if (first) return say("Neu hier?", "Probiere DubSplice mit einem Beispielfilm aus, eine Minute lang und künstlich erzeugt. In der Synchronfassung fehlt eine Szene, und sie läuft schneller. Es dauert etwa zwei Minuten.", btn("Beispiel starten", startSample, "primary"), btn("Einrichtung öffnen", () => wizard(0)), btn("Nein, danke", async () => { localStorage.setItem("guide", "off"); box.hidden = true; }));
  const job = s?.jobs.find(j => j.ref === tour1.en.split(/[\\/]/).pop());
  if (!job) return say("1. Zwei Fassungen, ein Film", "Oben steht der Film mit dem guten Bild, darunter die Fassung, deren Ton du haben willst. Bei eigenen Filmen wählst du beides selbst. Die Einstellungen passen meistens. Klicke unten auf „Film erstellen“.", end);
  if (s.pending?.kind === "review") return say("2. Kontrolle vor dem Erstellen", "Die Zeile „Ergebnis“ zeigt, was im fertigen Film läuft: blau die Synchronfassung, rot das Original, wo eine Szene fehlt. Gelbe Fähnchen zeigen, was du anhören solltest. Dann „Film erstellen“.", end);
  if (job.status === "läuft" || job.status === "wartet") return say("DubSplice arbeitet", "Es vergleicht Bild und Ton beider Fassungen, gleicht das Tempo an und sucht, was fehlt. Bei einem ganzen Film dauert das einige Minuten.", end);
  if (job.status === "fertig") return say("3. Fertig", "Die Szene, die in der Synchronfassung fehlt, läuft jetzt mit Originalton. Unter „Fertig“ kannst du den Film ansehen, die Note des Dub Doctors lesen und einzelne Stellen nachbessern. Jetzt bist du mit einem eigenen Film dran.", btn("Beispiel wieder löschen", async () => {
    await post("remove", { job: job.id }).catch(() => {}); await post("sample_drop"); tour1 = null; sessionStorage.removeItem("guide"); localStorage.setItem("guide", "off"); box.hidden = true; applySetup(); await poll(); await drawPast(); openMode("adapt"); }, "primary"), end);
  return say("Das hat nicht geklappt", "Der Beispielfilm ließ sich nicht anpassen. Der Selbsttest unter „Einstellungen“ zeigt, woran es liegt.", end);
}
async function startSample() {
  const box = $("guide"); openMode("adapt"); box.hidden = false; $("guide-title").textContent = "Beispielfilm";
  $("guide-text").textContent = "Der Beispielfilm wird erzeugt …"; $("guide-row").replaceChildren();
  const bar = h("progress", { max: 1, value: 0 }), t = h("span", {}), r = await side("sample", {}, bar, t);
  lang.en = "en"; lang.de = "de"; await choose("en", r.en); await choose("de", r.de); $("out_dir").value = pick.en.dir; summary();      // bleibt beisammen und lässt sich ganz löschen
  tour1 = { en: r.en }; sessionStorage.setItem("guide", JSON.stringify(tour1)); box.dataset.step = ""; drawGuide();
}
for (const [l, on] of [["de", !ENGLISH], ["en", ENGLISH]]) for (const p of ["ui-", "wz-"]) {
  $(p + l).setAttribute("aria-pressed", on);
  $(p + l).addEventListener("click", () => { if (on) return; if (p === "wz-") sessionStorage.setItem("wizard", "0"); localStorage.setItem("ui", l); location.reload(); });
}
// ---------------------------------------------------------------- Einrichtung in fünf Schritten. Gespeichert wird mit jedem „Weiter“, geladen nur auf Knopfdruck
const wzPages = [...document.querySelectorAll("#wz-body > section")], WZ_STEPS = ["Darstellung", "Programmteile", "Sprache und Ordner", "Filmdaten", "Fertig"];
let wzAt = 0, wzNow = {}, wzStock = "";
async function wizard(at = 0) {
  conf = await get("config");
  $("wz-lang").replaceChildren(...conf.langs.map(([c, n]) => h("option", { value: c, selected: c === (conf.home.lang || conf.settings.adj_lang) }, n)));
  $("wz-out").value = conf.home.out; $("wz-stock").value = wzStock = ""; $("wz-theme").value = $("theme").value; for (const r of document.querySelectorAll("[name=wz-view]")) r.checked = r.value === (localStorage.getItem("look") || (conf.home.seen ? "pro" : "simple"));
  $("wz-auto").checked = conf.titles.auto; $("wz-poster").checked = conf.titles.poster; $("wz-imdb").checked = conf.titles.imdb; $("wz-key-said").textContent = "";
  await wzShow(at); if (!$("wizard").open) $("wizard").showModal(); $("wz-title").focus();
}
async function wzShow(at) {
  wzNow = await get("setup"); wzAt = at; $("wz-error").textContent = "";
  wzPages.forEach((p, i) => { p.hidden = i !== at; });
  $("wz-title").textContent = wzPages[at].dataset.title;
  $("wz-steps").replaceChildren(...wzPages.map((p, i) => h("li", { className: i < at ? "done" : "" , ...i === at ? { "aria-current": "step" } : {} }, WZ_STEPS[i])));
  const last = at === wzPages.length - 1;
  $("wz-back").hidden = !at; $("wz-end").hidden = !last || !!wzNow.problem; $("wz-later").hidden = last;
  $("wz-next").textContent = !last ? "Weiter" : wzNow.problem ? "Fertig" : "Beispiel ausprobieren";
  $("wz-try").hidden = !!wzNow.problem;
  if (at === 1) wzParts();
  $("wz-places").textContent = wzNow.places.length ? `Schon eingelesen: ${wzNow.places.join(", ")}` : "";
  wzKey();
  if (last) $("wz-sum").replaceChildren(...[["Sprache", conf.langs.find(l => l[0] === $("wz-lang").value)?.[1]], ["Fertige Filme", wzNow.out || "Neben dem Film mit dem guten Bild"],
    ["Sammlung", wzStock ? `${wzStock} (wird jetzt eingelesen)` : wzNow.places.join(", ") || "Keine"], ["Titel nachschlagen", wzNow.auto ? "Ja" : "Nein"], ["Filmplakate", wzNow.poster && wzNow.keys.includes("tmdb") ? "Ja" : "Nein"],
    ["Filmliste von IMDb", wzNow.imdb_ready ? "Geladen" : wzNow.imdb ? "Wird im Hintergrund geladen" : "Nein"], ...wzNow.problem ? [["Es fehlt noch", "ffmpeg"]] : []].flatMap(([k, v]) => [h("dt", {}, k), h("dd", {}, v)]));
}
function wzKey() { const on = wzNow.keys.includes("tmdb"); $("wz-key").value = ""; $("wz-key").placeholder = on ? "gespeichert" : "nicht hinterlegt"; $("wz-poster").disabled = !on; if (!on) $("wz-poster").checked = false; }
function wzParts() {
  const load = (path, what) => h("button", { type: "button", className: "primary", onclick: async e => {
    e.currentTarget.disabled = $("wz-next").disabled = $("wz-back").disabled = true; $("wz-busy").hidden = false; $("wz-error").textContent = "";
    try { await side(path, {}, $("wz-bar"), $("wz-text")); conf = await get("config"); $("need-ffmpeg").hidden = !conf.get_ffmpeg; drawCuda(); } catch (x) { $("wz-error").textContent = x.message; }
    $("wz-busy").hidden = true; $("wz-next").disabled = $("wz-back").disabled = false; wzNow = await get("setup"); wzParts();
  } }, what);
  const part = (ok, name, text, ...more) => h("li", { className: ok ? "ok" : "open" }, h("div", {}, h("strong", {}, name), h("span", { className: "soft" }, text)), ...more);
  $("wz-parts").replaceChildren(
    wzNow.ffmpeg ? part(false, "ffmpeg fehlt", `Damit liest und schreibt DubSplice Filme. Rund ${wzNow.ffmpeg.mb} MB von ${wzNow.ffmpeg.source}, Prüfsumme wird verglichen.`, load("get_ffmpeg", "ffmpeg laden"))
      : part(!wzNow.problem, "ffmpeg", wzNow.problem || "Ist da. Damit liest und schreibt DubSplice Filme."),
    wzNow.cuda ? part(false, "NVIDIA-Unterstützung", `Optional. Die Spracherkennung läuft damit viel schneller. Rund ${wzNow.cuda.mb} MB von ${wzNow.cuda.source}, es gilt deren Lizenz.`, load("get_cuda", "Laden")) : "",
    part(true, "Grafikeinheit und Spracherkennung", "Darum kümmert sich DubSplice selbst. Ein Modell für die Spracherkennung lädt es erst, wenn du sie zum ersten Mal brauchst."));
}
async function wzSave() {
  if (wzAt === 2) {
    if ($("wz-stock").value.trim()) { wzStock = (await get("browse", { path: $("wz-stock").value.trim() })).path; }
    else wzStock = "";
    await post("setup", { lang: $("wz-lang").value, out: $("wz-out").value });
  }
  if (wzAt === 3) await post("setup", { auto: $("wz-auto").checked, poster: $("wz-poster").checked, imdb: $("wz-imdb").checked });
}
const wzTry = fn => async () => { try { $("wz-error").textContent = ""; await fn(); } catch (e) { $("wz-error").textContent = e.message; } };
// Schließen in jedem Fall: nicht noch einmal von selbst öffnen, und was gespeichert ist, gleich in der Seite zeigen
async function wzClose() { setView(document.querySelector("[name=wz-view]:checked").value); await post("setup", { seen: true }); $("wizard").close(); conf = await get("config"); applySetup(); }
async function wzDone(sample) { await wzClose(); await attempt(wzStart)(sample); }
async function wzStart(sample) {
  if (sample) await startSample();
  if (wzStock) { openMode(sample ? "adapt" : "collection"); $("sk-folder").value = wzStock; const run = stock("read", r => { $("sk-result").replaceChildren(h("p", {}, r.text)); drawPlaces(); }); if (!sample) await run; }
  else if (conf.titles.imdb && !conf.titles.ready) await post("titles", { what: "imdb", on: true });
}
function applySetup() {
  if (!pick.en && !pick.de) { lang.en = conf.settings.ref_lang; lang.de = conf.settings.adj_lang; drawLanes(); }
  $("titles-auto").checked = conf.titles.auto; $("titles-imdb").checked = conf.titles.imdb; $("titles-poster").checked = conf.titles.poster; $("home-out").value = conf.home.out; $("ti-form").value = conf.tidy_template; tracksForm(); drawTools().catch(e => { $("tl-recent").textContent = e.message; }); tidyForm(); if (conf.tidy_template) $("ti-form").closest("details").open = true; drawKeys();
  if (conf.home.there) for (const id of ["fo-out", "sk-out"]) if (!$(id).value) $(id).value = conf.home.out;
}
$("wz-open").addEventListener("click", attempt(() => wizard()));
$("wz-theme").addEventListener("change", () => setTheme($("wz-theme").value));
$("wz-back").addEventListener("click", wzTry(() => wzShow(wzAt - 1)));
$("wz-next").addEventListener("click", wzTry(async () => { if (wzAt === wzPages.length - 1) return wzDone(!wzNow.problem); await wzSave(); await wzShow(wzAt + 1); $("wz-title").focus(); }));
$("wz-end").addEventListener("click", wzTry(() => wzDone(false)));
$("wz-later").addEventListener("click", wzTry(wzClose));
$("wizard").addEventListener("cancel", e => { e.preventDefault(); if (e.target === e.currentTarget && $("wz-busy").hidden) wzTry(wzClose)(); });
$("wz-key-save").addEventListener("click", wzTry(async () => {
  conf.keys = (await post("key", { kind: "tmdb", value: $("wz-key").value })).keys; wzNow.keys = conf.keys; wzKey();
  if (!conf.keys.includes("tmdb")) { $("wz-key-said").textContent = "Gelöscht."; return; }
  const r = await post("key_test", { kind: "tmdb" }); $("wz-key-said").textContent = r.text; $("wz-poster").checked = r.ok;
}));
$("home-out").addEventListener("change", attempt(async () => { await post("setup", { out: $("home-out").value }); conf = await get("config"); applySetup(); }));
// Hell, dunkel oder wie das System
function setTheme(t) {
  if (t) { localStorage.setItem("theme", t); document.documentElement.dataset.theme = t; } else { localStorage.removeItem("theme"); delete document.documentElement.dataset.theme; }
  $("theme").value = t; dispatchEvent(new Event("theme"));
}
$("theme").value = document.documentElement.dataset.theme || "";
$("theme").addEventListener("change", () => setTheme($("theme").value));
$("ui-theme").addEventListener("click", () => setTheme((document.documentElement.dataset.theme || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light")) === "dark" ? "light" : "dark"));
// Tasten und Ansicht merkt sich der Browser je Adresse. Damit sie auch in einem anderen Browser und auf einem anderen Port gelten, liegen sie zusätzlich in DubSplice
const LOOK = ["keys", "lanes", "nobar", "split", "novu", "editorplay", "captions", "theme", "look", "ui", "view", "past", "favtools", "trackorder", "dots", "tidy"];
async function sameLook() {
  const { look } = await get("look"); if (!look) return false;
  const here = Object.fromEntries(LOOK.map(k => [k, localStorage.getItem(k)])), more = LOOK.filter(k => here[k] !== null && !(k in look)), other = LOOK.filter(k => k in look && look[k] !== here[k]);
  for (const k of other) if (look[k] === null) localStorage.removeItem(k); else localStorage.setItem(k, look[k]);
  if (more.length) await post("look", Object.fromEntries(more.map(k => [k, here[k]])));
  let soon = null; const wait = {}, send = () => { clearTimeout(soon); soon = null; const x = { ...wait }; for (const k in wait) delete wait[k]; if (Object.keys(x).length) post("look", x).catch(() => {}); };
  const note = (k, v) => { if (!LOOK.includes(k)) return; wait[k] = v; clearTimeout(soon); soon = setTimeout(send, 400); };
  const { setItem, removeItem } = Storage.prototype;
  Storage.prototype.setItem = function (k, v) { const was = this === localStorage ? this.getItem(k) : null; setItem.call(this, k, v); if (this === localStorage && was !== String(v)) note(k, String(v)); };
  Storage.prototype.removeItem = function (k) { const was = this.getItem(k); removeItem.call(this, k); if (this === localStorage && was !== null) note(k, null); };
  addEventListener("pagehide", () => { const x = { ...wait }; if (Object.keys(x).length) fetch("/api/look", { method: "POST", keepalive: true, headers: { "X-DubSplice": KEY, "Content-Type": "application/json" }, body: JSON.stringify(x) }); });
  return other.length > 0;
}
(async () => {
  if (await sameLook().catch(() => false) && !sessionStorage.getItem("looked")) { sessionStorage.setItem("looked", "1"); return location.reload(); }          // einmal neu laden, dann gilt alles von Anfang an
  sessionStorage.removeItem("looked");
  await startEnglish(() => get("english")).catch(() => {});
  try { conf = await get("config"); }
  catch (e) { $("new").hidden = true; return banner(e.message); }
  $("version").textContent = "Version " + conf.version; $("ver").textContent = conf.version; $("ver").hidden = false;
  $("rightclick-box").hidden = conf.rightclick === null || conf.rightclick === undefined; $("rightclick").checked = !!conf.rightclick;
  if (conf.want) { openMode("compare"); $("dr-go").scrollIntoView({ block: "center" }); doctor(conf.want); }
  $("fmt").replaceChildren(...conf.formats.map(f => h("option", { value: f }, f)));
  lang.en = conf.settings.ref_lang; lang.de = conf.settings.adj_lang;
  for (const [id, list] of [["whisper_model", conf.models], ["whisper_device", conf.devices]]) $(id).replaceChildren(...list.map(([n, v]) => h("option", { value: v }, n)));
  drawView();
  for (const k of [...SELECTS, ...NUMS]) $(k).value = conf.settings[k];
  for (const k of BOXES) $(k).checked = conf.settings[k];
  $("cutter").replaceChildren(...conf.cutters.map(([k, n]) => h("option", { value: k }, n))); goalWas = conf.settings.cutter || ""; setGoal(goalWas);
  drawKeys();
  drawCuda();
  if (conf.news.new.length) { const n = newsList(conf.news.new).length; $("fresh-text").textContent = n === 1 ? "Eine Neuerung in DubSplice" : `${n} Neuerungen in DubSplice`; $("fresh").hidden = false; }
  if (conf.update_note) banner(conf.update_note);
  if (conf.get_ffmpeg) needFfmpeg(); else if (conf.problem) banner(conf.problem);
  drawGuide();
  setupRules();
  drawOwnLinks(conf.links); drawFilmInfo();
  [$("mark-good").value, $("mark-weak").value] = conf.marks; tolShow();
  $("titles-auto").checked = conf.titles.auto; $("titles-imdb").checked = conf.titles.imdb; $("titles-poster").checked = conf.titles.poster; titlesSay(conf.titles);
  $("limit").value = conf.limit || 0; $("spot").checked = !!conf.spot; $("proof-auto").checked = conf.proof_auto; $("newcomers").checked = !!conf.newcomers;
  get("proof").then(r => { const t = r.items.filter(x => x.bad); if (t.length) banner("Im Prüfsatz fiel auf: " + t.map(x => x.text).join("; ")); }).catch(() => {});
  if (conf.spot_bad?.length) banner("Bei der letzten Stichprobe fiel auf: " + conf.spot_bad.join(" "));
  $("mains").checked = conf.mains; $("update-auto").checked = conf.update_auto; newDot();
  for (const k of TELLS) $("tell-" + k).checked = conf.tell[k];
  if (conf.tell.quiet) { $("tell-quiet").checked = true; [$("tell-from").value, $("tell-to").value] = conf.tell.quiet; }
  $("anyway").addEventListener("click", attempt(async () => { await post("mains", { anyway: true }); await poll(); }));
  if (conf.hours) { $("hours").checked = true; [$("hours-from").value, $("hours-to").value] = conf.hours; }
  drawServers();
  drawLanes();
  applySetup();
  loop();
  // Beim allerersten Start von selbst, sonst nur auf Wunsch
  const again = sessionStorage.getItem("wizard"); sessionStorage.removeItem("wizard");
  if (again !== null || conf.fresh && !conf.home.seen && !tour1) await wizard();
  await sideResume();
})();
// Am 1. Januar, beim ersten Öffnen: Eine Filmklappe schlägt zu, dann steigt ein Feuerwerk. Nach ein paar Sekunden ist es vorbei, jeder Klick und jede Taste beendet es sofort
(function newYear() {
  const now = new Date(), year = now.getFullYear(); if (now.getMonth() || now.getDate() !== 1 || localStorage.getItem("newyear") === String(year)) return; const seen = () => localStorage.setItem("newyear", String(year)); setTimeout(seen, 1500);          // beim ersten Öffnen lädt die Seite sich gleich noch einmal
  const calm = matchMedia("(prefers-reduced-motion: reduce)").matches, sky = h("canvas", { "aria-hidden": "true" }), board = h("div", { className: "ny-board" }, h("i", { className: "ny-arm" }), h("i", { className: "ny-bar" }), h("div", { className: "ny-slate" }, h("small", {}, `Klappe, die ${year}ste!`), h("strong", {}, "Frohes neues Jahr!"), h("small", {}, "Wünscht DubSplice")));
  const room = h("div", { className: "newyear" + (calm ? " calm" : ""), role: "status" }, sky, board), pen = sky.getContext("2d"), sparks = [], born = performance.now(); let on = true, next = 900;
  const end = () => { if (!on) return; on = false; seen(); removeEventListener("pointerdown", end, true); removeEventListener("keydown", end, true); room.classList.add("gone"); setTimeout(() => room.remove(), 500); };
  addEventListener("pointerdown", end, true); addEventListener("keydown", end, true); document.body.append(room); setTimeout(end, calm ? 4000 : 8000); if (calm) return;
  const burst = () => { const x = sky.width * (.1 + .8 * Math.random()), y = sky.height * (.1 + .4 * Math.random()), hue = Math.random() * 360, n = 70, r = sky.width / 300 * (.8 + Math.random()); for (let k = 0; k < n; k++) { const a = k / n * Math.PI * 2, f = r * (.55 + .45 * Math.random()); sparks.push({ x, y, u: Math.cos(a) * f, w: Math.sin(a) * f, hue: hue + 40 * Math.random(), life: 1 }); } };
  const draw = t => { if (!room.isConnected) return; const at = t - born; if (sky.width !== innerWidth) { sky.width = innerWidth; sky.height = innerHeight; }
    if (on && at > next && at < 6800) { burst(); next = at + 180 + 320 * Math.random(); }
    pen.clearRect(0, 0, sky.width, sky.height);
    for (let k = sparks.length; k--;) { const s = sparks[k]; s.x += s.u; s.y += s.w; s.u *= .985; s.w = s.w * .985 + .035; s.life -= .012; if (s.life <= 0) { sparks.splice(k, 1); continue; } pen.fillStyle = `hsla(${s.hue} 95% 60% / ${s.life})`; pen.beginPath(); pen.arc(s.x, s.y, 1 + 2 * s.life, 0, 7); pen.fill(); }
    requestAnimationFrame(draw); };
  requestAnimationFrame(draw);
})();
