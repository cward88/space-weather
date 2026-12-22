// Draws the graphs as SVG (no libraries) and keeps the page fresh without reloading it.
"use strict";
const CHARTS = JSON.parse(document.getElementById("chart-config").textContent);
const COLORS = ["var(--series-1)", "var(--series-2)"];
const HEIGHT = 210, PAD = { top: 14, right: 58, bottom: 24, left: 46 };
const holder = document.getElementById("charts");
let hours = 24, latest = null, request = 0;

function svg(name, attrs, parent) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", name);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  if (parent) parent.append(node);
  return node;
}
function html(name, text, parent, cls) {
  const node = document.createElement(name);
  if (text != null) node.textContent = text;
  if (cls) node.className = cls;
  if (parent) parent.append(node);
  return node;
}
function label(parent, text, x, y, anchor, cls) {
  svg("text", { x, y, "text-anchor": anchor, class: cls || "" }, parent).textContent = text;
}
function flareClass(flux) {
  for (const [letter, floor] of [["X", 1e-4], ["M", 1e-5], ["C", 1e-6], ["B", 1e-7]])
    if (flux >= floor) return letter + (flux / floor).toFixed(1);
  return "A" + (flux / 1e-8).toFixed(1);
}
const format = (c, v) => c.flare ? flareClass(v) : v.toFixed(c.digits);
const withUnit = (c, v) => (format(c, v) + " " + c.unit).trim();
const when = t => new Date(t * 1000).toISOString().slice(0, 16).replace("T", " ");

function niceTicks(lo, hi) {
  if (lo === hi) { lo -= 2; hi += 2; } // a single value still needs a scale
  const raw = (hi - lo) / 4, power = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 5, 10].map(m => m * power).find(s => s >= raw);
  const ticks = [];
  for (let i = Math.floor(lo / step); i <= Math.ceil(hi / step); i++) ticks.push(i * step);
  return ticks;
}
function yScale(c, values) {
  let ticks, lo, hi;
  if (c.log) {
    lo = Math.min(c.domain[0], ...values.filter(v => v > 0));
    hi = Math.max(c.domain[1], ...values);
    lo = Math.floor(Math.log10(lo) + 1e-9); hi = Math.ceil(Math.log10(hi) - 1e-9);
    ticks = Array.from({ length: hi - lo + 1 }, (_, i) => 10 ** (lo + i));
  } else if (c.domain) {
    [lo, hi] = c.domain; ticks = c.ticks;
  } else {
    const all = values.concat(c.ref ? [c.ref.value] : [], c.zero ? [0] : []);
    ticks = niceTicks(Math.min(...all), Math.max(...all));
    lo = ticks[0]; hi = ticks[ticks.length - 1];
  }
  const span = HEIGHT - PAD.top - PAD.bottom;
  const y = v => {
    const p = c.log ? Math.log10(Math.max(v, 10 ** lo)) : v;
    return PAD.top + span * (1 - (p - lo) / (hi - lo));
  };
  return { y, ticks };
}
function tickText(c, v) {
  if (c.flare) return { "-8": "A", "-7": "B", "-6": "C", "-5": "M", "-4": "X", "-3": "X10" }[Math.round(Math.log10(v))] || "";
  return String(+v.toPrecision(6));
}
function timeTicks(start, end) {
  const step = 3600 * (hours <= 24 ? 6 : hours <= 168 ? 24 : 120), out = [];
  for (let t = Math.ceil(start / step) * step; t <= end; t += step) out.push(t);
  return out.map(t => [t, hours <= 24 ? when(t).slice(11)
    : new Date(t * 1000).toLocaleDateString("en", { month: "short", day: "numeric", timeZone: "UTC" })]);
}

function makeCard(c) {
  const card = html("section", null, holder, "card");
  html("h3", c.title + (c.unit ? ` (${c.unit})` : ""), card);
  c.note = html("p", "", card, "dim");
  if (c.series.length > 1) {
    const legend = html("p", null, card, "legend");
    c.series.forEach((s, i) => {
      const item = html("span", null, legend);
      html("i", null, item, "key").style.borderColor = COLORS[i];
      item.append(s.label);
    });
  }
  c.svg = svg("svg", { role: "img", tabindex: 0, "aria-label": c.title + " graph. Arrow keys step through values." }, card);
  c.tip = html("div", null, card, "tip"); c.tip.hidden = true;
  c.details = html("details", null, card);
  html("summary", "Show as table", c.details);
  c.rows = html("div", null, c.details, "rows");
  c.details.addEventListener("toggle", () => fillTable(c));
  c.svg.addEventListener("pointermove", e => {
    if (!c.times || !c.times.length) return;
    const t = c.fromX(e.clientX - c.svg.getBoundingClientRect().left);
    let best = 0;
    c.times.forEach((x, i) => { if (Math.abs(x + c.half - t) < Math.abs(c.times[best] + c.half - t)) best = i; });
    point(c, best);
  });
  c.svg.addEventListener("pointerleave", () => unpoint(c));
  c.svg.addEventListener("blur", () => unpoint(c));
  c.svg.addEventListener("focus", () => { if (c.times && c.times.length) point(c, c.times.length - 1); });
  c.svg.addEventListener("keydown", e => {
    const step = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
    if (!step || c.at == null) return;
    e.preventDefault();
    point(c, Math.min(c.times.length - 1, Math.max(0, c.at + step)));
  });
}
function unpoint(c) { c.at = null; c.tip.hidden = true; if (c.cross) c.cross.replaceChildren(); }
function point(c, index) {
  c.at = index;
  const t = c.times[index], x = c.x(t + c.half);
  c.cross.replaceChildren();
  svg("line", { x1: x, x2: x, y1: PAD.top, y2: HEIGHT - PAD.bottom, stroke: "var(--ink-2)" }, c.cross);
  c.tip.replaceChildren();
  html("div", when(t) + " UTC", c.tip, "dim");
  c.series.forEach((s, i) => {
    const v = c.lookup[i].get(t);
    if (v == null) return;
    const row = html("div", null, c.tip);
    html("i", null, row, "key").style.borderColor = COLORS[i];
    html("strong", withUnit(c, v), row);
    row.append(" " + s.label);
    if (c.type !== "bar") svg("circle", { cx: x, cy: c.y(v), r: 4, fill: COLORS[i], stroke: "var(--surface)", "stroke-width": 2 }, c.cross);
  });
  if (c.ref) html("div", c.ref.label, c.tip, "dim");
  c.tip.hidden = false;
  const card = c.svg.parentNode, box = c.svg.getBoundingClientRect(), outer = card.getBoundingClientRect();
  const left = box.left - outer.left + x, room = card.clientWidth;
  c.tip.style.top = box.top - outer.top + 8 + "px";
  c.tip.style.left = (left + c.tip.offsetWidth + 16 < room ? left + 12 : Math.max(4, left - c.tip.offsetWidth - 12)) + "px";
}
function fillTable(c) {
  if (!c.details.open || !c.times) return;
  const table = html("table");
  const head = html("tr", null, table);
  ["Time (UTC)", ...c.series.map(s => s.label)].forEach(h => html("th", h, head));
  [...c.times].reverse().forEach(t => {
    const row = html("tr", null, table);
    html("td", when(t), row);
    c.lookup.forEach(m => html("td", m.has(t) ? withUnit(c, m.get(t)) : "", row));
  });
  c.rows.replaceChildren(table);
}
function draw(c) {
  const data = c.series.map(s => latest.series[s.metric]);
  c.lookup = data.map(d => new Map(d));
  c.times = [...new Set(data.flat().map(p => p[0]))].sort((a, b) => a - b);
  c.half = c.type === "bar" ? 5400 : 0; // Kp covers 3 h from its timestamp
  const minutes = latest.bucket / 60;
  c.note.textContent = !c.times.length ? "No data in this range"
    : c.times.length === 1 ? "Only one reading in this range"
    : c.gap > 0 && c.gap <= 30 && minutes > 5 ? `${minutes}-minute ${c.agg === "max" ? "peaks" : "averages"}` : "";
  const root = c.svg, width = root.clientWidth, right = width - PAD.right;
  root.replaceChildren(); c.tip.hidden = true; c.at = null;
  const { start, end } = latest;
  c.x = t => PAD.left + (t - start) / (end - start) * (right - PAD.left);
  c.fromX = x => start + (x - PAD.left) / (right - PAD.left) * (end - start);
  const { y, ticks } = yScale(c, data.flat().map(p => p[1]));
  c.y = y;
  for (const v of ticks) {
    const base = c.type === "bar" && v === 0 || c.zero && v === 0;
    svg("line", { x1: PAD.left, x2: right, y1: y(v), y2: y(v), stroke: base ? "var(--axis)" : "var(--grid)" }, root);
    label(root, tickText(c, v), PAD.left - 8, y(v) + 4, "end");
  }
  for (const [t, text] of timeTicks(start, end)) label(root, text, c.x(t), HEIGHT - 6, "middle");

  if (c.type === "bar") {
    const slot = c.x(start + 10800) - PAD.left, w = Math.min(24, Math.max(1, slot - 2));
    for (const [t, v] of data[0]) {
      const x0 = Math.max(PAD.left, c.x(t + 5400) - w / 2), x1 = Math.min(right, c.x(t + 5400) + w / 2);
      const h = y(0) - y(v), r = Math.min(4, (x1 - x0) / 2, h);
      if (h > 0 && x1 > x0) svg("path", { fill: COLORS[0], d:
        `M${x0},${y(0)}V${y(v) + r}Q${x0},${y(v)} ${x0 + r},${y(v)}H${x1 - r}Q${x1},${y(v)} ${x1},${y(v) + r}V${y(0)}Z` }, root);
    }
  }
  if (c.ref) {
    svg("line", { x1: PAD.left, x2: right, y1: y(c.ref.value), y2: y(c.ref.value),
      stroke: "var(--ink-2)", "stroke-width": 1.5, "stroke-dasharray": "6 4" }, root);
    label(root, c.ref.label, right, y(c.ref.value) - 5, "end");
  }
  if (c.type !== "bar") {
    const gap = Math.max(c.gap * 60, latest.bucket * 3), ends = [];
    data.forEach((d, i) => {
      if (!d.length) return;
      const path = d.map(([t, v], k) => (k && t - d[k - 1][0] <= gap ? "L" : "M") + c.x(t).toFixed(1) + "," + y(v).toFixed(1));
      svg("path", { d: path.join(""), fill: "none", stroke: COLORS[i], "stroke-width": 2, "stroke-linejoin": "round", "stroke-linecap": "round" }, root);
      const [t, v] = d[d.length - 1];
      svg("circle", { cx: c.x(t), cy: y(v), r: 4, fill: COLORS[i], stroke: "var(--surface)", "stroke-width": 2 }, root);
      ends.push([c.x(t), y(v), format(c, v)]);
    });
    if (ends.length < 2 || Math.abs(ends[0][1] - ends[1][1]) > 14)
      ends.forEach(([x, yy, text]) => label(root, text, x + 8, yy + 4, "start", "end"));
  }
  c.cross = svg("g", {}, root);
  fillTable(c);
}

async function loadCharts() {
  const mine = ++request;
  try {
    const resp = await fetch("/api/charts?hours=" + hours);
    if (!resp.ok) throw new Error(resp.status);
    const data = await resp.json();
    if (mine !== request) return; // a newer range was picked meanwhile
    latest = data;
    CHARTS.forEach(c => { if (c.at == null) draw(c); });
    holder.classList.remove("loading");
  } catch (err) { console.error("charts:", err); }
}
async function refreshText() {
  try {
    const resp = await fetch("/");
    if (!resp.ok) throw new Error(resp.status);
    const page = new DOMParser().parseFromString(await resp.text(), "text/html");
    for (const fresh of page.querySelectorAll("[data-live]")) {
      const old = document.getElementById(fresh.id);
      const open = new Set([...old.querySelectorAll("details[open] summary")].map(s => s.textContent));
      fresh.querySelectorAll("details").forEach(d => { d.open = open.has(d.querySelector("summary").textContent); });
      old.replaceWith(fresh);
    }
    document.getElementById("offline").hidden = true;
  } catch (err) { document.getElementById("offline").hidden = false; }
}

CHARTS.forEach(makeCard);
document.querySelectorAll(".ranges button").forEach(b => b.addEventListener("click", () => {
  hours = +b.dataset.hours;
  document.querySelectorAll(".ranges button").forEach(o => o.setAttribute("aria-pressed", o === b));
  CHARTS.forEach(unpoint);
  holder.classList.add("loading");
  loadCharts();
}));
let lastWidth = 0;
new ResizeObserver(() => {
  if (latest && holder.clientWidth !== lastWidth) CHARTS.forEach(draw);
  lastWidth = holder.clientWidth;
}).observe(holder);
loadCharts();
setInterval(() => { loadCharts(); refreshText(); }, 60000);
