"""The pictures of a manual, as SVG: a screen at one moment, the steps of a sequence, and what happened over time."""
import math
import re

FONT = "'Source Sans 3','Segoe UI',Arial,sans-serif"
HEAD = "'Barlow Semi Condensed','Arial Narrow',Arial,sans-serif"


def esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def num(x):
    return f"{x:.2f}".rstrip("0").rstrip(".")


def wide(text, size, bold=False):
    """About how wide a text is. Good enough to wrap and center it."""
    w = 0
    for c in str(text):
        w += 0.27 if c in "il.,:;'|!I" else 0.33 if c in "fjrt()[]- " else 0.82 if c in "mwMW@%" else 0.62 if c.isupper() else 0.5
    return w * size * (1.06 if bold else 1)


def wrap(text, size, room, bold=False):
    out = []
    for para in str(text).split("\n"):
        line = ""
        for word in para.split(" "):
            if line and wide(line + " " + word, size, bold) > room:
                out.append(line)
                line = word
            else:
                line = f"{line} {word}" if line else word
        out.append(line)
    return out


# ---------- a screen ----------
def shown(item, get):
    """What an item looks like with the values of that moment: (style, text) or None when it's hidden."""
    st = {**item["s"], "left": item["x"], "top": item["Y"], "width": item["w"], "height": item["h"]}
    text, pv = item.get("T"), None
    for d in item["d"]:
        v = get(d["t"])
        if d.get("m"):
            v = next((r[2] for r in d["m"] if not isinstance(v, str) and r[0] <= v <= r[1]), None)
            if v is None:
                continue
        if d["p"] == "processvalue":
            pv = v
        elif d["p"] == "text":
            text = say(v)
        else:
            st[d["p"]] = v
    if item["y"] == "field":
        text = "" if pv is None else say(pv)
    if st.get("visible") in (0, False, 0.0) or st["width"] <= 0 or st["height"] <= 0:
        return None
    return st, text, pv


def say(v):
    if isinstance(v, bool):
        return "1" if v else "0"
    if isinstance(v, float):
        return num(v) if abs(v) < 1e7 else f"{v:.6g}"
    return str(v)


def screen(scr, get, calls=(), crop=None):
    """calls: [(number, item name)]. The numbers sit on the corner of their item. crop: (x, y, w, h)."""
    out, seen, words = [], {}, []
    x0, y0, W, H = crop or (0, 0, scr["w"], scr["h"])
    out.append(f'<rect width="{scr["w"]}" height="{scr["h"]}" fill="{esc(scr["bg"])}"/>')
    for n, i in enumerate(scr["i"]):
        s = shown(i, get)
        if s is None:
            continue
        st, text, pv = s
        x, y, w, h = (float(st[k]) for k in ("left", "top", "width", "height"))
        seen[i["n"].lower()] = (x, y, w, h, i, text)
        kind = i["y"]
        fill = st.get("backcolor") or {"button": "#dfe4e8", "field": "#ffffff", "line": "#7d8a94", "bar": "#e4e8ea", "switch": "#c3cad0"}.get(kind, "none")
        if kind == "text" and not st.get("backcolor"):
            fill = "none"
        bw = float(st.get("borderwidth", 1 if kind in ("button", "field", "bar") else 0))
        r = min(float(st.get("radius", 0)), w / 2, h / 2)
        o = f' opacity="{num(float(st["opacity"]))}"' if "opacity" in st else ""
        line = f' stroke="{esc(st.get("bordercolor", "#7d8a94"))}" stroke-width="{num(bw)}"' if bw else ""
        if kind == "circle":
            out.append(f'<ellipse cx="{num(x + w / 2)}" cy="{num(y + h / 2)}" rx="{num(w / 2)}" ry="{num(h / 2)}" fill="{esc(fill)}"{line}{o}/>')
        elif fill != "none" or bw:
            out.append(f'<rect x="{num(x + bw / 2)}" y="{num(y + bw / 2)}" width="{num(max(0, w - bw))}" height="{num(max(0, h - bw))}" rx="{num(r)}" fill="{esc(fill)}"{line}{o}/>')
        if kind == "bar" and isinstance(pv, (int, float)):
            f = max(0, min(100, float(pv))) / 100 * h
            out.append(f'<rect x="{num(x)}" y="{num(y + h - f)}" width="{num(w)}" height="{num(f)}" fill="#2f6fde"/>')
        if text and kind in ("text", "button", "field", "other"):
            size, bold = float(st.get("fontsize", 16)), bool(st.get("bold"))
            lines = wrap(text, size, w + size * .4, bold)
            mid = kind != "text"
            step = size * 1.2
            top = y + (h - step * len(lines)) / 2 + size * .93 if mid else y + size * .98
            most = max(wide(t, size, bold) for t in lines)
            words.append((x + (w - most) / 2 if mid else x, top - size * .8, most, step * len(lines)))
            if not mid:                     # a text is as big as its letters, not as its frame
                seen[i["n"].lower()] = (x, top - size * .8, min(w, most), step * len(lines), i, text)
            color = st.get("forecolor") if isinstance(st.get("forecolor"), str) else "#1c2329"
            spans = "".join(f'<tspan x="{num(x + w / 2 if mid else x)}" y="{num(top + k * step)}">{esc(t)}</tspan>' for k, t in enumerate(lines))
            out.append(f'<text font-size="{num(size)}"{" font-weight=" + chr(34) + "600" + chr(34) if bold else ""}{" text-anchor=" + chr(34) + "middle" + chr(34) if mid else ""} fill="{esc(color)}"{o}>{spans}</text>')
    k = W / 1280
    R = 17 * k
    marks, taken = [], []
    # what a number must not cover: texts, and small things like a lamp
    busy = [t for t in words if t] + [v[:4] for v in seen.values() if v[2] < 60 and v[3] < 60 and v[4]["y"] in ("rect", "circle", "bar", "switch")]
    for no, name in calls:
        if name.lower() not in seen:
            raise KeyError(name)
        x, y, w, h, _, _ = seen[name.lower()]
        q, out_ = R * .35, R * 1.15
        spots = [(x - q, y - q), (x - out_, y + h / 2), (x + w + q, y - q), (x - q, y + h + q), (x + w + q, y + h + q), (x + w + out_, y + h / 2), (x + w / 2, y - out_), (x + w / 2, y + h + out_),
                 (x + R, y + R), (x + w - R, y + R), (x + w - R, y + h / 2)]
        spots = [(min(max(a, x0 + R + 2 * k), x0 + W - R - 2 * k), min(max(b, y0 + R + 2 * k), y0 + H - R - 2 * k)) for a, b in spots]
        a, b = min(spots, key=lambda s: sum(hits(s, R, t) for t in busy) + 4 * sum(max(0, 1 - math.dist(s, t) / (2.1 * R)) for t in taken) + .02 * spots.index(s))
        taken.append((a, b))
        marks.append(f'<g><circle cx="{num(a)}" cy="{num(b)}" r="{num(R)}" fill="#fff"/><circle cx="{num(a)}" cy="{num(b)}" r="{num(R - 2.5 * k)}" fill="var(--accent)"/>'
                     f'<text x="{num(a)}" y="{num(b + 7 * k)}" font-family="{HEAD}" font-weight="700" font-size="{num(20 * k)}" fill="var(--on-accent)" text-anchor="middle">{no}</text></g>')
    return f'<svg class="screen" viewBox="{num(x0)} {num(y0)} {num(W)} {num(H)}" font-family="{FONT}" role="img">' + "".join(out + marks) + "</svg>", seen


def hits(spot, r, box):
    """How much of a round number lies on a box, 0 to 1."""
    x, y, w, h = box
    dx, dy = min(spot[0] + r, x + w) - max(spot[0] - r, x), min(spot[1] + r, y + h) - max(spot[1] - r, y)
    return dx * dy / (4 * r * r) if dx > 0 and dy > 0 else 0


# ---------- the steps of a sequence ----------
def steps(chain, side, moves):
    """chain and side: [(number, name)]. moves: [(from, to)], to None = back to where it was."""
    W, gap, per = 700, 22, 7
    rows = [chain[i:i + per] for i in range(0, len(chain), per)] if len(chain) > per else [chain]
    if len(rows) > 1 and len(rows[-1]) < 3:
        half = math.ceil(len(chain) / 2)
        rows = [chain[:half], chain[half:]]
    per = max(len(r) for r in rows)
    bw, bh, rowgap = min(150, (W - gap * (per - 1)) / per), 62, 46
    order = [n for n, _ in chain]
    skips = [(a, b) for a, b in moves if a in order and b in order and order.index(b) != order.index(a) + 1]
    home = [(a, b) for a, b in skips if a == order[-1] and b == order[0]]
    other = [m for m in skips if m not in home]
    top = 26 + (16 * len(other) if other else 0) if home or other else 6
    at, out, y = {}, [], top
    left = (W - (bw * per + gap * (per - 1))) / 2
    for r in rows:
        for k, (n, name) in enumerate(r):
            x = left + k * (bw + gap)
            at[n] = (x, y)
        y += bh + rowgap
    y -= rowgap
    for (a, _), (b, _) in zip(chain, chain[1:]):
        (xa, ya), (xb, yb) = at[a], at[b]
        if (a, b) not in moves and (None, b) not in moves:
            continue
        if ya == yb:
            out.append(arrow(f"M{num(xa + bw)} {num(ya + bh / 2)}H{num(xb)}"))
        else:
            m = ya + bh + rowgap / 2
            out.append(arrow(f"M{num(xa + bw / 2)} {num(ya + bh)}V{num(m)}H{num(xb + bw / 2)}V{num(yb)}"))
    if home:
        (xa, ya), (xb, yb) = at[order[-1]], at[order[0]]
        if len(rows) == 1:
            out.append(arrow(f"M{num(xa + bw / 2)} {num(ya)}V10H{num(xb + bw / 2)}V{num(yb)}", True))
        else:
            out.append(arrow(f"M{num(xa + bw)} {num(ya + bh / 2)}H{W - 3}V10H{num(xb + bw / 2)}V{num(yb)}", True))
    for k, (a, b) in enumerate(other):
        (xa, ya), (xb, yb) = at[a], at[b]
        h = min(ya, yb) - 14 - 14 * k
        f, t = (.64, .36) if xa < xb else (.36, .64)
        out.append(arrow(f"M{num(xa + bw * f)} {num(ya)}V{num(h)}H{num(xb + bw * t)}V{num(yb)}", True))
    for n, name in chain:
        x, by = at[n]
        out.append(box(x, by, bw, bh, n, name))
    right = left + bw * per + gap * (per - 1)
    for n, name in side:
        y += 40
        into = [a for a, b in moves if b == n]
        back = [b for a, b in moves if a == n]
        remembered = {a for a, b in moves if b == n}
        last = rows[-1]
        for k, (s, _) in enumerate(last):
            x, by = at[s]
            if s in into:
                out.append(arrow(f"M{num(x + bw * .36)} {num(by + bh)}V{num(y)}"))
            if s in back or None in back and s in remembered:
                out.append(arrow(f"M{num(x + bw * .64)} {num(y)}V{num(by + bh)}", True))
        out.append(f'<rect x="{num(left)}" y="{num(y)}" width="{num(right - left)}" height="34" rx="3" class="side"/>')
        out.append(f'<text x="{num(left + 12)}" y="{num(y + 22.5)}" class="sn">{n}</text><text x="{num(left + 44)}" y="{num(y + 22.5)}" class="st">{esc(name)}</text>')
        y += 34
    return f'<svg class="steps" viewBox="0 0 {W} {num(y + 4)}" role="img"><defs><marker id="tip" viewBox="0 0 8 8" refX="7.4" refY="4" markerWidth="8" markerHeight="8" orient="auto" markerUnits="userSpaceOnUse"><path d="M0 .6L7.6 4L0 7.4Z"/></marker></defs>' + "".join(out) + "</svg>"


def arrow(d, light=False):
    return f'<path class="ar{" lt" if light else ""}" d="{d}" marker-end="url(#tip)"/>'


def box(x, y, w, h, n, name):
    size = 13.5
    lines = wrap(name, size, w - 12, True)
    if len(lines) > 2 or any(wide(t, size, True) > w - 8 for t in lines):
        size = 11.5
        lines = wrap(name, size, w - 10, True)[:3]
    top = y + 18 + (h - 18 - len(lines) * size * 1.12) / 2 + size * .82
    return (f'<rect x="{num(x)}" y="{num(y)}" width="{num(w)}" height="{h}" rx="3" class="bx"/><text x="{num(x + 7)}" y="{num(y + 15)}" class="bn">{n}</text>'
            + "".join(f'<text x="{num(x + w / 2)}" y="{num(top + k * size * 1.12)}" class="bt" font-size="{size}">{esc(t)}</text>' for k, t in enumerate(lines)))


# ---------- what happened over time ----------
def nice(span, most):
    """A round step that gives at most that many marks."""
    for s in (1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600, 7200):
        if span / s <= most:
            return s
    return 3600 * math.ceil(span / most / 3600)


def clock(s, step):
    if step >= 60:
        return f"{s // 60:g} min" if s % 60 == 0 else f"{s // 60:g}:{s % 60:02g}"
    return f"{s:g} s"


def trend(lanes, end):
    """lanes: [{kind: state|bit|value, name, unit, points: [(seconds, value)], names: {number: text}}]. Points only where it changes, values every scan."""
    W, L = 700, 128
    R = W - 8
    X = lambda t: L + (R - L) * t / end  # noqa: E731
    out, y = [], 4
    step = nice(end, 9)
    body = []
    for ln in lanes:
        pts = ln["points"]
        if ln["kind"] == "state":
            h = 30
            spans = [(a, pts[k + 1][0] if k + 1 < len(pts) else end, v) for k, (a, v) in enumerate(pts)]
            for a, b, v in spans:
                x, w = X(a), X(b) - X(a)
                name = str(ln["names"].get(v, v))
                body.append(f'<rect x="{num(x)}" y="{num(y)}" width="{num(max(.8, w - 1.2))}" height="{h}" class="sb{" off" if v in ln.get("quiet", ()) else ""}"/>')
                lines = wrap(name, 11.5, w - 8, True)
                if len(lines) <= 2 and all(wide(t, 11.5, True) <= w - 5 for t in lines):
                    for k, t in enumerate(lines):
                        body.append(f'<text x="{num(x + w / 2)}" y="{num(y + h / 2 + 4 + (k - (len(lines) - 1) / 2) * 12.5)}" class="stt{" off" if v in ln.get("quiet", ()) else ""}">{esc(t)}</text>')
        elif ln["kind"] == "bit":
            h = 15
            body.append(f'<path d="M{L} {y + h}H{R}" class="base"/>')
            for k, (a, v) in enumerate(pts):
                if v:
                    b = pts[k + 1][0] if k + 1 < len(pts) else end
                    body.append(f'<rect x="{num(X(a))}" y="{num(y + 2)}" width="{num(max(1.4, X(b) - X(a)))}" height="{h - 2}" class="bit"/>')
        else:
            h = 84
            hi, lo = max(v for _, v in pts), min(0, min(v for _, v in pts))
            tick = 10 ** math.floor(math.log10(max(hi - lo, 1e-6)))
            tick = next(tick * m for m in (.2, .5, 1, 2, 5) if (hi - lo) / (tick * m) <= 4)
            top = math.ceil(hi / tick - 1e-9) * tick or tick
            Y = lambda v: y + h - (h - 4) * (v - lo) / (top - lo)  # noqa: E731,B023
            v = lo
            while v <= top + tick / 100:
                body.append(f'<path d="M{L} {num(Y(v))}H{R}" class="{"base" if v == lo else "grid"}"/><text x="{L - 6}" y="{num(Y(v) + 3.5)}" class="yt">{num(v)}</text>')
                v += tick
            thin = [p for k, p in enumerate(pts) if k in (0, len(pts) - 1) or p[1] != pts[k - 1][1] or p[1] != pts[k + 1][1]]
            every = max(1, len(thin) // 500)
            body.append('<path class="cv" d="M' + "L".join(f"{num(X(t))} {num(Y(v))}" for k, (t, v) in enumerate(thin) if k % every == 0 or k == len(thin) - 1) + '"/>')
        label = wrap(ln["name"] + (f", {ln['unit']}" if ln.get("unit") else ""), 12.5, L - (34 if ln["kind"] == "value" else 8))
        for k, t in enumerate(label[:3]):
            body.append(f'<text x="0" y="{num(y + (h / 2 + 4 if ln["kind"] != "value" else 14) + (k - (len(label) - 1) / 2 if ln["kind"] != "value" else k) * 13)}" class="ln">{esc(t)}</text>')
        y += h + (9 if ln["kind"] == "bit" else 14)
    t = 0
    while t <= end + 1e-6:
        out.append(f'<path d="M{num(X(t))} 0V{num(y)}" class="tm"/>')
        late = X(t) > W - 20                # the last one would run off the edge
        body.append(f'<text x="{num(W - 1 if late else X(t))}" y="{num(y + 13)}" class="tt"{" style=" + chr(34) + "text-anchor:end" + chr(34) if late else ""}>{clock(t, step)}</text>')
        t += step
    return f'<svg class="trend" viewBox="0 0 {W} {num(y + 17)}" role="img">' + "".join(out + body) + "</svg>"


def color(text):
    """(accent, what's readable on it)."""
    m = re.fullmatch(r"#?([0-9a-fA-F]{6})", text.strip())
    if not m:
        raise ValueError(f"color '{text}' has to look like #005387")
    r, g, b = (int(m.group(1)[k:k + 2], 16) / 255 for k in (0, 2, 4))
    lin = [c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4 for c in (r, g, b)]
    lum = .2126 * lin[0] + .7152 * lin[1] + .0722 * lin[2]
    return "#" + m.group(1), "#ffffff" if 1.05 / (lum + .05) >= (lum + .05) / .05 else "#000000"
