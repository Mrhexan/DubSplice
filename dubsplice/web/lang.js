// Englische Oberfläche. Das Programm spricht Deutsch, übersetzt wird beim Anzeigen: Jeder Text, der auf der Seite erscheint, wird in en.json nachgeschlagen.
// {} steht dort für einen veränderlichen Teil. Was fehlt, bleibt deutsch. Dateinamen, Notizen, Mitschriften und das Protokoll werden nie angefasst.
const { ENGLISH, startEnglish, learnWords, tr } = (() => {        // gekapselt: app.js hat eigene Namen
const UI = localStorage.getItem("ui") || (navigator.language || "de").slice(0, 2).toLowerCase();
const ENGLISH = UI !== "de";
let words = null, shapes = [], rules = [], memory = new Map();

function learnWords(d) {
  words = new Map(Object.entries(d.words));
  const safe = t => t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  shapes = [...words].filter(([k]) => k.includes("{}")).map(([k, v]) => ({ size: k.replaceAll("{}", "").length, re: new RegExp("^" + k.split("{}").map(safe).join("([^]+?)") + "$"), en: v })).sort((a, b) => b.size - a.size);
  rules = d.rules.map(([p, en]) => ({ re: new RegExp("^" + p + "$", "i"), en }));
}
// Zahlen auf englische Art: 1,5 -> 1.5
const digits = t => t.replace(/(\d),(\d{1,2})(?!\d)/g, "$1.$2");
const FILE = /\.(mkv|avi|mp4|m4v|mov|srt|idx|sup|ts|m2ts|mpe?g|vob|iso|json|flac|ac3|eac3|dts|wav|mp3|m4a|mka|html|zip|nfo)$/i;
// Kurze Muster wie „{} zu {}“ träfen sonst auch Filmtitel: Dort dürfen nur Zahlen, Zeiten und bekannte Wörter stehen
const plain = x => /^[\d\s:.,%–−+-]+$/.test(x) || words.has(x.trim());
// Ein {} soll nicht über mehrere Sätze oder Befunde reichen: Die werden einzeln übersetzt
const far = /; |[.!?] [A-ZÄÖÜ]/;
function lookUp(t, deep, wide) {
  if (words.has(t)) return words.get(t);
  if (t.endsWith(".") && words.has(t.slice(0, -1))) return words.get(t.slice(0, -1)) + ".";
  if (/^[\d\s:.,%–−+-]+$/.test(t)) return digits(t);
  const time = /^(.{3,}?) ([\d:.,]+)$/.exec(t);          // „Deutsch 0:57:12“
  if (time && words.has(time[1])) return `${words.get(time[1])} ${digits(time[2])}`;
  for (const r of rules) {                      // Befunde des Dub Doctors: {n} ist die Zahl, (s) die Mehrzahl
    const m = r.re.exec(t);
    if (!m) continue;
    const g = m.slice(1).map(x => x === undefined ? "" : part(x, deep + 1)), n = /^ein(e|er|mal)?$/i.test(m[1] || "") ? "1" : g[0] || "";
    return r.en.replace(/\{(\w)\}/g, (_, k) => k === "n" ? n : g[+k]).replaceAll("(s)", n === "1" ? "" : "s");
  }
  for (const s of shapes) {
    if (s.size > t.length || s.size < 3) continue;
    const m = s.re.exec(t);
    if (!m || s.size < 9 && !m.slice(1).every(plain) || !wide && m.slice(1).some(x => far.test(x))) continue;
    let k = 0;
    return s.en.replace(/\{(\d?)\}/g, (_, i) => part(m[i === "" ? ++k : +i + 1], deep + 1));
  }
  return null;
}
const known = (t, deep) => lookUp(t, deep + 1) !== null;
// Derselbe Satz mit oder ohne Punkt am Ende
const dot = (t, deep) => t.endsWith(".") ? (e => e === null ? null : e + ".")(lookUp(t.slice(0, -1), deep)) : (e => e === null ? null : e.replace(/\.$/, ""))(lookUp(t + ".", deep));
function part(t, deep) {
  if (deep > 8 || !t) return t || "";
  const m = /^(\s*)([^]*?)(\s*)$/.exec(t), x = m[2];
  if (!x) return t;
  let r = lookUp(x, deep) ?? dot(x, deep);
  if (r === null) {                             // „Ursache: …“, „(3 von 5 …)“
    const head = /^([^:.]{2,60}):\s([^]+)$/.exec(x), box = /^([(:,]\s?)([^]+?)(\)?)$/.exec(x), e = head && (lookUp(head[1] + ":", deep + 1) ?? (known(head[1], deep) && lookUp(head[1], deep + 1) + ":"));
    if (e) r = `${e} ${part(head[2], deep + 1)}`;
    else if (box) r = box[1] + part(box[2], deep + 1) + box[3];
  }
  if (r === null && !FILE.test(x)) {            // mehrere Sätze oder eine Aufzählung: Stück für Stück
    for (const [cut, glue, all] of [[/(?<=[.!?]) (?=[A-ZÄÖÜ„\d])/, " "], [/; /, "; "], [/(?<=:) (?=[A-ZÄÖÜ„\d])/, " "], [/, /, ", "], [/ und /, " and ", true]]) {
      const bits = x.split(cut);
      if (bits.length < 2) continue;
      const out = bits.map(b => lookUp(b, deep + 1) ?? dot(b, deep + 1));
      if (all ? out.every(e => e !== null) : out.some(e => e !== null)) { r = bits.map((b, i) => out[i] ?? part(b, deep + 1)).join(glue); break; }
    }
  }
  return m[1] + (r ?? lookUp(x, deep, true) ?? digits(x)) + m[3];
}
function tr(t) {
  if (!words || !t || !/[A-Za-zÄÖÜäöüß\d]/.test(t)) return t;
  if (!memory.has(t)) { if (memory.size > 5000) memory.clear(); memory.set(t, part(t.replace(/\s+/g, m => m.includes("\n") ? "\n" : m), 0)); }
  return memory.get(t);
}
const KEEP_OUT = "#log, textarea, .talk dd, .raw, [data-own], script, style", ATTR = ["title", "label", "placeholder", "aria-label", "aria-description", "alt"], done = new WeakMap();
function put(node) {
  if (node.nodeType === 3) {
    if (done.get(node) === node.data || node.parentElement?.closest(KEEP_OUT)) return;
    const e = tr(node.data);
    done.set(node, e);
    if (e !== node.data) node.data = e;
  } else if (node.nodeType === 1 && !node.closest(KEEP_OUT)) {
    for (const a of ATTR) attr(node, a);
    for (const c of node.childNodes) put(c);
  }
}
function attr(e, a) {
  const v = e.getAttribute(a);
  if (!v) return;
  const seen = done.get(e) || {};
  if (seen[a] === v) return;
  const t = tr(v);
  done.set(e, { ...seen, [a]: t });
  if (t !== v) e.setAttribute(a, t);
}
async function startEnglish(load) {
  if (!ENGLISH) return;
  learnWords(await load());
  document.documentElement.lang = "en";
  put(document.body);
  new MutationObserver(ms => { for (const m of ms) { if (m.type === "childList") m.addedNodes.forEach(put); else if (m.type === "characterData") put(m.target); else attr(m.target, m.attributeName); } })
    .observe(document.body, { childList: true, characterData: true, attributes: true, attributeFilter: ATTR, subtree: true });
  const head = document.querySelector("title");
  new MutationObserver(() => { const t = tr(document.title); if (t !== document.title) document.title = t; }).observe(head, { childList: true });
  for (const k of ["confirm", "prompt", "alert"]) { const old = window[k].bind(window); window[k] = (t, ...a) => old(tr(String(t)), ...a); }
}
return { ENGLISH, startEnglish, learnWords, tr };
})();
