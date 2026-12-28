// The page around the PLC: IO, screens, live program, watch table, trend and the 'why' search.
(async () => {
"use strict";
const raw = Uint8Array.from(atob(PACKED), c => c.charCodeAt(0));
let D;
try {
  D = JSON.parse(await new Response(new Blob([raw]).stream().pipeThrough(new DecompressionStream("deflate"))).text());
} catch (e) {
  document.getElementById("main").textContent = "This browser is too old for this page. Use a current Chrome, Edge, Firefox or Safari.";
  return;
}
const P = makePlc(D), F = P.F, S = P.S, DT = D.dt, TY = D.types, BL = D.blocks;
const $ = id => document.getElementById(id);
const h = (tag, props, ...kids) => {
  const e = document.createElement(tag);
  for (const k in props || {}) {
    const v = props[k];
    if (v === null || v === undefined || v === false) continue;
    if (k.startsWith("on")) e.addEventListener(k.slice(2), v); else if (k === "class") e.className = v; else if (k in e && k !== "list" && typeof v !== "string") e[k] = v; else e.setAttribute(k, v === true ? "" : v);
  }
  e.append(...kids.flat(9).filter(x => x !== null && x !== undefined && x !== false));
  return e;
};
const s = (tag, props, ...kids) => {
  const e = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const k in props || {}) if (props[k] !== null && props[k] !== undefined) e.setAttribute(k, props[k]);
  e.append(...kids.flat().filter(x => x !== null && x !== undefined));
  return e;
};

// ---------- names and values ----------
const sizes = [];
const size = t => sizes[t] ?? (sizes[t] = TY[t][0] === "o" ? TY[t][2].reduce((a, m) => Math.max(a, m[1] + size(m[2])), 0) : TY[t][0] === "a" ? (TY[t][3] || 0) * TY[t][5] : TY[t][0] === "y" ? D.sys.length : 1);
const quote = (n, first) => first ? D.unit ? n : `"${n}"` : /^[A-Za-z_]\w*$/.test(n) ? n : `"${n}"`;
const roots = D.roots.map(([kind, name, at, t]) => ({ kind, name, at, t, z: at + size(t) })).concat(BL.flatMap(b => [["temp", b.tb, b.t]].concat(b.k === "FB" ? [] : [[D.unit === b.n ? "db" : "temp", b.db, b.d]]).filter(x => size(x[2])).map(([kind, at, t]) => ({ kind, name: b.n, at, t, z: at + size(t) })))).sort((a, b) => a.at - b.at);
const SYSNAME = D.sys.map(x => x.toUpperCase());
const rootName = r => r.kind === "temp" ? r.name : r.kind === "abs" ? r.name : r.kind === "hmi" ? r.name : D.unit && r.name === D.unit ? "" : D.unit && r.name.startsWith("inout ") ? r.name.slice(6) : quote(r.name, true);
function find(at) {          // {n: full name, t: type, r: root} of the value at this place
  let lo = 0, hi = roots.length - 1, r = null;
  while (lo <= hi) { const m = lo + hi >> 1; if (roots[m].at <= at) { r = roots[m]; lo = m + 1; } else hi = m - 1; }
  if (!r || at >= r.z) return null;
  let t = r.t, off = at - r.at, n = rootName(r), note = "", sec = "";
  for (;;) {
    const T = TY[t];
    if (T[0] === "o") {
      const m = T[2].find(m => off >= m[1] && off < m[1] + size(m[2]));
      if (!m) return null;
      n += (n ? "." : "") + quote(m[0]); off -= m[1]; t = m[2]; note = m[3]; sec = m[4];
    } else if (T[0] === "a") {
      const i = Math.floor(off / T[5]);
      n += `[${T[2] + i}]`; off -= i * T[5]; t = T[4];
    } else if (T[0] === "y") return { n: n + "." + SYSNAME[off], t: -1, k: off === 1 || off === 3 ? "t" : off === 11 || off === 12 ? "i" : "b", r, note, y: at - off, f: SYSNAME[off] };
    else return { n, t, k: T[0], r, note, sec };
  }
}
const ioAt = new Map(D.io.map(x => [x.p, x]));
const kindAt = at => (ioAt.get(at) || find(at) || {}).k;
const time = ms => { const a = Math.abs(ms); return a < 1000 ? `${Math.round(ms)} ms` : a < 60000 ? `${+(ms / 1000).toFixed(a < 10000 ? 1 : 1)} s` : `${ms < 0 ? "-" : ""}${Math.floor(a / 60000)} min ${Math.floor(a % 60000 / 1000)} s`; };
const show = (v, k) => {
  if (k === "b") return v ? "TRUE" : "FALSE";
  if (k === "s" || typeof v === "string") return `'${v}'`;
  if (v !== v) return "-";
  if (k === "t") return time(v);
  if (k === "r" || k === "l") return Number.isInteger(v) && Math.abs(v) < 1e7 ? v.toFixed(1) : String(+v.toPrecision(5));
  return String(v);
};
const get = (at, k) => k === "s" ? S[at] : F[at];
const range = t => t >= 0 && TY[t][0] === "i" ? TY[t][2] : [];
function read(text, k, t) {        // what somebody typed, or null
  text = String(text).trim();
  if (k === "s") return text.replace(/^'(.*)'$/, "$1").slice(0, (t >= 0 && TY[t][3]) || 254);
  if (k === "b") return /^(1|true|on)$/i.test(text) ? 1 : /^(0|false|off)$/i.test(text) ? 0 : null;
  if (k === "t") { const m = /^(?:t#)?(-?[\d.]+)\s*(ms|s|m|min|h)?$/i.exec(text); return m ? Math.round(m[1] * ({ ms: 1, s: 1000, m: 6e4, min: 6e4, h: 36e5 }[(m[2] || "ms").toLowerCase()])) : null; }
  if (/^16#[0-9a-f]+$/i.test(text)) text = parseInt(text.slice(3), 16);
  const v = Number(String(text).replace(",", "."));
  if (text === "" || !isFinite(v)) return null;
  if (k === "i") { const [lo, hi] = range(t); const r = Math.round(v); return lo !== undefined && (r < lo || r > hi) ? null : r; }
  return k === "r" ? Math.fround(v) : v;
}

// ---------- running ----------
let n = 0, end = 0, running = false, speed = 1, debt = 0, real = 1, error = null, before = null, seen = null;
let events = [], snaps = [], force = new Map(), gap = 1;
const driven = new Map();
D.rules.forEach((r, i) => { if (!r.s) for (const a of r.w) driven.set(a, i); });
const CAP = Math.max(20, Math.min(1500, Math.floor(6e7 / (D.size * 8 + D.texts.length * 40 + 200))));
const put = (at, v) => { typeof v === "string" ? S[at] = v : F[at] = v; };
const act = e => { if (e[1] === "set") put(e[2], e[3]); else if (e[1] === "force") { if (e[3] === null) force.delete(e[2]); else force.set(e[2], e[3]); } else if (e[1] === "rule") P.off[e[2]] = e[3]; };
let cursor = 0;                    // first event that hasn't been done
function prepare() {
  if (n % gap === 0 && !(snaps.length && snaps[snaps.length - 1].n >= n)) {
    snaps.push({ n, st: P.save(), force: new Map(force), off: P.off.slice(), cursor });
    if (snaps.length > CAP) { snaps = snaps.filter((x, i) => i % 2 === 0); gap *= 2; }
  }
  while (cursor < events.length && events[cursor][0] <= n) act(events[cursor++]);
  if (P.machine) { P.held.clear(); for (const a of force.keys()) P.held.add(a); P.machine(DT); }
  for (const [a, v] of force) put(a, v);
}
const runOnce = () => P.unit ? P.unit(DT) : P.run(DT);
function scan(watch) {             // one scan. Returns false when the PLC stopped
  prepare();
  if (watch) before = P.save();
  if (watch && view.no >= 0) {
    const r = P.watched(DT, view.no, view.b, view.k);
    seen = r;
    error = r.error;
  } else try { runOnce(); error = null; } catch (e) { if (!(e instanceof P.Stop)) throw e; error = e; }
  n++;
  end = Math.max(end, n);
  if (error) { running = false; stopped(); return false; }
  return true;
}
function change(kind, a, v) {      // something you did: happens before the next scan, and is kept for rewind and for the test
  if (error) return;
  if (n < end) { events.length = cursor; snaps = snaps.filter(x => x.n <= n); end = n; trimTrend(); }
  events.push([n, kind, a, v]);
  act(events[events.length - 1]);
  cursor = events.length;
  dirty = true;
}
const setValue = (at, v) => error || change(driven.has(at) && !P.off[driven.get(at)] ? "force" : "set", at, v);
function goto(to) {
  to = Math.max(0, Math.min(to, end));
  let x = snaps[0];
  for (const y of snaps) if (y.n < to || !x) x = y;
  if (!x) return;
  P.load(x.st); force = new Map(x.force); P.off.length = 0; P.off.push(...x.off); cursor = x.cursor; n = x.n; error = null; $("stop").hidden = true;
  const keepEnd = end;
  while (n < to) if (!scan(n === to - 1)) break;
  if (n === 0) { before = null; seen = null; }
  end = keepEnd; dirty = true;
}
function reset() {
  P.reset(); n = end = 0; events = []; snaps = []; force = new Map(); gap = 1; cursor = 0; error = null; before = seen = null; debt = 0; P.off.length = 0; D.rules.forEach((r, i) => { P.off[i] = r.on ? 0 : 1; });
  $("stop").hidden = true; for (const w of watch) w.y = []; trendFrom = 0; dirty = true;
}
function stopped() {
  let where = "", go = null;
  if (before) { P.load(before); const r = P.watched(DT, -1); const m = r.log[r.log.length - 1] && r.log.reduce((a, x) => x.t ? a : x, null) || r.log[r.log.length - 1]; if (m) { where = BL[m.no].n; const net = BL[m.no].m.find(x => x.src && error.line >= x.at && error.line < x.at + x.src.length); go = () => openBlock(m.no, m.b, net ? net.no : 0, error.line); } }
  const box = $("stop");
  box.replaceChildren(...[h("strong", null, "The PLC went to STOP. "), h("span", null, `${error.message}${where ? `, in ${where}` : ""}${error.line && !/line \d/.test(error.message) ? `, line ${error.line}` : ""}. `),
    go && h("button", { onclick: go }, "Show the line"), h("button", { onclick: () => { goto(Math.max(0, n - Math.round(1000 / DT))); running = false; } }, "Go back 1 s"), h("button", { onclick: () => { reset(); step(1); } }, "Restart the PLC")].filter(Boolean));
  box.hidden = false;
  dirty = true;
}
function step(k) { running = false; if (error) return; for (let i = 0; i < k; i++) { if (!scan(true)) break; sample(); if (paused()) break; } dirty = true; }

let last = 0, dirty = true, lastDraw = 0;
function frame(t) {
  const el = Math.min(250, t - last);
  last = t;
  if (running && !error) {
    debt += el * speed;
    const t0 = performance.now(), from = n;
    let left = Math.floor(debt / DT);
    while (left > 0) {
      const late = performance.now() - t0 > 14;
      if (!scan(left === 1 || late)) break;
      left--; debt -= DT; sample();
      if (paused()) { running = false; break; }
      if (late) { debt = Math.min(debt, DT); break; }
    }
    if (n !== from) dirty = true;
    real = real * .9 + (n - from) * DT / Math.max(1, el) * .1;
  }
  for (const f of held.splice(0)) if (!f()) held.push(f);
  if (dirty && t - lastDraw > 30) { dirty = false; lastDraw = t; draw(); }
  requestAnimationFrame(frame);
}
const held = [];

// ---------- the bar on top ----------
const speeds = [0.1, 0.5, 1, 2, 5, 10, 50];
const ui = {};
function bar() {
  ui.lamp = h("span", { class: "lamp" });
  ui.run = h("button", { class: "main", onclick: () => { if (error) return; running = !running; debt = 0; dirty = true; } }, "Run");
  ui.time = h("output", { class: "time" }, "0.0 s");
  ui.back = h("input", { type: "range", min: 0, max: 0, value: 0, "aria-label": "Go back in time", oninput: e => { running = false; goto(+e.target.value); } });
  $("bar").append(
    h("div", { class: "id" }, ui.lamp, h("h1", { title: D.name }, D.name), h("span", { class: "dim" }, D.unit ? "one block, on its own" : D.plc)),
    h("div", { class: "run" }, ui.run,
      h("button", { onclick: () => step(1), title: "One scan (key .)" }, "1 scan"),
      h("button", { onclick: () => { reset(); step(1); }, title: "Cold restart: everything back to its start value" }, "Restart"),
      h("label", { class: "sp" }, h("span", { class: "dim" }, "Speed"), h("select", { onchange: e => { speed = +e.target.value; debt = 0; } }, speeds.map(x => h("option", { value: String(x), selected: x === 1 }, `${x}x`))))),
    h("div", { class: "back" }, ui.back, ui.time),
    h("div", { class: "more" }, h("button", { onclick: saveTest }, "Copy as test"), ui.notes = h("button", { onclick: notes }, "Limits")));
  const c = D.notes.length + D.warn.length;
  if (c) ui.notes.append(h("b", { class: "count" }, String(c)));
}
function notes() {
  const list = xs => h("ul", null, xs.map(x => h("li", null, x)));
  modal("What this simulation can't do", [
    h("p", null, "It runs the code the way a PLC does, scan by scan. It doesn't know real scan times, communication, motion or PID, and it proves nothing about a safety function. The machine around it is only as good as its rules."),
    D.notes.length ? [h("h3", null, "Skipped in this program"), list(D.notes.map(([a, b]) => a + (b.length ? ` (${b.slice(0, 4).join("; ")}${b.length > 4 ? ` and ${b.length - 4} more` : ""})` : "")))] : h("p", null, "Everything in this program is simulated."),
    D.warn.length ? [h("h3", null, "Screens and machine"), list(D.warn)] : null,
    h("p", { class: "dim" }, D.disclaimer), h("p", { class: "dim" }, `Made by tiaplc ${D.version}. One scan is ${DT} ms.`)]);
}
function modal(title, kids) {
  const b = $("box");
  b.replaceChildren(h("form", { method: "dialog" }, h("header", null, h("h2", null, title), h("button", null, "Close"))), h("div", { class: "in" }, kids.flat()));
  b.showModal();
}

// ---------- inputs and outputs ----------
const ioRows = [], cards = {};
const pushy = x => x.k === "b" && /(pb|btn|button|push|pushbutton)$/i.test(x.n.replace(/(NO|NC|_)$/, "")) ;
function press(x, el) {            // momentary: on while you hold it, at least two scans
  let from = -1;
  const rest = x.idle;
  const down = e => { if (e.button) return; e.preventDefault(); if (!running) return setValue(x.p, F[x.p] ? 0 : 1); from = n; setValue(x.p, rest ? 0 : 1); el.setPointerCapture && e.pointerId !== undefined && el.setPointerCapture(e.pointerId); };
  const up = () => { if (from < 0) return; const f = from; from = -1; held.push(() => { if (running && n < f + 2) return false; setValue(x.p, rest ? 1 : 0); return true; }); };
  el.addEventListener("pointerdown", down); el.addEventListener("pointerup", up); el.addEventListener("pointercancel", up);
  el.addEventListener("keydown", e => { if ((e.key === " " || e.key === "Enter") && !e.repeat) { e.preventDefault(); e.stopPropagation(); down({ preventDefault() { }, button: 0 }); } });
  el.addEventListener("keyup", up); el.addEventListener("blur", up);
}
function ioView() {
  const box = $("io");
  let g = null, mod = null;
  for (const x of D.io) {
    if (x.g !== g) { g = x.g; mod = h("div", { class: "mod" }, h("h3", null, g)); box.append(mod); }
    let ctl;
    const led = h("i", { class: "led" });
    x.idle = F[x.p];
    if (x.w === "in" && x.k === "b") {
      ctl = h("button", { class: pushy(x) ? "push" : "slide", role: pushy(x) ? null : "switch", "aria-label": x.n }, h("i"));
      if (pushy(x)) press(x, ctl); else ctl.addEventListener("click", () => setValue(x.p, F[x.p] ? 0 : 1));
    } else if (x.w === "in" && x.k !== "s") {
      const [lo, hi] = x.r || (x.k === "t" ? [0, 60000] : [0, 100]);
      const num = h("input", { class: "num", inputmode: "decimal", "aria-label": x.n, onchange: e => { const v = read(e.target.value, x.k, x.t); if (v !== null) setValue(x.p, v); e.target.blur(); dirty = true; }, onkeydown: e => { if (e.key === "Enter") e.target.blur(); } });
      const sl = h("input", { type: "range", min: lo, max: hi, step: x.k === "r" || x.k === "l" ? (hi - lo) / 1000 : 1, "aria-label": x.n + " slider", oninput: e => setValue(x.p, x.k === "r" ? Math.fround(+e.target.value) : +e.target.value) });
      ctl = h("span", { class: "ana" }, sl, num); ctl.sl = sl; ctl.num = num;
    } else ctl = h("output", { class: "val" });
    const free = h("button", { class: "free", title: "Give it back to the machine", onclick: () => change("force", x.p, null) }, "forced");
    const row = h("div", { class: "ch" + (x.k === "b" ? "" : " wide") }, led, h("button", { class: "nm", title: x.n + (x.c ? "\n" + x.c : ""), onclick: e => pop(e.currentTarget, x.p) }, x.n, h("small", null, x.a || (TY[x.t] || [])[1] || "")), free, ctl);
    mod.append(row);
    ioRows.push({ x, row, led, ctl, free });
  }
  if (!D.io.length) box.append(h("p", { class: "hint" }, "This program has no %I or %Q tags. Use its screen, or add signals to the watch table and set them there."));
  if (D.rules.length) {
    const m = h("div", { class: "mod machine" }, h("h3", null, "Simulated machine"));
    m.append(h("p", { class: "hint" }, D.guessed ? "Guessed from the tag names, so check it. Write a machine.txt to say what your machine really does." : "What the machine does with the outputs."));
    D.rules.forEach((r, i) => {
      if (r.s) return m.append(h("p", { class: "rule" }, r.t));
      const c = h("input", { type: "checkbox", checked: true, onchange: e => change("rule", i, e.target.checked ? 0 : 1) });
      r.box = c;
      m.append(h("label", { class: "rule" }, c, h("span", null, r.t)));
    });
    box.append(m);
  }
}
function drawIo() {
  for (const { x, row, led, ctl, free } of ioRows) {
    const v = get(x.p, x.k), f = force.has(x.p);
    if (x.k === "b") led.classList.toggle("on", !!v);
    if (ctl.className === "slide") { ctl.classList.toggle("on", !!v); ctl.setAttribute("aria-checked", v ? "true" : "false"); ctl.className = "slide"; }
    ctl.toggleAttribute("data-on", !!v && x.k === "b");
    if (ctl.className === "slide") ctl.setAttribute("aria-checked", v ? "true" : "false");
    if (ctl.sl) { if (document.activeElement !== ctl.num) ctl.num.value = x.k === "t" ? time(v) : String(+(+v).toPrecision(7)); ctl.sl.value = v; }
    if (ctl.className === "val" && x.k !== "b") ctl.textContent = show(v, x.k);
    row.classList.toggle("forced", f); free.hidden = !f;
  }
  D.rules.forEach((r, i) => { if (r.box) r.box.checked = !P.off[i]; });
}

// ---------- menu for one signal ----------
function pop(el, at, k) {
  const p = $("pop"), info = find(at) || {}, x = ioAt.get(at);
  k = k || kindAt(at) || "i";
  const name = x ? x.n : info.n || "?";
  const close = () => { p.hidden = true; document.removeEventListener("pointerdown", out, true); };
  const out = e => { if (!p.contains(e.target)) close(); };
  const val = h("b", null, show(get(at, k), k));
  const field = k === "b" ? h("button", { onclick: () => { setValue(at, F[at] ? 0 : 1); close(); } }, F[at] ? "Set to FALSE" : "Set to TRUE")
    : h("form", { onsubmit: e => { e.preventDefault(); const v = read(e.target.v.value, k, info.t ?? -1); if (v === null) e.target.v.setAttribute("aria-invalid", "true"); else { setValue(at, v); close(); } } }, h("input", { name: "v", value: k === "s" ? S[at] : k === "t" ? time(F[at]).replace(" ", "") : String(F[at]), "aria-label": "New value", size: 10 }), h("button", null, "Set"));
  p.replaceChildren(h("div", { class: "who" }, h("strong", null, name), val), info.note || x && x.c ? h("p", { class: "dim" }, info.note || x.c) : "",
    h("div", { class: "acts" }, field,
      force.has(at) ? h("button", { onclick: () => { change("force", at, null); close(); } }, "Stop forcing") : k !== "s" && h("button", { onclick: () => { change("force", at, F[at]); close(); }, title: "Holds this value before every scan" }, "Force"),
      h("button", { onclick: () => { close(); why(at); } }, k === "b" ? F[at] ? "Why is it on?" : "Why is it off?" : "Where does it come from?"),
      h("button", { onclick: () => { addWatch(at); close(); } }, "Watch")));
  p.hidden = false;
  const r = el.getBoundingClientRect(), w = p.offsetWidth, hh = p.offsetHeight;
  p.style.left = Math.max(8, Math.min(innerWidth - w - 8, r.left)) + "px";
  p.style.top = (r.bottom + hh + 8 > innerHeight ? Math.max(8, r.top - hh - 6) : r.bottom + 6) + "px";
  setTimeout(() => document.addEventListener("pointerdown", out, true));
}

// ---------- screens ----------
let scr = null, scrItems = [], big = false;
const wrote = new Map();           // place -> buttons that write it
for (const c of D.screens) for (const i of c.i) {
  for (const [, acts] of i.e) for (const a of acts) if (a[0] !== "screen") (wrote.get(a[1].p) || wrote.set(a[1].p, []).get(a[1].p)).push(`${i.T || i.n} on screen ${c.n}`);
  for (const d of i.d) if (d.p === "processvalue" && !(i.s.readonly)) (wrote.get(d.t.p) || wrote.set(d.t.p, []).get(d.t.p)).push(`the field ${i.n} on screen ${c.n}`);
}
function hmiDo(acts) {
  for (const [what, t, v] of acts) {
    if (what === "screen") { const c = D.screens.find(c => c.n.toLowerCase() === t.toLowerCase()); if (c) openScreen(c); continue; }
    const [lo, hi] = range(t.t), now = get(t.p, t.k), fit = x => { if (t.k === "s") return String(x); if (t.k === "b") return x ? 1 : 0; if (t.k === "i") { x = Math.round(x); return lo === undefined ? x : Math.min(hi, Math.max(lo, x)); } return t.k === "r" ? Math.fround(x) : +x; };
    let x = now;
    const bit = b => Math.floor(now / 2 ** b) % 2;
    if (t.b !== undefined) x = what === "set" || what === "on" || what === "off" || what === "flip" ? now + ((what === "set" ? !!v : what === "on" ? 1 : what === "off" ? 0 : !bit(t.b)) - bit(t.b)) * 2 ** t.b : now;
    else if (what === "set") x = v; else if (what === "add") x = now + v; else if (what === "sub") x = now - v;
    else if (what === "on") x = 1; else if (what === "off") x = 0; else if (what === "flip") x = now ? 0 : 1;
    else if (what === "bit1") x = t.k === "b" ? 1 : now + (1 - bit(v)) * 2 ** v; else if (what === "bit0") x = t.k === "b" ? 0 : now - bit(v) * 2 ** v; else if (what === "bitx") x = t.k === "b" ? !now : now + (1 - 2 * bit(v)) * 2 ** v;
    setValue(t.p, fit(x));
  }
}
function openScreen(c) {
  scr = c;
  const pane = $("screen"), stage = h("div", { class: "stage" });
  stage.style.cssText = `width:${c.w}px;height:${c.h}px`;
  stage.style.background = c.bg;
  scrItems = c.i.map(i => {
    const tapped = i.e.filter(e => /^(Tapped|Click|Activated)$/i.test(e[0])), downs = i.e.filter(e => /^(Down|Press|KeyDown)$/i.test(e[0])), ups = i.e.filter(e => /^(Up|Release|KeyUp)$/i.test(e[0]));
    const on = tapped.length || downs.length || ups.length, pv = i.d.find(d => d.p === "processvalue"), edit = i.y === "field" && pv && !i.s.readonly;
    const el = h(on || edit ? "button" : i.y === "switch" ? "button" : "div", { class: "hi hi-" + i.y, title: null });
    if (tapped.length) el.addEventListener("click", () => tapped.forEach(e => hmiDo(e[1])));
    if (downs.length || ups.length) {
      let from = -1;
      el.addEventListener("pointerdown", e => { from = n; el.setPointerCapture(e.pointerId); downs.forEach(e => hmiDo(e[1])); });
      const up = () => { if (from < 0) return; const f = from; from = -1; held.push(() => { if (running && n < f + 2) return false; ups.forEach(e => hmiDo(e[1])); return true; }); };
      el.addEventListener("pointerup", up); el.addEventListener("pointercancel", up);
    }
    if (i.y === "switch" && pv) el.addEventListener("click", () => hmiDo([["flip", pv.t]]));
    if (edit) el.addEventListener("click", () => ask(i.n, pv.t));
    if (i.y === "slider" && pv) { const r = h("input", { type: "range", min: 0, max: 100, step: "any", oninput: e => hmiDo([["set", pv.t, +e.target.value]]) }); el.append(r); el.r = r; }
    if (i.y === "bar") el.append(el.f = h("i"));
    if (i.y === "text" || i.y === "button" || i.y === "field" || i.y === "other") el.append(el.t = h("span"));
    stage.append(el);
    return { i, el, was: "" };
  });
  const pick = D.screens.length > 1 || small() ? h("div", { class: "pick" }, small() ? h("button", { "aria-pressed": String(big), onclick: e => { big = !big; e.currentTarget.setAttribute("aria-pressed", String(big)); fitScreen(); } }, "Zoom in") : null, D.screens.length > 1 && D.screens.map(x => h("button", { "aria-pressed": x === c ? "true" : "false", onclick: () => openScreen(x) }, x.n))) : null;
  ui.wrap = h("div", { class: "panel" }, stage);
  ui.stage = stage;
  pane.replaceChildren(...[pick, ui.wrap].filter(Boolean));
  fitScreen(); dirty = true;
}
function ask(name, t) {
  const f = h("form", { class: "ask", onsubmit: e => { e.preventDefault(); const v = read(f.v.value, t.k, t.t); if (v === null) return f.v.setAttribute("aria-invalid", "true"); hmiDo([["set", t, v]]); $("box").close(); } },
    h("input", { name: "v", inputmode: t.k === "s" ? "text" : "decimal", value: t.k === "s" ? S[t.p] : String(+(+F[t.p]).toPrecision(7)), "aria-label": name }), h("button", { class: "main" }, "Enter"));
  modal(name.replace(/^Gen_/, ""), [f]); f.v.select();
}
function fitScreen() {
  if (!scr || !ui.wrap || !ui.wrap.clientWidth) return;
  const top = ui.wrap.getBoundingClientRect().top, room = Math.max(260, innerHeight - top - (innerWidth < 900 ? 84 : 24));
  const z = big ? Math.min(1, room / scr.h) : Math.min((ui.wrap.clientWidth - 24) / scr.w, room / scr.h, 1.6);
  ui.wrap.style.overflowX = big ? "auto" : "";
  ui.stage.style.transform = `scale(${z})`;
  ui.wrap.style.height = scr.h * z + 24 + "px";
  ui.stage.style.left = Math.max(12, (ui.wrap.clientWidth - scr.w * z) / 2) + "px";
}
function drawScreen() {
  for (const it of scrItems) {
    const { i, el } = it, st = { ...i.s, left: i.x, top: i.Y, width: i.w, height: i.h };
    let text = i.T, pv, tag;
    for (const d of i.d) {
      const t = d.t;
      let v = get(t.p, t.k);
      if (t.b !== undefined) v = Math.floor(v / 2 ** t.b) % 2;
      if (d.m) { const row = d.m.find(r => v >= r[0] && v <= r[1]); if (!row) continue; v = row[2]; }
      if (d.p === "processvalue") { pv = v; tag = t; } else if (d.p === "text") text = typeof v === "string" ? v : t.k === "b" ? v ? "TRUE" : "FALSE" : String(+(+v).toPrecision(7)); else st[d.p] = v;
    }
    if (i.y === "field") text = pv === undefined ? "" : typeof pv === "string" ? pv : tag.k === "b" ? pv ? "1" : "0" : tag.k === "r" || tag.k === "l" ? String(+pv.toFixed(2)) : tag.k === "t" ? time(pv) : String(pv);
    const key = JSON.stringify(st) + text + pv;
    if (key === it.was) continue;
    it.was = key;
    const c = el.style, u = x => x + "px";
    c.left = u(st.left); c.top = u(st.top); c.width = u(Math.max(0, st.width)); c.height = u(Math.max(0, st.height));
    c.display = st.visible === 0 || st.visible === false ? "none" : "";
    if (st.backcolor) { c.backgroundColor = st.backcolor; if (i.y === "button") c.backgroundImage = "none"; }
    if (st.forecolor) c.color = st.forecolor;
    if (st.bordercolor) c.borderColor = st.bordercolor;
    if (st.borderwidth !== undefined) c.borderWidth = u(st.borderwidth);
    if (st.fontsize) c.fontSize = u(st.fontsize);
    if (st.radius !== undefined) c.borderRadius = u(st.radius);
    c.fontWeight = st.bold ? "700" : "";
    if (st.opacity !== undefined) c.opacity = st.opacity;
    if (el.t) el.t.textContent = text ?? "";
    if (i.y === "bar") el.f.style.height = Math.max(0, Math.min(100, +pv || 0)) + "%";
    if (el.r) { el.r.max = Math.max(100, pv); el.r.value = pv; }
    if (i.y === "switch") el.toggleAttribute("data-on", !!pv);
    if ("enabled" in st) el.toggleAttribute("disabled", !st.enabled);
  }
}

// ---------- program ----------
const view = { no: -1, b: -1, k: 1 };
const inst = BL.map(() => []);
{                                   // every instance of every FB
  const walk = (t, at, name) => {
    const T = TY[t];
    if (T[0] === "o") { if (T[3] >= 0) inst[T[3]].push([name, at]); for (const m of T[2]) if (TY[m[2]][0] === "o" || TY[m[2]][0] === "a") walk(m[2], at + m[1], name + (name ? "." : "") + m[0]); }
    else if (T[0] === "a" && T[3] <= 2000 && (TY[T[4]][0] === "o" || TY[T[4]][0] === "a")) for (let i = 0; i < T[3]; i++) walk(T[4], at + i * T[5], `${name}[${T[2] + i}]`);
  };
  for (const r of roots) if (r.kind === "db") walk(r.t, r.at, r.name);
}
let live = [], calls = 1, near = null;
const nets = new Map();
const watcher = "IntersectionObserver" in window ? new IntersectionObserver(es => { for (const e of es) { const m = nets.get(e.target); if (m) m.on = e.isIntersecting; } dirty = true; }, { rootMargin: "200px" }) : null;
function openBlock(no, b, net, line) {
  if (no < 0 || !BL[no]) return;
  const B = BL[no], list = inst[no];
  view.no = no;
  view.b = B.k === "FB" ? b !== undefined && b >= 0 ? b : list.length ? list[0][1] : -1 : -1;
  view.k = B.k === "FB" ? 1 : b < -1 ? -b : 1;
  seen = null;
  const pane = $("program");
  const order = ["OB", "FB", "FC"];
  const pick = h("select", { "aria-label": "Block", onchange: e => openBlock(+e.target.value) }, order.map(k => { const xs = BL.map((x, i) => [x, i]).filter(([x]) => x.k === k); return xs.length ? h("optgroup", { label: { OB: "Organization blocks", FB: "Function blocks", FC: "Functions" }[k] }, xs.map(([x, i]) => h("option", { value: String(i), selected: i === no }, x.n))) : null; }));
  const which = B.k === "FB" && list.length > 1 ? h("select", { "aria-label": "Instance", onchange: e => { view.b = +e.target.value; replay(); } }, list.map(([nm, at]) => h("option", { value: String(at), selected: at === view.b }, nm)))
    : B.k === "FB" ? h("span", { class: "dim" }, list.length ? "" : "never called")
      : B.k === "FC" ? h("label", { class: "nth" }, h("span", { class: "dim" }, "Call"), ui.nth = h("input", { type: "number", min: 1, value: view.k, onchange: e => { view.k = Math.max(1, +e.target.value || 1); replay(); } }), ui.of = h("span", { class: "dim" })) : null;
  live = []; nets.clear(); if (watcher) watcher.disconnect();
  const body = B.m.map((m, i) => {
    const box = h("article", { class: "net", id: `net${m.no}` }, m.title || B.m.length > 1 ? h("h3", null, B.m.length > 1 ? h("span", { class: "no" }, String(m.no)) : null, m.title || "Network") : null, m.comment ? h("p", { class: "dim" }, m.comment) : null);
    const mine = { on: !watcher || i < 4, up: [] };
    const skipped = D.notes.filter(([, where]) => where.some(x => x === `${B.n}, network ${m.no}` || B.m.length === 1 && x.startsWith(`${B.n}, `))).map(([what]) => what);
    if (skipped.length) box.append(h("p", { class: "skip" }, "Not simulated here: " + skipped.join("; ")));
    if (m.err) box.append(h("p", { class: "bad" }, "Couldn't be read: " + m.err));
    if (m.rungs) box.append(h("div", { class: "lad" }, ladder(m, mine.up))); else if (m.src) box.append(scl(m, mine.up));
    nets.set(box, mine); live.push(mine);
    if (watcher) watcher.observe(box);
    return box;
  });
  pane.replaceChildren(h("div", { class: "head" }, pick, which, B.c ? h("p", { class: "dim" }, B.c) : null), ui.idle = h("p", { class: "hint", hidden: true }, "This block didn't run in the last scan."), ...body);
  tab("program");
  replay();
  const to = line && pane.querySelector(`[data-l="${line}"]`) || net && pane.querySelector("#net" + net);
  if (to) { to.scrollIntoView({ block: "center" }); to.classList.add("hot"); setTimeout(() => to.classList.remove("hot"), 1600); } else pane.scrollTop = 0;
}
function replay() {                // the last scan once more, with the values of the block you look at
  if (!before || view.no < 0) { dirty = true; return; }
  const now = P.save();
  P.load(before);
  seen = P.watched(DT, view.no, view.b, view.k);
  P.load(now);
  dirty = true;
}
const addr = (sp, m) => !sp ? null : sp[2] >= 0 ? m.t[sp[2] - BL[m.no].f] : sp[2] === -2 ? null : sp[0] === "a" ? sp[1] : sp[0] === "b" ? m.b + sp[1] : m.refs[BL[m.no].p.indexOf(sp[0])] + sp[1];
function drawProgram() {
  if (view.no < 0) return;
  const m = seen && seen.log.length ? seen.log[seen.log.length - 1] : null, f = BL[view.no].f;
  near = m;
  ui.idle.hidden = !!m || n === 0;
  if (ui.of && BL[view.no].k === "FC") ui.of.textContent = `of ${seen ? seen.calls : 0}`;
  const T = i => i === -1 ? 1 : i < 0 || !m ? NaN : m.t[i - f], N = i => m ? m.n[i - f] : "";
  for (const x of live) if (x.on) for (const u of x.up) u(T, N, m);
}

// ladder: one row per branch, columns from the longest way to each wire
const cut = (t, k) => t.length > k ? t.slice(0, k - 1) + "…" : t;
const short = t => t.replace(/^#/, "");
function ladder(m, up) {
  const chains = [];
  for (const r of m.rungs.r) {
    let c = null;
    for (const it of r) {
      if (it[0] === "src") { c = { from: it[1], els: [], to: [] }; chains.push(c); if (it[2]) c.els.push(["contact", "", it[2], -2, -2, null]); }
      else if (it[0] === "node") { c.to = [it[1]]; c = { from: it[1], els: [], to: [] }; chains.push(c); }
      else if (it[0] === "end") { c.to = it[1]; c.last = true; }
      else c.els.push(it);
    }
  }
  const drop = chains.filter(c => c.els.length || c.to.length);
  const W = e => { if (e[0] === "not") return 44; if (e[0] === "box") return Math.min(330, Math.max(150, ...e[4].concat(e[5]).map(p => 78 + (p[0].length * 1.1 + Math.min(26, short(p[1][0]).length)) * 6.7), (e[2] ? short(e[2][0]).length : 0) * 6.7 + 24)); const t = Math.max(short(e[2][0]).length, e[0] === "cmp" ? short(e[5][0]).length : 0); return Math.max(84, Math.min(26, t) * 6.7 + 26); };
  const G = 14, X = { "": 18 };
  for (let k = 0; k < drop.length + 1; k++) for (const c of drop) if (X[c.from] !== undefined) for (const t of c.to) X[t] = Math.max(X[t] || 0, X[c.from] + c.els.reduce((a, e) => a + W(e) + G, G));
  const rows = [], rowOf = { "": 0 }, B = e => e[0] === "box" ? 22 + (e[4].length + e[5].length) * 19 + (e[2] ? 16 : 0) : 26;
  let right = 0;
  for (const c of drop) {
    const x0 = X[c.from] ?? 18, own = x0 + c.els.reduce((a, e) => a + W(e) + G, G), x1 = Math.max(own, ...c.to.map(t => X[t] || 0));
    const free = r => r !== undefined && (!rows[r] || rows[r].every(([a, z]) => x1 <= a || x0 >= z));
    let r = c.from === "" ? rows.length : rowOf[c.from];
    if (!free(r)) r = rows.length;
    (rows[r] = rows[r] || []).push([x0, x1]);
    Object.assign(c, { r, x0, x1 });
    for (const t of c.to) if (rowOf[t] === undefined) rowOf[t] = r;
    right = Math.max(right, x1);
  }
  const Y = []; let y = 0;
  rows.forEach((_, r) => { y += 34; Y[r] = y; y += Math.max(20, ...drop.filter(c => c.r === r).flatMap(c => c.els.map(B))); });
  const svg = s("svg", { width: right + 14, height: y + 6, viewBox: `0 0 ${right + 14} ${y + 6}`, role: "img", "aria-label": m.title || "Ladder network " + m.no });
  const line = (x1, y1, x2, y2, tid) => { const l = s("path", { d: `M${x1} ${y1}L${x2} ${y2}`, class: "w" }); svg.append(l); up.push(T => { const v = T(tid); l.setAttribute("class", v ? "w on" : v === 0 ? "w off" : "w"); }); };
  const text = (x, y, t, cls, anchor, full) => { const e = s("text", { x, y, class: cls || "", "text-anchor": anchor || "middle" }, t); if (full) e.append(s("title", null, full)); svg.append(e); return e; };
  const click = (e, op) => { if (op && op[1]) { e.classList.add("op"); e.setAttribute("tabindex", "0"); const go = () => { const a = near && addr(op[1], near) ; const at = a ?? (op[1][0] === "a" && op[1][2] === -1 ? op[1][1] : null); if (at !== null && at !== undefined) pop(e, at, op[1][4] ? "i" : undefined); }; e.addEventListener("click", go); e.addEventListener("keydown", k => { if (k.key === "Enter") go(); }); } };
  const value = (e, op, pre) => { if (op && op[1] && op[2] && op[2] !== "o") up.push((T, N, m) => { const a = m && addr(op[1], m); e.textContent = a === null || a === undefined || a !== a ? "" : (pre || "") + show(get(a, op[2]), op[2]); }); };
  svg.append(s("path", { d: `M18 6V${y}`, class: "rail" }));
  for (const c of drop) {
    let x = c.x0, cy = Y[c.r], tid = c.from === "" ? -1 : m.rungs.w[c.from] ?? -2;
    for (const e of c.els) {
      const w = W(e), bx = x + G;
      line(x, cy, bx, cy, tid);
      const op = e[2], full = op && op[0] ? op[0] + (op[3] ? "\n" + op[3] : "") : "";
      if (e[0] === "contact" || e[0] === "coil") {
        const mid = bx + w / 2, g = s("g", { class: "el" });
        click(text(mid, cy - 14, cut(short(op[0]), 26), "nm", null, full), op);
        const hit = s("rect", { x: mid - 13, y: cy - 11, width: 26, height: 22, class: "hit" });
        g.append(hit);
        if (e[0] === "contact") {
          line(bx, cy, mid - 6, cy, tid); line(mid + 6, cy, bx + w, cy, e[3]);
          g.append(s("path", { d: `M${mid - 6} ${cy - 10}v20M${mid + 6} ${cy - 10}v20` + (e[1] === "/" ? `M${mid - 9} ${cy + 9}l18 -18` : "") }));
          if (e[1] === "P" || e[1] === "N") g.append(s("text", { x: mid, y: cy + 4, class: "in", "text-anchor": "middle" }, e[1]));
          up.push(T => { const v = T(e[4]), on = e[1] === "/" ? v === 0 : e[1] === "" ? v : T(e[3]); g.setAttribute("class", "el" + (on ? " on" : "")); });
        } else {
          const q = e[1].length > 1 ? 17 : 7;
          line(bx, cy, mid - q - 4, cy, tid); if (e !== c.els[c.els.length - 1] || c.to.length) line(mid + q + 4, cy, bx + w, cy, e[3]);
          g.append(s("path", { d: `M${mid - q} ${cy - 10}a14 14 0 0 0 0 20M${mid + q} ${cy - 10}a14 14 0 0 1 0 20` }), e[1] ? s("text", { x: mid, y: cy + 4, class: "in", "text-anchor": "middle" }, e[1]) : "");
          const t0 = tid; up.push(T => g.setAttribute("class", "el" + (T(t0) ? " on" : "")));
        }
        if (e[5] && e[5][0]) click(text(mid, cy + 23, cut(short(e[5][0]), 26), "dim"), e[5]);
        click(g, op);
        svg.append(g);
      } else if (e[0] === "cmp") {
        const mid = bx + w / 2, g = s("g", { class: "el" }, s("path", { d: `M${mid - 14} ${cy - 10}v20M${mid + 14} ${cy - 10}v20` }), s("text", { x: mid, y: cy + 4, class: "in", "text-anchor": "middle" }, e[1]));
        click(text(mid, cy - 14, cut(short(op[0]), 26), "nm", null, full), op);
        click(text(mid, cy + 23, cut(short(e[5][0]), 26), "nm", null, e[5][0]), e[5]);
        line(bx, cy, mid - 14, cy, tid); line(mid + 14, cy, bx + w, cy, e[3]);
        const v1 = text(mid - 17, cy - 3, "", "v", "end"), v2 = text(mid + 17, cy + 12, "", "v", "start"); value(v1, op); value(v2, e[5]);
        up.push(T => g.setAttribute("class", "el" + (T(e[3]) ? " on" : ""))); svg.append(g);
      } else if (e[0] === "not") {
        line(bx, cy, bx + 8, cy, tid); line(bx + w - 8, cy, bx + w, cy, e[3]);
        svg.append(s("rect", { x: bx + 8, y: cy - 10, width: w - 16, height: 20, class: "bx" })); text(bx + w / 2, cy + 4, "NOT", "in");
      } else {
        const top = cy - 12, hh = B(e) + 2;
        svg.append(s("rect", { x: bx, y: top, width: w, height: hh, class: "bx", rx: 2 }), s("rect", { x: bx, y: top, width: w, height: 20, class: "bh", rx: 2 }));
        text(bx + w / 2, top + 14, e[1], "bt");
        let py = top + 20;
        if (e[2]) { py += 14; click(text(bx + w / 2, py, cut(short(e[2][0]), 44), "dim", null, e[2][0]), e[2]); py += 2; }
        for (const [pins, out] of [[e[4], 0], [e[5], 1]]) for (const p of pins) {
          py += 19;
          text(bx + 7, py - 5, p[0], "pin", "start");
          const nm = text(bx + 13 + p[0].length * 7.3, py - 5, cut(short(p[1][0]), 26), out ? "nm out" : "nm", "start", p[1][0]); click(nm, p[1]);
          const v = text(bx + w - 7, py - 5, "", "v", "end"); value(v, p[1]); click(v, p[1]);
        }
        line(bx + w, cy, bx + w, cy, e[3]);
      }
      x = bx + w; tid = e[3];
      if (e[0] === "coil") tid = e[3];
    }
    const ends = c.els.length && c.els[c.els.length - 1][0] === "coil" && !c.to.length;
    if (!ends && (c.to.length || c.x1 > x)) line(x, cy, c.to.length ? Math.max(...c.to.map(t => X[t] || x)) : c.x1, cy, tid);
  }
  for (const w in m.rungs.w) {
    const ys = drop.filter(c => c.from === w || c.to.includes(w)).map(c => Y[c.r]);
    if (ys.length > 1 && Math.min(...ys) !== Math.max(...ys)) line(X[w], Math.min(...ys), X[w], Math.max(...ys), m.rungs.w[w]);
  }
  return svg;
}

// SCL: the text with the values of every line next to it
const WORDS = /(\/\/.*$|\(\*.*?\*\))|('(?:[^'$]|\$.)*')|\b(IF|THEN|ELSIF|ELSE|END_IF|CASE|OF|END_CASE|FOR|TO|BY|DO|END_FOR|WHILE|END_WHILE|REPEAT|UNTIL|END_REPEAT|RETURN|EXIT|CONTINUE|GOTO|AND|OR|XOR|NOT|MOD|TRUE|FALSE|REGION|END_REGION)\b/gi;
function code(t) {
  const out = []; let i = 0;
  for (const m of t.matchAll(WORDS)) { out.push(t.slice(i, m.index), h("span", { class: m[1] ? "rem" : m[2] ? "str" : "kw" }, m[0])); i = m.index + m[0].length; }
  out.push(t.slice(i));
  return out;
}
function scl(m, up) {
  const byLine = new Map(), ran = new Map();
  for (const v of m.vals) { const xs = byLine.get(v[0]) || byLine.set(v[0], []).get(v[0]); if (!xs.some(x => x[1] === v[1])) xs.push(v); else if (v[2] === -1) xs[xs.findIndex(x => x[1] === v[1])] = v; }
  for (const [l, t] of m.run) ran.set(l, t);
  return h("div", { class: "scl" }, m.src.map((t, i) => {
    const l = m.at + i, vals = byLine.get(l) || [], side = h("span", { class: "vs" });
    const row = h("div", { class: "ln", "data-l": String(l) }, h("span", { class: "no" }, String(l)), h("code", null, code(t)), side);
    if (ran.has(l)) { const t = ran.get(l); row.classList.add("st"); up.push(T => row.classList.toggle("ran", T(t) === 1)); }
    for (const v of vals) {
      const b = h("b"), chip = h("button", { class: "chip", onclick: () => { const a = near && addr(v[4], near); if (a !== null && a !== undefined && a === a) pop(chip, a, v[4][4] ? "i" : undefined); } }, short(v[1]) + " ", b);
      if (v[4] && TY[v[4][3]][0] === "o") continue;
      side.append(chip);
      up.push((T, N, m) => {
        const k = v[4] && v[4][4] ? "b" : v[4] ? TY[v[4][3]][0] : v[3];
        let x = v[2] >= 0 ? k === "s" ? N(v[2]) : T(v[2]) : NaN;
        if (v[2] < 0 && m) { const a = addr(v[4], m); x = a === null || a !== a ? NaN : get(a, k); }
        const none = x !== x || x === undefined;
        chip.classList.toggle("none", none); chip.classList.toggle("on", k === "b" && x === 1);
        b.textContent = none ? "-" : show(x, k);
      });
    }
    return row;
  }));
}

// ---------- watch table ----------
const watch = [];
let trendFrom = 0;
const KEEP = 3000;
const colors = ["#1d6fb8", "#b3541e", "#2b7d4f", "#8a3fa0", "#a37a00", "#b8315a", "#3b7f8c", "#5d5fc4"];
let leavesList = null;
function leaves() {                // every value in the program, for the search
  if (leavesList) return leavesList;
  const out = [], cap = 60000;
  const walk = (t, at, name) => {
    if (out.length > cap) return;
    const T = TY[t];
    if (T[0] === "o") for (const m of T[2]) walk(m[2], at + m[1], name + (name ? "." : "") + quote(m[0]));
    else if (T[0] === "a") for (let i = 0; i < T[3]; i++) walk(T[4], at + i * T[5], `${name}[${T[2] + i}]`);
    else if (T[0] === "y") for (const k of T[2]) out.push([name + "." + SYSNAME[k], at + k]);
    else out.push([name, at]);
  };
  for (const r of roots) if (r.kind !== "hmi" && r.kind !== "temp") walk(r.t, r.at, rootName(r));
  return leavesList = out;
}
function finder(label, go) {
  const list = h("div", { class: "found", hidden: true });
  const f = h("input", { type: "search", placeholder: label, "aria-label": label, autocomplete: "off", spellcheck: "false", oninput: () => {
    const q = f.value.trim().toLowerCase().replace(/["#]/g, "").split(/\s+/).filter(Boolean);
    list.replaceChildren(...(q.length ? leaves().filter(([x]) => { const y = x.toLowerCase().replace(/"/g, ""); return q.every(w => y.includes(w)); }).slice(0, 40).map(([x, at]) => h("button", { type: "button", onclick: () => { f.value = ""; list.hidden = true; go(at); } }, x)) : []));
    if (q.length && !list.children.length) list.append(h("p", { class: "hint" }, "Nothing has that in its name."));
    list.hidden = !q.length;
  }, onkeydown: e => { if (e.key === "Escape") { f.value = ""; list.hidden = true; } if (e.key === "Enter" && list.querySelector("button")) list.querySelector("button").click(); } });
  return h("div", { class: "finder" }, f, list);
}
function addWatch(at) {
  if (watch.some(w => w.at === at)) return;
  const x = ioAt.get(at), i = find(at) || { n: "?", k: "i", t: -1 };
  const w = { at, n: (x ? x.n : i.n).replace(/"/g, ""), k: x ? x.k : i.k, t: x ? x.t : i.t, y: [], from: n, stop: false, c: colors[watch.length % colors.length] };
  w.val = h("button", { class: "val", title: "Change it", onclick: e => pop(e.currentTarget, at, w.k) });
  w.row = h("div", { class: "wr" }, h("i", { class: "sw" }), h("button", { class: "nm", title: w.n, onclick: e => pop(e.currentTarget, at, w.k) }, w.n), w.val,
    h("button", { class: "tiny", title: "Pause the PLC when this changes", "aria-pressed": "false", onclick: e => { w.stop = !w.stop; w.was = get(at, w.k); e.currentTarget.setAttribute("aria-pressed", String(w.stop)); } }, "pause on change"),
    h("button", { class: "tiny", "aria-label": "Remove " + w.n, onclick: () => { watch.splice(watch.indexOf(w), 1); w.row.remove(); hint(); dirty = true; } }, "remove"));
  w.row.querySelector(".sw").style.background = w.c;
  watch.push(w); ui.list.append(w.row); hint(); dirty = true;
}
const hint = () => { ui.empty.hidden = watch.length > 0; };
function watchView() {
  $("watch").append(h("h2", null, "Watch"), finder("Find a signal", addWatch), ui.list = h("div", { class: "list" }), ui.empty = h("p", { class: "hint" }, "Signals you add here are also drawn in the trend. Click a value to change or force it."));
}
function drawWatch() { for (const w of watch) { const v = get(w.at, w.k); w.val.textContent = show(v, w.k); w.val.classList.toggle("on", w.k === "b" && !!v); w.row.classList.toggle("forced", force.has(w.at)); } }
function paused() {
  let hit = false;
  for (const w of watch) if (w.stop) { const v = get(w.at, w.k); if (v !== w.was) { hit = true; w.row.classList.add("hit"); setTimeout(() => w.row.classList.remove("hit"), 1500); } w.was = v; }
  return hit;
}
function sample() { for (const w of watch) if (w.k !== "s") { if (w.from + w.y.length !== n - 1) { w.y = []; w.from = n - 1; } w.y.push(F[w.at]); if (w.y.length > KEEP * 1.3) { const d = w.y.length - KEEP; w.y.splice(0, d); w.from += d; } } }
function trimTrend() { for (const w of watch) w.y.length = Math.max(0, Math.min(w.y.length, n - w.from)); }
let span = 30;
function trendView() {
  ui.canvas = h("canvas", { "aria-label": "Trend of the watched signals" });
  $("trend").append(h("div", { class: "head" }, h("label", null, h("span", { class: "dim" }, "Show the last"), h("select", { onchange: e => { span = +e.target.value; dirty = true; } }, [10, 30, 60, 300].map(x => h("option", { value: String(x), selected: x === 30 }, x < 60 ? `${x} s` : `${x / 60} min`))))), ui.noTrend = h("p", { class: "hint" }, "Add signals to the watch table to see them here over time."), ui.canvas);
}
function drawTrend() {
  const c = ui.canvas, ws = watch.filter(w => w.k !== "s");
  ui.noTrend.hidden = ws.length > 0; c.hidden = !ws.length;
  if (!ws.length) return;
  const css = getComputedStyle(document.body), ink = css.getPropertyValue("--ink"), dim = css.getPropertyValue("--dim"), rule = css.getPropertyValue("--rule");
  const z = devicePixelRatio || 1, w = c.parentNode.clientWidth - 24, lane = i => ws[i].k === "b" ? 46 : 96, H = ws.reduce((a, _, i) => a + lane(i), 26);
  if (c.width !== Math.round(w * z) || c.height !== Math.round(H * z)) { c.width = Math.round(w * z); c.height = Math.round(H * z); c.style.width = w + "px"; c.style.height = H + "px"; }
  const g = c.getContext("2d"); g.setTransform(z, 0, 0, z, 0, 0); g.clearRect(0, 0, w, H);
  const count = span * 1000 / DT, x0 = n - count, px = i => (i - x0) / count * w;
  g.font = `12px ${css.fontFamily}`; g.textBaseline = "alphabetic";
  const tick = span <= 10 ? 1 : span <= 30 ? 5 : span <= 60 ? 10 : 60;
  g.fillStyle = dim; g.strokeStyle = rule; g.lineWidth = 1;
  for (let t = Math.ceil(x0 * DT / 1000 / tick) * tick; t * 1000 / DT <= n; t += tick) if (t >= 0) { const x = px(t * 1000 / DT); g.beginPath(); g.moveTo(x, 0); g.lineTo(x, H - 20); g.stroke(); g.fillText(`${t} s`, Math.min(x + 3, w - 34), H - 7); }
  let y = 0;
  ws.forEach((q, i) => {
    const L = lane(i), top = y + 20, bot = y + L - 6; y += L;
    const a = Math.max(0, Math.floor(x0) - q.from), d = q.y;
    let lo = 0, hi = 1;
    if (q.k !== "b") { lo = Infinity; hi = -Infinity; for (let j = a; j < d.length; j++) { if (d[j] < lo) lo = d[j]; if (d[j] > hi) hi = d[j]; } if (!(hi > lo)) { lo = (isFinite(lo) ? lo : 0) - 1; hi = lo + 2; } }
    const py = v => bot - (v - lo) / (hi - lo) * (bot - top);
    g.strokeStyle = g.fillStyle = q.c; g.lineWidth = 1.8; g.beginPath();
    const skip = Math.max(1, Math.floor((d.length - a) / w / 2));
    for (let j = a; j < d.length; j += 1) { const x = px(q.from + j), v = py(d[j]); if (j === a) g.moveTo(x, v); else if (q.k === "b") { if (d[j] !== d[j - 1]) { g.lineTo(x, py(d[j - 1])); g.lineTo(x, v); } else if (j === d.length - 1) g.lineTo(x, v); } else if (j % skip === 0 || j === d.length - 1) { if (q.k === "i" && d[j] !== d[j - 1]) g.lineTo(x, py(d[j - 1])); g.lineTo(x, v); } }
    g.stroke();
    if (q.k === "b" && d.length > a) { g.globalAlpha = .13; let on = -1; for (let j = a; j <= d.length; j++) { if (d[j] === 1 && on < 0) on = j; if (d[j] !== 1 && on >= 0) { g.fillRect(px(q.from + on), top, px(q.from + j) - px(q.from + on), bot - top); on = -1; } } g.globalAlpha = 1; }
    g.fillStyle = ink; g.fillText(`${q.n}  ${show(F[q.at], q.k)}`, 4, y - L + 14);
    if (q.k !== "b") { g.fillStyle = dim; g.textAlign = "right"; g.fillText(show(hi, q.k), w - 4, top + 8); g.fillText(show(lo, q.k), w - 4, bot); g.textAlign = "left"; }
  });
}

// ---------- why ----------
let asked = null;
function trace() {                 // the last scan with every value of every block
  if (!before) return null;
  const now = P.save();
  P.load(before);
  const r = P.watched(DT, -1);
  P.load(now);
  const by = new Map();
  r.log.forEach((m, i) => { if (m.t) for (const x of BL[m.no].s) { const a = addr(x.to, m); if (a === null || a === undefined || a !== a) continue; (by.get(a) || by.set(a, []).get(a)).push({ m, x, i, q: x.t >= 0 ? m.t[x.t - BL[m.no].f] : NaN }); } });
  return by;
}
const ev = (t, m) => {
  const T = i => i >= 0 ? m.t[i - BL[m.no].f] : NaN;
  if (t[0] === "&") return t.slice(1).every(x => ev(x, m)) ? 1 : 0;
  if (t[0] === "|") return t.slice(1).some(x => ev(x, m)) ? 1 : 0;
  if (t[0] === "^") return t.slice(1).reduce((a, x) => a ^ (ev(x, m) ? 1 : 0), 0);
  if (t[0] === "!") return ev(t[1], m) ? 0 : 1;
  if (t[0] === "k") return t[1];
  const v = T(t[1]);
  if (v === v) return v;
  if (t[0] === "v") { const a = addr(t[3], m); return a === null || a !== a ? 0 : F[a]; }
  return 0;
};
// What has to change so that t becomes 'want': {all: [...]} or {any: [...]} of leaves
function needs(t, want, m) {
  if ((ev(t, m) ? 1 : 0) === want) return null;
  if (t[0] === "!") return needs(t[1], 1 - want, m);
  if (t[0] === "&" || t[0] === "|") { const all = (t[0] === "&") === (want === 1), xs = t.slice(1).map(x => needs(x, want, m)).filter(Boolean); return xs.length === 1 ? xs[0] : { [all ? "all" : "any"]: xs }; }
  if (t[0] === "^") return { any: t.slice(1).map(x => needs(x, ev(x, m) ? 0 : 1, m)).filter(Boolean) };
  if (t[0] === "k") return { never: t[2] || String(t[1]) };
  return { leaf: t, want, m };
}
const place = (m, x) => { const B = BL[m.no], net = B.m.find(y => y.no === x.n), i = B.k === "FB" && inst[m.no].length > 1 ? (inst[m.no].find(y => y[1] === m.b) || [""])[0] : ""; return { t: `${B.n}${B.m.length > 1 ? `, network ${x.n}${net && net.title ? ` (${net.title})` : ""}` : `, line ${x.l}`}${i && i !== B.n ? `, ${i}` : ""}`, go: () => openBlock(m.no, m.b, B.m.length > 1 ? x.n : 0, B.m.length > 1 && net.rungs ? 0 : x.l) }; };
let budget = 0;
function explain(at, want, by, depth, path) {
  const x = ioAt.get(at), i = find(at) || { n: "?", k: "i" }, k = x ? x.k : i.k, now = get(at, k), name = x ? x.n : i.n;
  const o = { at, k, name: name.replace(/"/g, ""), now, want, kids: [], say: "" };
  const wish = want === 1 ? "on" : "off", is = k === "b" ? now ? "on" : "off" : show(now, k);
  if (force.has(at)) { o.end = 1; o.say = `is forced to ${show(now, k)}`; return o; }
  if (x && x.w === "in" && !D.unit || x && D.unit && x.w === "in") {
    o.end = 1; o.input = 1;
    const r = driven.get(at);
    o.say = `is ${is}. It's an input${x.a ? ` (${x.a})` : ""}` + (r !== undefined && !P.off[r] ? `, the simulated machine sets it: ${D.rules[r].t}` : "");
    return o;
  }
  if (path.includes(at) || depth > 9 || budget-- < 0) { o.end = 1; o.loop = path.includes(at); o.say = o.loop ? `is ${is} (that's the same signal again: it holds itself)` : `is ${is}`; return o; }
  path = path.concat(at);
  if (i.y !== undefined && (i.f === "Q" || i.f === "QU" || i.f === "QD")) {
    const b = i.y, kind = F[b + 17], names = { 1: "on-delay", 2: "off-delay", 3: "pulse", 4: "accumulating" };
    if (names[kind]) {
      P.refresh(b);
      o.say = `is ${is}: ${names[kind]} timer at ${time(F[b + 3])} of ${time(F[b + 1])}` + (!F[b] ? ", its input is off" : F[b + 2] ? "" : ", still running");
      if (k === "b" && want === 1 && !F[b] || want === 0 && F[b] && (kind === 1 || kind === 4)) o.kids.push({ m: "all", xs: [explain(b, kind === 2 ? want : want, by, depth + 1, path)] }); else o.end = o.wait = 1;
      return o;
    }
    if (kind === 8 || kind === 9) {
      const up = kind === 8, clk = F[b + 15];
      o.say = `is ${is}: it's a pulse of one scan when its input goes ${up ? "on" : "off"}, the input is ${clk ? "on" : "off"} now`;
      if (want === 1 && !!clk !== up) o.kids.push({ m: "all", xs: [explain(b + 15, up ? 1 : 0, by, depth + 1, path)] }); else o.end = 1;
      return o;
    }
    if (kind >= 5 && kind <= 7) { o.say = `is ${is}: counter at ${F[b + 12]} of ${F[b + 11]}`; o.end = 1; return o; }
  }
  const all = (by.get(at) || []).slice().sort((a, b) => (a.q === a.q ? a.q : -1) - (b.q === b.q ? b.q : -1)), ran = all.filter(w => w.q === w.q || w.x.t < 0);
  const last = ran[ran.length - 1], hm = wrote.get(at);
  if (!all.length) {
    o.end = 1;
    o.say = `is ${is}. ` + (hm ? `Only the screen writes it: ${[...new Set(hm)].slice(0, 3).join(", ")}` : i.r && i.r.kind === "hmi" ? "It's a tag of the panel" : "Nothing in the program that ran writes it, so it keeps its start value");
    return o;
  }
  if (k !== "b" || want === undefined) {
    o.say = `is ${is}`;
    if (last) { o.at_ = place(last.m, last.x); o.kids.push({ m: "from", xs: vars(last.x.v, last.m).slice(0, 8).map(([a]) => explain(a, undefined, by, Math.max(depth + 1, 7), path)) }); }
    else { o.say += ". It wasn't written in the last scan, so it keeps its value"; o.at_ = place(all[0].m, all[0].x); o.end = 1; }
    return o;
  }
  // Ways to get it where we want it
  const can = all.filter(w => w.x.v[0] !== "k" || (w.x.v[1] ? 1 : 0) === want), ways = [];
  for (const w of can) {
    const { xs } = missing(w);
    if (w.x.v[0] !== "k") { const z = needs(w.x.v, want, w.m); if (z) xs.push(z); }
    ways.push({ w, xs });
  }
  ways.sort((a, b) => a.xs.length - b.xs.length);
  if (!ways.length) { o.end = 1; o.say = `is ${is}. No code that ran ever switches it ${wish}` + (hm ? `, but the screen can: ${[...new Set(hm)].slice(0, 3).join(", ")}` : ""); return o; }
  const open = ways.find(w => !w.xs.length);
  if (open && last && last !== open.w) {
    o.say = `is ${is}, because it's switched ${is} after that`; o.at_ = place(last.m, last.x);
    const xs = last.x.v[0] === "k" ? last.x.c.filter(c => c[0] !== "case").map(c => needs(c[1], 1 - c[0], last.m)).filter(Boolean) : [needs(last.x.v, want, last.m)].filter(Boolean);
    o.kids.push({ m: "any", xs: xs.map(z => node(z, by, depth, path)) });
    return o;
  }
  if (open) { o.say = `is ${is}, and switches ${wish} in the next scan`; o.at_ = place(open.w.m, open.w.x); o.end = 1; return o; }
  o.say = `is ${is}`;
  if (ways.length > 1) o.kids.push({ m: "any", xs: ways.slice(0, 5).map(y => ({ group: "all", xs: y.xs.map(z => node(z, by, depth, path)), at_: place(y.w.m, y.w.x) })) });
  else { o.at_ = place(ways[0].w.m, ways[0].w.x); o.kids.push({ m: "all", xs: ways[0].xs.map(z => node(z, by, depth, path)) }); }
  return o;
}
function vars(t, m, out = []) {
  if (!t) return out;
  if (t[0] === "v") { const a = addr(t[3], m); if (a !== null && a === a && !out.some(x => x[0] === a)) out.push([a, t[2]]); }
  else if (t[0] === "c") t[3].forEach(x => vars(x, m, out)); else if ("&|^!".includes(t[0])) t.slice(1).forEach(x => vars(x, m, out));
  return out;
}
function node(z, by, depth, path) {
  if (z.never !== undefined) return { text: `${z.never} never changes`, end: 1, never: 1 };
  if (z.text) return { text: z.text, xs: vars(z.leaf, z.m).slice(0, 1).map(([a]) => explain(a, undefined, by, 8, path)), end: 1 };
  if (z.leaf) {
    const t = z.leaf;
    if (t[0] === "c" && t[4] !== undefined && z.want && t[3].length === 1) { const a = addr(t[3][0][3], z.m); if (a !== null && a === a && !path.includes(a)) return reach(a, t[4], t[2].replace(/#/g, ""), by, depth, path.concat(a)); }
    if (t[0] === "c") { const list = vars(t, z.m); return { text: `${t[2].replace(/#/g, "")} has to be ${z.want ? "true" : "false"}` + (list.length ? `. Now: ${list.map(([a, nm]) => `${short(nm)} = ${show(get(a, kindAt(a)), kindAt(a))}`).join(", ")}` : ""), xs: list.filter(([a]) => kindAt(a) !== "b").slice(0, 3).map(([a]) => explain(a, undefined, by, Math.max(7, depth + 1), path)), end: 1, cmp: 1 }; }
    const a = addr(t[3], z.m);
    return a === null || a !== a ? { text: `${t[2]} has to be ${z.want ? "on" : "off"}`, end: 1 } : t[3][4] ? { text: `${short(t[2])} has to be ${z.want ? "on" : "off"}`, end: 1 } : explain(a, z.want, by, depth + 1, path);
  }
  return { group: z.all ? "all" : "any", xs: (z.all || z.any).map(y => node(y, by, depth, path)) };
}
// A number that has to become a certain value, mostly the state of a sequence: who could set it, and what's missing
function reach(at, value, text, by, depth, path) {
  const now = F[at], o = { text: `${text} has to be true, now it's ${show(now, kindAt(at))}`, at, xs: [], reach: 1 };
  if (depth > 8 || budget-- < 0) { o.end = 1; return o; }
  const ways = [];
  for (const w of by.get(at) || []) {
    const v = w.x.v, gives = v[0] === "k" ? v[3] : v[0] === "v" ? (a => a !== null && a === a ? F[a] : NaN)(addr(v[3], w.m)) : NaN;
    if (gives !== value) continue;
    const { xs, off } = missing(w);
    ways.push({ w, xs, off });
  }
  const near = ways.filter(y => !y.off), use = (near.length ? near : ways).sort((a, b) => a.xs.length - b.xs.length).slice(0, 4);
  o.xs = use.map(y => ({ group: "all", xs: y.xs.length ? y.xs.map(z => node(z, by, depth + 1, path)) : [{ text: "nothing is missing, it happens in the next scan", end: 1 }], at_: place(y.w.m, y.w.x) }));
  o.any = use.length > 1;
  if (!use.length) o.end = 1;
  return o;
}
function missing(w) {              // what the conditions around a write still need
  const xs = []; let off = false;
  for (const c of w.x.c) {
    if (c[0] === "case") {
      const v = ev(c[1], w.m), okay = !c[3] ? null : c[3].some(([a, b]) => v >= a && v <= b);
      if (okay === false && !(w.q === w.q)) { off = true; xs.push({ text: `${short(c[1][2] || "the selector")} has to be ${String(c[2]).replace(/#/g, "")}, now it's ${v}`, leaf: c[1], m: w.m }); }
    } else { const z = needs(c[1], c[0], w.m); if (z) xs.push(z); }
  }
  return { xs, off };
}
// The signals at the bottom of it: what you'd go and look at
function bottom(o, out = [], alt = false) {
  if (o.end && !o.loop && !(o.kids && o.kids.length)) { if (!alt && !out.some(x => (x.at ?? x.text) === (o.at ?? o.text))) out.push(o); return out; }
  for (const x of o.xs && !o.end ? [{ m: o.group, xs: o.xs }] : o.kids || []) {
    const xs = x.xs.filter(y => !y.loop);
    if (x.m === "any" && xs.length > 1) { const best = xs.map(y => bottom(y, [])).filter(y => y.length && !y.some(q => q.never || q.loop)).sort((a, b) => a.length - b.length)[0]; if (best) best.forEach(y => out.some(q => (q.at ?? q.text) === (y.at ?? y.text)) || out.push(y)); }
    else xs.forEach(y => bottom(y, out, alt));
  }
  return out;
}
function why(at) { asked = at; tab("why"); running = false; dirty = true; drawWhy(); }
function whyView() { $("why").append(h("div", { class: "head" }, finder("Which signal?", why)), ui.why = h("div", { class: "tree" }, h("p", { class: "hint" }, "Pick a signal, and this shows what holds it on or off, back to the inputs. You can also click any signal in the program or the IO list."))); }
function item(o) {                 // one line of the tree, and what's under it. A chain with one cause stays at the same depth
  if (o.text) return [h("li", null, h("span", { class: "say" }, o.text + ".")), o.xs && o.xs.length ? under(o.any ? "One of these would do it" : "", o.xs) : null];
  if (o.group) return o.xs.length === 1 ? [...(o.at_ ? [h("li", null, h("span", { class: "say dim" }, "In ", link(o.at_)))] : []), ...item(o.xs[0])] : [h("li", null, h("span", { class: "say dim" }, o.group === "all" ? "All of these" : "One of these", o.at_ ? [", in ", link(o.at_)] : "")), under("", o.xs)];
  const lamp = h("i", { class: "led" + (o.k === "b" && o.now ? " on" : "") + (o.k === "b" ? "" : " no") });
  const out = [h("li", null, h("span", { class: "say" }, lamp, h("button", { class: "nm", onclick: e => pop(e.currentTarget, o.at, o.k) }, o.name), " " + o.say + ". ", o.at_ ? link(o.at_) : null,
    o.input && o.k === "b" && o.want !== undefined ? h("button", { class: "fix", onclick: () => { setValue(o.at, o.want); step(2); drawWhy(); } }, o.want ? "Switch it on" : "Switch it off") : null))];
  for (const k of o.kids) if (k.xs.length === 1) out.push(...item(k.xs[0])); else if (k.xs.length) out.push(under(k.m === "from" ? "Made from" : k.m === "any" ? `One of these would switch it ${o.want ? "on" : "off"}` : "All of these are in the way", k.xs));
  return out;
}
const under = (say, xs) => h("li", { class: "sub" }, say ? h("p", { class: "dim" }, say) : null, h("ul", null, xs.map(x => h("li", { class: "br" }, h("ul", { class: "flat" }, item(x))))));
const link = p => h("button", { class: "link", onclick: p.go }, p.t);
function whyResult(at) {
  const by = trace();
  if (!by) return null;
  budget = 160;
  const k = kindAt(at), o = explain(at, k === "b" ? F[at] ? 0 : 1 : undefined, by, 0, []);
  return o;
}
const whySay = (o, ends) => ends.map(e => e.text ? e.text.replace(/ has to be .*?(\. Now: |$)/, (m, a) => a ? ` isn't met (` : " isn't met") + (e.text.includes(". Now: ") ? ")" : "") : `${e.name} ${e.say}`).join("; ");
function drawWhy() {
  if (asked === null) return;
  const o = whyResult(asked);
  if (!o) return ui.why.replaceChildren(h("p", { class: "hint" }, "Run at least one scan first."));
  const ends = o.k === "b" ? bottom(o).filter(e => e !== o).slice(0, 6) : [];
  ui.why.replaceChildren(h("h2", null, h("i", { class: "led" + (o.k === "b" && o.now ? " on" : "") }), `${o.name} is ${o.k === "b" ? o.now ? "on" : "off" : show(o.now, o.k)}`),
    ends.length ? h("div", { class: "root" }, h("p", null, o.want ? "What keeps it off:" : "What keeps it on:"), h("ul", null, ends.map(e => item({ ...e, kids: [], xs: [] })))) : "",
    h("ul", { class: "top" }, item(o)));
}

// ---------- what you did, as a test ----------
function saveTest() {
  if (n === 0) step(1);
  const to = n, keep = P.save(), kf = new Map(force), ko = P.off.slice(), kc = cursor, kb = before, ks = seen, ke = end, kw = view.no;
  const places = new Set(D.io.filter(x => x.w === "in").map(x => x.p));
  events.forEach(e => { if (e[1] !== "rule") places.add(e[2]); });
  D.rules.forEach(r => r.w.forEach(a => places.add(a)));
  const names = new Map(), out = [];
  for (const a of places) { const f = find(a); if (f && f.r.kind !== "hmi" && f.r.kind !== "temp") names.set(a, [f.n, f.k]); }
  const lit = (v, k) => k === "b" ? v ? "true" : "false" : k === "s" ? `'${v}'` : k === "t" ? `T#${v}ms` : k === "r" || k === "l" ? (Number.isInteger(v) ? v.toFixed(1) : String(v)) : String(v);
  view.no = -1; n = 0; cursor = 0; force = new Map(); P.reset(); P.off.length = 0; D.rules.forEach((r, i) => { P.off[i] = r.on ? 0 : 1; });
  let was = new Map([...names].map(([a, [, k]]) => [a, k === "s" ? "" : 0])), idle = 0;
  const first = new Map([...names].map(([a, [, k]]) => [a, k === "s" ? S[a] : F[a]]));
  const flush = () => { if (idle) out.push(`  run ${idle} scan${idle > 1 ? "s" : ""}`); idle = 0; };
  let bad = null;
  for (let i = 0; i < to && !bad; i++) {
    while (cursor < events.length && events[cursor][0] <= i) act(events[cursor++]);
    if (P.machine) { P.held.clear(); for (const a of force.keys()) P.held.add(a); P.machine(DT); }
    for (const [a, v] of force) put(a, v);
    for (const [a, [nm, k]] of names) { const v = get(a, k), w = i ? was.get(a) : D.rules.some(r => r.s && r.w.includes(a)) ? undefined : P.F0[a] === first.get(a) || k === "s" ? first.get(a) : undefined; if (v !== w) { flush(); out.push(`  ${nm} = ${lit(v, k)}`); } }
    try { runOnce(); } catch (e) { bad = e.message; }
    idle++;
    for (const [a, [, k]] of names) was.set(a, get(a, k));
  }
  flush();
  const outs = D.io.filter(x => x.w === "out" && x.k !== "s"), ex = outs.map(x => { const f = find(x.p), nm = f ? f.n : x.n, v = F[x.p]; return x.k === "b" ? `  expect ${v ? "" : "not "}${nm}` : x.k === "r" || x.k === "l" ? `  expect abs(${nm} - ${lit(v, x.k)}) < 0.01` : `  expect ${nm} = ${lit(v, x.k)}`; });
  P.load(keep); force = kf; P.off.length = 0; P.off.push(...ko); cursor = kc; n = to; end = ke; before = kb; seen = ks; view.no = kw;
  const text = [`# Recorded in the simulator, ${time(to * DT)} of ${D.name}. Check the expected values: they're what the program did, not what it should do.`, D.unit ? `unit ${D.unit}` : "program", `scan ${DT}ms`, "", `test "recorded"`, ...out, ...(bad ? [`# then the PLC stopped: ${bad}`] : ex), ""].join("\n");
  const area = h("textarea", { readonly: true, rows: 18, spellcheck: "false" }); area.value = text;
  const say = h("span", { class: "dim" });
  modal("What you did, as a test", [h("p", null, "Give this to your AI, or save it as a .plctest file next to the code. It repeats every input change at the same scan and checks the outputs you have now."), area,
    h("div", { class: "acts" }, h("button", { class: "main", onclick: async () => { try { await navigator.clipboard.writeText(text); } catch { area.select(); document.execCommand("copy"); } say.textContent = "Copied."; } }, "Copy"),
      h("button", { onclick: () => { const a = h("a", { href: URL.createObjectURL(new Blob([text], { type: "text/plain" })), download: `${D.name.replace(/\W+/g, "_")}.plctest` }); a.click(); } }, "Download"), say)]);
  dirty = true;
  return text;
}

// ---------- page ----------
let cur = "";
const TABS = [D.screens.length && ["screen", "Screen"], ["program", "Program"], ["trend", "Trend"], ["why", "Why?"]].filter(Boolean);
const small = () => matchMedia("(max-width: 899px)").matches;
function tab(id) {
  cur = id;
  document.body.dataset.tab = id;
  for (const b of document.querySelectorAll("[data-go]")) b.setAttribute("aria-current", b.dataset.go === id ? "page" : "false");
  if (id === "screen") fitScreen();
  dirty = true;
}
function draw() {
  ui.lamp.className = "lamp " + (error ? "stop" : running ? "go" : "pause");
  ui.run.textContent = running ? "Pause" : "Run";
  ui.time.textContent = `${(n * DT / 1000).toFixed(1)} s` + (running && real < speed * .8 && n > 50 ? ` (${real.toFixed(1)}x)` : "");
  ui.back.max = end; ui.back.value = n;
  drawIo(); drawWatch();
  if (cur === "screen" && scr) drawScreen(); else if (cur === "program") drawProgram(); else if (cur === "trend") drawTrend(); else if (cur === "why" && !running) drawWhyIfNew();
}
let whyAt = -1;
function drawWhyIfNew() { const k = n * 1000 + (asked ?? 0) % 1000 + events.length / 1e6; if (k !== whyAt) { whyAt = k; drawWhy(); } }

D.rules.forEach((r, i) => { P.off[i] = 0; });
bar(); ioView(); watchView(); trendView(); whyView();
for (const [id, name] of TABS) { $("tabs").append(h("button", { "data-go": id, onclick: () => tab(id) }, name)); }
for (const [id, name] of [["io", "IO"], ...TABS, ["watch", "Watch"]]) $("foot").append(h("button", { "data-go": id, onclick: () => tab(id) }, name));
const firstBlock = Math.max(0, D.unit ? BL.findIndex(b => b.n === D.unit) : BL.findIndex(b => b.k !== "OB" && inst[BL.indexOf(b)].length && b.m.some(m => m.rungs)));
openBlock(firstBlock);
if (D.screens.length) openScreen(D.screens.find(c => c.n === D.start) || D.screens[0]);
tab(D.screens.length ? "screen" : "program");
step(1);
running = true;
addEventListener("resize", () => { fitScreen(); dirty = true; });
addEventListener("keydown", e => { if (/^(INPUT|TEXTAREA|SELECT|BUTTON)$/.test(e.target.tagName) || $("box").open) return; if (e.key === " ") { e.preventDefault(); ui.run.click(); } else if (e.key === ".") step(1); });
requestAnimationFrame(t => { last = t; frame(t); });
window.sim = { P, D, find, why: name => { const x = leaves().find(([q]) => q.replace(/"/g, "").toLowerCase() === name.replace(/"/g, "").toLowerCase()); return x ? whyResult(x[1]) : null; }, set: (name, v) => { const x = leaves().find(([q]) => q.replace(/"/g, "").toLowerCase() === name.replace(/"/g, "").toLowerCase()); if (!x) throw new Error("no " + name); setValue(x[1], v); }, get: name => { const x = leaves().find(([q]) => q.replace(/"/g, "").toLowerCase() === name.replace(/"/g, "").toLowerCase()); return x ? get(x[1], kindAt(x[1])) : undefined; }, step, reset, goto, saveTest, bottom, whySay, pause: () => { running = false; }, now: () => n };
})();
