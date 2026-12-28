// The PLC. All memory is one flat array F (numbers and Bools), plus S for texts at the same positions.
// The functions f0, f1, ... are the blocks, written by play.py. Everything here does what sim.py does.
function makePlc(D) {
  "use strict";
  const size = D.size, F = new Float64Array(size), S = new Array(size).fill(""), F0 = new Float64Array(size), S0 = new Array(size).fill("");
  for (const [k, v] of D.image) typeof v === "string" ? S0[k] = v : F0[k] = v;
  const T = new Float64Array(D.tids + 1).fill(NaN), N = new Array(D.tids + 1).fill("");
  let now = 0, first = true, W = -2, WB = -1, WK = 1, seen = 0, Q = 0, C = 0, depth = 0, up = -1, log = [];

  class Stop extends Error { constructor(msg, line) { super(msg); this.line = line; } }
  const er = (msg, line) => { throw new Stop(msg, line); };
  const bad = (a, b, line, v) => er(`${a} (${v}) ${b}`, line);

  // memory
  const rst = (at, n, text) => {
    if (n < 24) for (let k = at; k < at + n; k++) F[k] = F0[k]; else F.set(F0.subarray(at, at + n), at);
    if (text) for (let k = at; k < at + n; k++) S[k] = S0[k];
  };
  const cp = (to, from, n, text) => { F.copyWithin(to, from, from + n); if (text) { const x = S.slice(from, from + n); for (let k = 0; k < n; k++) S[to + k] = x[k]; } };
  const ix = (i, lo, hi, line) => i >= lo && i <= hi ? i - lo : er(`array index ${i} is outside ${lo}..${hi}`, line);

  // number types
  const fr = Math.fround, i8 = v => v << 24 >> 24, u8 = v => v & 255, i16 = v => v << 16 >> 16, u16 = v => v & 65535, i32 = v => v | 0, u32 = v => v >>> 0;
  const z = v => v === 0 ? 0 : v;
  const mul = (a, b) => { const r = a * b; return r > 9007199254740991 || r < -9007199254740991 ? Math.imul(a, b) : z(r); };
  const nz = (v, what, line) => v === 0 ? er(`division by 0 in ${what}`, line) : v;
  const rnd = v => { const f = Math.floor(v), d = v - f; return z(d < .5 ? f : d > .5 ? f + 1 : f % 2 ? f + 1 : f); };
  const whole = (v, what, line) => isFinite(v) ? rnd(v) : er(`${what} got an invalid number`, line);
  const cut = (f, v, what, line) => Math.abs(v) < 9007199254740992 ? z(f(v)) : er(`${what} got an invalid number`, line);
  const sqr = v => v * v, sel = (g, a, b) => g ? b : a;
  const range = (v, lo, hi, type, line) => v >= lo && v <= hi ? v : er(`${v} doesn't fit in ${type}`, line);
  const fx = (f, v, name, line) => { const r = f(v); return isFinite(r) || isNaN(v) || !isFinite(v) && !isNaN(r) ? r : er(`${name}(${v}) has no valid result`, line); };
  const norm = (lo, v, hi, line) => hi === lo ? er("NORM_X with MIN = MAX", line) : (v - lo) / (hi - lo);
  const scale = (lo, v, hi) => v * (hi - lo) + lo;
  const shl = (v, n) => n > 31 ? 0 : v << n >>> 0, shr = (v, n) => Math.floor(v / Math.pow(2, n));
  const setbit = (v, bits, n, x) => { const m = bits === 32 ? -1 : (1 << bits) - 1 << n * bits; return v & ~m | Number(x) << n * bits & m; };

  // texts
  const mid = (s, n, p) => s.slice(Math.max(0, p - 1), Math.max(0, p - 1 + n));
  const left = (s, n) => s.slice(0, Math.max(0, n)), right = (s, n) => s.slice(Math.max(0, s.length - Math.max(0, n)));
  const real = v => {
    if (!isFinite(v)) return isNaN(v) ? "nan" : v > 0 ? "inf" : "-inf";
    if (v === 0) return Object.is(v, -0) ? "-0.0" : "0.0";
    let [m, e] = v.toExponential().split("e");
    e = Number(e);
    if (e < -4 || e >= 16) return `${m}e${e < 0 ? "-" : "+"}${String(Math.abs(e)).padStart(2, "0")}`;
    const s = String(v);
    return s.includes(".") ? s : s + ".0";
  };
  const text = (v, how) => how === 1 ? (v < 0 ? "" : "+") + v : how === 2 ? real(v) : how === 3 ? (v ? "True" : "False") : String(v);
  const tonum = (s, line, any) => {
    if (/^\s*[+-]?\d+\s*$/.test(s)) return Number(s);
    if (/^\s*[+-]?(\d+\.\d*|\.\d+)(e[+-]?\d+)?\s*$/i.test(s)) return any ? Number(s) : rnd(Number(s));
    return er(`'${s}' isn't a number`, line);
  };

  // timers (1 TON, 2 TOF, 3 TP, 4 TONR), counters and edges. Places: 0 in, 1 pt, 2 q, 3 et, 4 start, 5 sum, 6 running, 7 cu, 8 cd, 9 r, 10 ld, 11 pv, 12 cv, 13 qu, 14 qd, 15 clk, 16 old, 17 kind
  const rf = b => {
    const kind = F[b + 17], el = now - F[b + 4], pt = F[b + 1];
    if (kind === 1) {
      F[b + 3] = F[b] ? Math.min(Math.max(el, 0), pt) : 0;
      F[b + 2] = F[b] && el >= pt ? 1 : 0;
    } else if (kind === 2 || kind === 3) {
      if (F[b + 6]) {
        F[b + 3] = Math.min(el, pt);
        if (el >= pt) F[b + 2] = F[b + 6] = 0;
      }
      if (kind === 3 && !F[b + 6] && !F[b]) F[b + 3] = 0;
    } else if (kind === 4) {
      if (F[b]) F[b + 3] = Math.min(F[b + 5] + el, pt);
      F[b + 2] = F[b + 2] || F[b + 3] >= pt && F[b] ? 1 : 0;
    }
  };
  const tm = (b, kind, on, pt, reset) => {
    F[b + 17] = kind;
    rf(b);
    if (pt !== undefined) F[b + 1] = pt;
    const was = F[b], go = on === undefined ? was : on ? 1 : 0;
    if (kind === 4 && reset) { F[b + 5] = F[b + 3] = F[b + 2] = 0; F[b + 4] = now; }
    if (go && !was) {
      if (kind !== 3 || !F[b + 6]) F[b + 4] = now;
      if (kind === 3 && !F[b + 6]) F[b + 2] = F[b + 6] = 1;
      if (kind === 2) { F[b + 2] = 1; F[b + 6] = F[b + 3] = 0; }
    }
    if (was && !go) {
      if (kind === 2) { F[b + 4] = now; F[b + 6] = 1; }
      if (kind === 4) F[b + 5] = F[b + 3];
    }
    F[b] = go;
    rf(b);
  };
  const ct = (b, kind, cu, cd, r, ld, pv) => {
    F[b + 17] = kind;
    if (pv !== undefined) F[b + 11] = pv;
    cu = cu ? 1 : 0; cd = cd ? 1 : 0;
    if (r) F[b + 12] = 0;
    else if (ld) F[b + 12] = F[b + 11];
    else F[b + 12] += (cu && !F[b + 7] ? 1 : 0) - (cd && !F[b + 8] ? 1 : 0);
    F[b + 7] = cu; F[b + 8] = cd;
    F[b + 13] = F[b + 12] >= F[b + 11] ? 1 : 0; F[b + 14] = F[b + 12] <= 0 ? 1 : 0;
    F[b + 2] = kind === 6 ? F[b + 14] : F[b + 13];
  };
  const tr = (b, kind, clk) => {
    F[b + 17] = kind;
    clk = clk === undefined ? F[b + 15] : clk ? 1 : 0;
    F[b + 2] = kind === 8 ? clk && !F[b + 16] ? 1 : 0 : !clk && F[b + 16] ? 1 : 0;
    F[b + 16] = F[b + 15] = clk;
  };
  const re = (v, at) => { const old = F[at]; F[at] = v ? 1 : 0; return v && !old ? 1 : 0; };
  const fe = (v, at) => { const old = F[at]; F[at] = v ? 1 : 0; return !v && old ? 1 : 0; };

  // watching a block: every run of it is kept with all values it used
  const span = D.spans;
  const hit = b => WB >= 0 ? b === WB : ++seen === WK;
  const enter = (no, b, refs) => {
    if (++depth > 24) er("blocks are nested more than 24 deep", 0);
    const m = { no, b, refs, up, from: C, t: null, n: null };
    log.push(m);
    up = log.length - 1;
    const [a, e] = span[no];
    T.fill(NaN, a, e);
    return m;
  };
  const leave = m => {
    const [a, e] = span[m.no];
    m.t = T.slice(a, e);
    m.n = N.slice(a, e);
    depth--;
    up = m.up;
  };

  /*PROGRAM*/

  function run(dt) {
    now += dt;
    depth = 0; up = -1; seen = 0; Q = 0;
    if (first) for (const f of start) f();
    for (const f of cyclic) f();
    first = false;
  }
  function reset() { F.set(F0); for (let k = 0; k < size; k++) S[k] = S0[k]; now = 0; first = true; }
  reset();
  const api = {
    F, S, F0, S0, D, Stop, run, reset,
    get now() { return now; }, get first() { return first; },
    save: () => ({ f: F.slice(), s: D.texts.map(k => S[k]), now, first }),
    load: x => { F.set(x.f); D.texts.forEach((k, i) => { S[k] = x.s[i]; }); now = x.now; first = x.first; },
    refresh: rf,
    // Runs one scan and keeps the values of one block (no, instance or call number) or of every block (no = -1).
    watched(dt, no, b = -1, k = 1) {
      W = no; WB = b; WK = k; log = [];
      let error = null;
      try { api.unit ? api.unit(dt) : run(dt); } catch (e) { if (!(e instanceof Stop)) throw e; error = e; }
      W = -2;
      return { log, error, calls: seen };
    },
    machine: typeof machine === "function" ? machine : null, off: typeof off === "object" ? off : [], held: typeof held === "object" ? held : new Set(),
    unit: typeof unitRun === "function" ? dt => { now += dt; depth = 0; up = -1; seen = 0; Q = 0; unitRun(); } : null,
  };
  return api;
}
