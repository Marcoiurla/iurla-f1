"use strict";
/* The address holds the whole state of the page, so every analysis can be shared:
   #2026/23/R/duel?a=VER:12&b=NOR:12     #season/2026 */

const $ = (s, el = document) => el.querySelector(s);
const main = $("#main");
const INK = "#f0f1f3", SOFT = "#a2a7b2", LINE = "#2b2f38", CARD = "#16181d", RAISED = "#1f2229";
const TYRES = { SOFT: "#f0484a", MEDIUM: "#f5c518", HARD: "#e8e8e8", INTERMEDIATE: "#3fb950", WET: "#3f8cff" };
const TABS = {
  race: [["overview", "Overview"], ["story", "Race story"], ["pace", "Pace"], ["strategy", "Tyres & strategy"], ["duel", "Telemetry"], ["energy", "Energy"], ["weather", "Conditions"]],
  timed: [["overview", "Overview"], ["laps", "Lap times"], ["runs", "Long runs"], ["duel", "Telemetry"], ["energy", "Energy"], ["weather", "Conditions"]],
};
let calendar, S, charts = [], stopPlay = () => {}, visit = 0;
let shown = null;                       // drivers selected in the race charts
let compared = [];                      // the two laps of the duel on the page, for the names of the pictures
let runners = null;                     // drivers selected in the long runs and in the battery chart
const duels = {};                       // the last two laps compared in every session: they are still there when the user comes back

const esc = v => String(v ?? "").replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
const lapTime = s => s == null ? "–" : `${Math.floor(Math.round(s * 1000) / 60000)}:${((Math.round(s * 1000) % 60000) / 1000).toFixed(3).padStart(6, "0")}`;
const signed = (v, d = 3) => v == null ? "–" : `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v).toFixed(d)}`;
const range = n => [...Array(n).keys()];
const tyreName = c => t(c && c !== "UNKNOWN" ? c[0] + c.slice(1).toLowerCase() : "Unknown");
const tyre = c => `<i class="tyre" style="--t:${TYRES[c] || SOFT}"></i>${tyreName(c)}`;
const driver = (code, from = S) => from.drivers.find(d => d.code === code);
const tag = code => `<i class="tag" style="--c:${colorOf(code)}"></i>${esc(code)}`;

/* ---------------------------------------------------------------- colours */

function oklab(hex) {
  const [r, g, b] = [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16) / 255).map(v => v <= .04045 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4);
  const l = Math.cbrt(.4122214708 * r + .5363325363 * g + .0514459929 * b), m = Math.cbrt(.2119034982 * r + .6806995451 * g + .1073969566 * b), s = Math.cbrt(.0883024619 * r + .2817188376 * g + .6299787005 * b);
  return [.2104542553 * l + .793617785 * m - .0040720468 * s, 1.9779984951 * l - 2.428592205 * m + .4505937099 * s, .0259040371 * l + .7827717662 * m - .808675766 * s];
}
const distance = (a, b) => { const p = oklab(a), q = oklab(b); return 100 * Math.hypot(...p.map((v, i) => v - q[i])); };
const mix = (hex, other, k) => "#" + [1, 3, 5].map(i => Math.round(parseInt(hex.slice(i, i + 2), 16) * (1 - k) + parseInt(other.slice(i, i + 2), 16) * k).toString(16).padStart(2, "0")).join("");
// team colours; the second driver of a team, in alphabetical order, has a lighter shade
const shade = (color, second) => second ? mix(color, "#ffffff", .5) : color;
const colorOf = (code, from = S) => {
  const d = driver(code, from);
  return d ? shade(d.color, from.drivers.some(x => x.team === d.team && x.code < code)) : SOFT;
};
// a text in the team colour, light enough to be read
const readable = color => { let c = color; while (oklab(c)[0] < .68) c = mix(c, "#ffffff", .12); return c; };
// in a duel the two colours must be clearly different: the plain team colours when they are, then a
// lighter shade of one of them, and white only when nothing else works
const duelColors = (a, b, from, fromB) => {
  const x = driver(a, from).color, y = driver(b, fromB).color, light = c => mix(c, "#ffffff", .5);
  const pairs = [[x, y], [colorOf(a, from), colorOf(b, fromB)], [x, light(y)], [light(x), y], [x, "#ffffff"]];
  return pairs.find(([p, q]) => distance(p, q) >= 18) || [x, "#338ced"];
};

/* ---------------------------------------------------------------- cards, tables, charts */

/* `sort`, one letter per column: a = the first click sorts from the lowest, d = from the highest,
   D = the same, and a dash counts as zero, "-" = the column cannot be sorted */
function table(head, rows, left = 1, sort = "") {
  return `<div class="scroll"><table><thead><tr>${head.map((h, i) => `<th class="${i < left ? "l" : ""}">${sort[i] && sort[i] !== "-" ? `<button type="button" data-sort="${sort[i]}">${t(h)}</button>` : t(h)}</th>`).join("")}</tr></thead><tbody>${
    rows.map(r => `<tr>${r.map((c, i) => typeof c === "object" && c ? `<td class="${c.cls}">${c.html}</td>` : `<td class="${i < left ? "l" : ""}">${c ?? "–"}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
}

const cellValue = (text, zero) => {
  const s = text.replace("−", "-").replace("▼ ", "-").replace(/[+▲%]|\s*s$/g, "").trim(), time = /^(\d+):(\d+\.\d+)$/.exec(s);
  return s === "–" || s === "" ? (zero ? 0 : null) : time ? time[1] * 60 + +time[2] : /^-?[\d.]+(?!\S)/.test(s) ? parseFloat(s) : s.toLowerCase();
};
document.addEventListener("click", e => {
  const b = e.target.closest("[data-sort]");
  if (!b) return;
  const th = b.parentNode, body = $("tbody", th.closest("table")), i = th.cellIndex, zero = b.dataset.sort === "D";
  const up = th.ariaSort ? th.ariaSort === "descending" : b.dataset.sort === "a";
  body.rowsInOrder ||= [...body.rows];
  const value = new Map(body.rowsInOrder.map(r => [r, cellValue(r.cells[i].textContent, zero)]));
  body.append(...[...body.rowsInOrder].sort((r, q) => {
    const x = value.get(r), y = value.get(q);
    if (x === null || y === null) return (x === null) - (y === null);      // no value: always at the bottom
    return (typeof x === "string" || typeof y === "string" ? String(x).localeCompare(String(y)) : x - y) * (up ? 1 : -1);
  }));
  for (const other of th.parentNode.cells) other.ariaSort = null;
  th.ariaSort = up ? "ascending" : "descending";
});

function card(parent, { title, sub = "", width = "", html = "", height = 0, option, data, picture }) {
  title = t(title); sub = t(sub);
  const el = document.createElement("section");
  el.className = `card ${width}`;
  el.innerHTML = `<header><div><h2>${title}</h2>${sub ? `<p class="sub">${sub}</p>` : ""}</div><div class="tools"></div></header>${html}`;
  parent.append(el);
  if (!option) return el;
  const box = document.createElement("div");
  box.className = "chart"; box.style.height = `${height}px`;
  box.setAttribute("role", "img"); box.setAttribute("aria-label", title);
  el.append(box);
  const chart = echarts.init(box, null, { renderer: "canvas" });
  chart.setOption(base(option));
  charts.push(chart); el.chart = chart;
  const tools = $(".tools", el);
  if (data) {
    const view = document.createElement("div"); view.hidden = true; el.append(view);
    button(tools, "Table", b => {
      view.hidden = !view.hidden; box.hidden = !view.hidden;
      if (!view.innerHTML) view.innerHTML = table(...data());
      b.textContent = t(view.hidden ? "Table" : "Chart");
      if (view.hidden) chart.resize();
    });
  }
  button(tools, "Save", () => savePicture(chart, title, picture));
  return el;
}
function button(parent, text, click, cls = "") {
  const b = document.createElement("button");
  b.type = "button"; b.textContent = t(text); b.className = cls; b.onclick = () => click(b);
  parent.append(b); return b;
}
// Chart, Grand Prix, session and drivers: Telemetry_Abu_Dhabi_2026_Qualifying_VER_HAD
const pageTitle = () => document.title.replace(` — ${SITE_NAME}`, "");
const fileName = (...parts) => parts.join(" ").normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/[^A-Za-z0-9]+/g, "_").replace(/^_|_$/g, "");
// the name of the site in the middle of the picture, behind the lines of the chart
function watermark(g, x, y, width, height) {
  g.save();
  g.font = "800 100px system-ui, sans-serif"; g.textAlign = "center"; g.textBaseline = "middle"; g.fillStyle = "rgba(255,255,255,.26)";
  const size = Math.min(100 * Math.max(width * .17, 200) / g.measureText(SITE_NAME).width, height * .3);
  g.font = `800 ${size}px system-ui, sans-serif`; g.fillText(SITE_NAME, x + width / 2, y + height / 2);
  g.restore();
}
/* `picture`: `rows` drawn under the title (see pictureRow), `clean(on)` hides what is only useful on the page */
function savePicture(chart, title, { rows = [], clean, crop = 0 } = {}) {
  const img = new Image();
  img.onload = () => {
    const pad = 40, top = 110 + rows.length * 48, c = document.createElement("canvas"), g = c.getContext("2d");
    c.width = img.width + pad * 2; c.height = img.height - crop * 2 + top + 60;
    g.fillStyle = CARD; g.fillRect(0, 0, c.width, c.height);
    g.fillStyle = INK; g.font = "700 34px system-ui, sans-serif"; g.fillText(title, pad, 52);
    g.fillStyle = SOFT; g.font = "24px system-ui, sans-serif"; g.fillText(pageTitle(), pad, 88);
    rows.forEach((r, i) => pictureRow(g, r, pad, 138 + i * 48, img.width));
    watermark(g, pad, top, img.width, img.height - crop * 2);
    g.drawImage(img, pad, top);
    g.fillStyle = CARD; g.fillRect(0, c.height - 60, c.width, 60);
    g.fillStyle = SOFT; g.font = "22px system-ui, sans-serif"; g.fillText(`${SITE_NAME} · Powered by Marco Iurlandino`, pad, c.height - 22);
    const a = document.createElement("a");
    a.download = `${fileName(title, pageTitle(), ...compared)}.png`; a.href = c.toDataURL("image/png"); a.click();
  };
  clean?.(true);
  img.src = chart.getDataURL({ pixelRatio: 2, backgroundColor: "transparent" });
  clean?.(false);
}
// driver, lap time, gap and sectors: [text, position, bold] on one line
function pictureRow(g, { color, cells }, x, y, width) {
  const k = Math.min(1, width / 1240);
  g.fillStyle = color; g.fillRect(x, y - 24 * k, 8 * k, 30 * k);
  for (const [text, at, strong] of cells) {
    g.fillStyle = strong ? INK : SOFT; g.font = `${strong ? 700 : 400} ${28 * k}px system-ui, sans-serif`; g.fillText(text, x + at * k, y);
  }
}
const tooltip = { backgroundColor: RAISED, borderColor: LINE, textStyle: { color: INK, fontSize: 13 }, confine: true };
const axis = (o = {}) => ({
  axisLine: { lineStyle: { color: "#474c57" } }, axisTick: { show: false }, axisLabel: { color: SOFT, ...o.axisLabel },
  splitLine: { show: false }, nameTextStyle: { color: SOFT }, nameLocation: "middle", nameGap: 30, ...omit(o, "axisLabel"), ...(o.name ? { name: t(o.name) } : {}),
});
const omit = (o, k) => Object.fromEntries(Object.entries(o).filter(([n]) => n !== k));
const valueAxis = (o = {}) => axis({ type: "value", splitLine: { show: true, lineStyle: { color: LINE } }, axisLine: { show: false }, ...o });
const base = o => ({ animationDuration: 350, textStyle: { fontFamily: "system-ui, sans-serif" }, ...o, tooltip: { ...tooltip, ...o.tooltip } });

/* ---------------------------------------------------------------- start and navigation */

async function api(path) {
  // the network can fail for a moment: try once more
  const r = await fetch(path).catch(() => wait(1500).then(() => fetch(path)));
  const body = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(t(body.message || body.detail || "The server did not answer. Please try again."));
  return { status: r.status, body };
}
const wait = ms => new Promise(r => setTimeout(r, ms));
function message(title, text, loading) {
  main.innerHTML = `<div class="state"><strong>${esc(t(title))}</strong>${esc(t(text))}${loading ? '<div class="bar"></div>' : ""}</div>`;
}
function clear() { stopPlay(); compared = []; charts.forEach(c => c.dispose()); charts = []; }

const parse = () => {
  const [path, query] = location.hash.slice(1).split("?");
  return { parts: path.split("/").filter(Boolean), q: new URLSearchParams(query) };
};
const go = (path, q) => { location.hash = path + (q ? `?${q}` : ""); };
const here = tab => `${S.meta.year}/${S.meta.round}/${S.meta.code}/${tab}`;

async function route() {
  const id = ++visit, { parts, q } = parse();
  try {
    if (parts[0] === "season") return await showSeason(+parts[1] || calendar?.year, id);
    document.body.classList.remove("season", "next");
    const year = +parts[0] || undefined;
    if (!calendar || (year && calendar.year !== year)) {
      if (!calendar) message("Loading the calendar", "", true);
      calendar = (await api(`/api/calendar${year ? `?year=${year}` : ""}`)).body;
      if (id !== visit) return;
    }
    if (!calendar.events.length) { fillPickers(); return message(t("The {year} season has not started yet", { year: calendar.year }), "Select another year."); }
    // without a precise request: the last session that has started, or the first of the season
    const begun = e => e.sessions.find(s => !s.upcoming);
    const event = calendar.events.find(e => e.round === +parts[1]) || calendar.events.find(begun) || calendar.events.at(-1);
    const session = event.sessions.find(s => s.code === parts[2]) || begun(event) || event.sessions.at(-1);
    document.body.classList.toggle("next", !!session.upcoming);
    fillPickers(event, session);
    if (session.upcoming) return await showPreview(calendar.year, event, session, id);
    const m = S?.meta;
    if (!m || m.year !== calendar.year || m.round !== event.round || m.code !== session.code) {
      const loaded = await loadSession(calendar.year, event, session, id);
      if (!loaded) return;
      S = loaded; shown = runners = null;
    }
    render(parts[3], q);
  } catch (e) {
    if (id === visit) { clear(); message("Something is missing", e.message); }
  }
}

async function loadSession(year, event, session, id) {
  clear();
  const name = `${event.gp} ${year} · ${t(session.name)}`;
  message(name, "Loading", true);
  for (let tries = 0; tries < 200; tries++) {
    const { status, body } = await api(`/api/session/${year}/${event.round}/${session.code}`);
    if (id !== visit) return null;
    if (status === 200) return body;
    if (body.status === "waiting") {
      const soon = Date.now() < new Date(body.end + "Z");
      message(name, soon ? "The session is under way. The analysis will appear here by itself a few minutes after the end." : "The session is over and its data are about to be published. This page checks every minute and opens the analysis by itself.", true);
      tries = 0;
      await wait(20000);
      if (id !== visit) return null;
      continue;
    }
    message(name, "First visit to this session: every lap is being analysed. It takes about a minute, then it opens instantly for everyone.", true);
    await wait(2000);
    if (id !== visit) return null;
  }
  throw new Error("The analysis is taking too long. Please try again later.");
}

function fillPickers(event, session) {
  $("#year").innerHTML = calendar.years.map(y => `<option ${y === calendar.year ? "selected" : ""}>${y}</option>`).join("");
  if (event) {
    $("#gp").innerHTML = calendar.events.map(e => `<option value="${e.round}" ${e === event ? "selected" : ""}>${esc(e.gp)}</option>`).join("");
    $("#session").innerHTML = event.sessions.map(s => `<option value="${s.code}" ${s === session ? "selected" : ""}>${esc(t(s.name))}${s.upcoming ? ` (${t("to come")})` : ""}</option>`).join("");
  }
  const next = $("[data-nav=next]"), n = calendar.next, at = ["season", "next"].find(c => document.body.classList.contains(c)) || "session";
  next.hidden = !n;
  if (n) { next.href = `#${n.year}/${n.round}/${n.code}`; next.textContent = `${t("Next")}: ${n.gp}`; }
  document.querySelectorAll("[data-nav]").forEach(a => a.classList.toggle("on", a.dataset.nav === at));
  document.querySelectorAll("[data-t]").forEach(e => { e.textContent = t(e.dataset.t); });
  document.documentElement.lang = lang;
}
$(".brand").innerHTML = `${esc(SITE[0])} <b>${esc(SITE[1])}</b>`;
$("#lang").innerHTML = Object.entries(LANGUAGES).map(([k, name]) => `<option value="${k}" title="${name}" ${k === lang ? "selected" : ""}>${k.toUpperCase()}</option>`).join("");
// the message of the floating Buy Me a Coffee button: the widget reads it when it starts, after this file
const widget = $("[data-name=BMC-Widget]");
if (widget) widget.dataset.message = t(widget.dataset.message);
$("#lang").onchange = e => { setLanguage(e.target.value); route(); };
$("#year").onchange = e => go(document.body.classList.contains("season") ? `season/${e.target.value}` : e.target.value);
$("#gp").onchange = e => go(`${calendar.year}/${e.target.value}`);
$("#session").onchange = e => go(`${calendar.year}/${$("#gp").value}/${e.target.value}`);

function render(tab, q) {
  clear();
  const m = S.meta, tabs = TABS[m.race ? "race" : "timed"].filter(([k]) => (k !== "duel" || S.telemetry) && (k !== "weather" || S.weather) && (k !== "energy" || S.energy) && (k !== "runs" || S.runs));
  tab = tabs.some(([k]) => k === tab) ? tab : "overview";
  if (tab === "duel") {
    const key = here("duel");
    if (!q.size && duels[key]) { q = new URLSearchParams(duels[key]); history.replaceState(null, "", `#${key}?${duels[key]}`); }
    duels[key] = decodeURIComponent(q.toString());
  }
  document.title = `${m.gp} ${m.year} · ${t(m.session)} — ${SITE_NAME}`;
  const date = new Date(m.date + "Z").toLocaleDateString(LOCALES[lang], { day: "numeric", month: "long", year: "numeric" });
  const value = d => m.race ? (d.grid ? t("from P{n}", { n: d.grid }) : "") : lapTime(S.ranking.find(r => r.code === d.code)?.best);
  main.innerHTML = `<div class="head"><div><h1>${esc(m.event)} ${m.year}</h1><p class="sub">${esc(t(m.session))} · ${date} · ${esc(m.location)}${m.length ? ` · ${(m.length / 1000).toFixed(2)} km` : ""}</p></div>
    <div class="podium">${S.drivers.slice(0, 3).map((d, i) => `<div style="--c:${colorOf(d.code)}">${face(d.code)}<span>${i + 1}. <span style="color:${readable(colorOf(d.code))}">${esc(d.code)}</span><small>${value(d)}</small></span></div>`).join("")}</div></div>
    <div class="tabs">${tabs.map(([k, name]) => `<a href="#${here(k)}" class="${k === tab ? "on" : ""}">${t(name)}</a>`).join("")}</div><div class="grid"></div>`;
  ({ overview, story, pace, strategy, laps, runs, duel, energy, weather })[tab]($(".grid", main), q);
}
const face = code => `<img src="/img/${code.toLowerCase()}.webp?2" alt="" onerror="this.outerHTML='<i></i>'">`;

function remarks(el, list, onZoom) {
  const ul = document.createElement("ul");
  ul.className = "remarks";
  for (const r of list) {
    const li = document.createElement("li"), action = r.zoom && onZoom ? () => onZoom(r.zoom)
      : r.a ? () => go(here("duel"), `a=${r.a}&b=${r.b}`) : r.tab ? () => go(here(r.tab)) : null;
    const x = document.createElement(action ? "button" : "div");
    x.innerHTML = `<span aria-hidden="true">${r.icon}</span><span><strong>${esc(t(r.title))}</strong><span>${esc(t(r.text))}</span></span>`;
    if (action) x.onclick = action;
    li.append(x); ul.append(li);
  }
  el.append(ul);
}

/* ---------------------------------------------------------------- overview */

function overview(grid) {
  const race = S.meta.race;
  remarks(card(grid, { title: "Race engineer", sub: "What the data of this session says. Click a remark to see the evidence.", width: "w6" }), S.insights);
  const best = Object.fromEntries(S.ranking.map(r => [r.code, r]));
  const first = S.ranking[0]?.best;
  const rows = S.drivers.map(d => {
    const r = best[d.code], moved = d.grid && d.pos ? d.grid - d.pos : null;
    const place = race ? (/^\d+$/.test(d.cls) ? d.cls : d.cls === "R" ? "DNF" : d.cls || "–") : d.pos ?? "–";
    return race
      ? [place, `<i class="tag" style="--c:${colorOf(d.code)}"></i>${esc(d.name)}`, d.grid || t("Pit lane"), moved == null || !/^\d+$/.test(d.cls) ? "–" : { cls: moved > 0 ? "up" : moved < 0 ? "down" : "", html: moved > 0 ? `▲ ${moved}` : moved < 0 ? `▼ ${-moved}` : "=" }, lapTime(r?.best), d.points || ""]
      : [place, `<i class="tag" style="--c:${colorOf(d.code)}"></i>${esc(d.name)}`, r ? tyre(r.compound) : "–", lapTime(r?.best), r ? signed(r.best - first) : "–", r?.laps];
  });
  card(grid, { title: race ? "Result" : "Classification", width: "w6", html: table(race ? ["Pos", "Driver", "Grid", "+/−", "Best lap", "Points"] : ["Pos", "Driver", "Tyre", "Best lap", "Gap", "Laps"], rows, 2) });
  circuitCards(grid, S.meta.year, S.meta.round);
}

/* ---------------------------------------------------------------- circuit and forecast */

const MARKS = [["downforce", "Downforce"], ["braking", "Braking importance"], ["traction", "Traction"], ["tyres", "Tyre stress"], ["power", "Engine power"], ["overtaking", "Ease of overtaking"], ["safety", "Safety car risk"]];
const sky = code => code >= 95 ? ["⛈️", "Storm"] : code >= 71 && code <= 77 ? ["❄️", "Snow"] : code >= 51 ? ["🌧️", "Rain"] : code >= 45 ? ["🌫️", "Fog"] : code === 3 ? ["☁️", "Overcast"] : code ? ["⛅", "Partly cloudy"] : ["☀️", "Clear sky"];
async function circuitCards(grid, year, round) {
  const C = await api(`/api/circuit/${year}/${round}`).then(r => r.body, () => null);
  if (!C || !grid.isConnected) return;
  const M = C.marks, W = C.weather;
  if (M) {
    const about = { power: M.power && t("{n}% of the lap at full throttle", { n: M.power }), overtaking: M.passes != null && t("about {n} passes per race", { n: M.passes }), safety: M.races && t("in {n} of {total} races", { n: M.sc, total: M.races }) };
    card(grid, { title: "Circuit characteristics", sub: "From 1 to 5, compared with the other circuits. Measured on the qualifying laps and on the races since 2022.", width: W ? "w6" : "",
      html: `<div class="marks">${MARKS.filter(([k]) => M.marks[k]).map(([k, name]) => `<div><span>${t(name)}${about[k] ? `<small>${about[k]}</small>` : ""}</span><span class="dots" role="img" aria-label="${M.marks[k]}/5">${range(5).map(i => `<i class="${i < M.marks[k] ? "on" : ""}"></i>`).join("")}</span></div>`).join("")}</div>` });
  }
  if (W) {
    const day = s => new Date(s + "Z").toLocaleString(LOCALES[lang], { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
    card(grid, { title: "Weather forecast", sub: W.rows ? "For the sessions still to come, in your time. It is updated every half an hour." : "", width: M ? "w6" : "",
      html: W.rows ? `<div class="tight">` + table(["Session", "When", "Sky", "Air", "Rain", "Wind"], W.rows.map(r => [esc(t(r.name)), { cls: "l", html: day(r.date) }, { cls: "l", html: `<span aria-hidden="true">${sky(r.sky)[0]}</span> <span class="wide">${t(sky(r.sky)[1])}</span>` }, `${r.temp} °C`, r.rain == null ? `${r.mm} mm` : `${r.rain}%${r.mm >= .1 ? ` · ${r.mm} mm` : ""}`, `${r.wind} km/h`]), 3) + `</div><p class="note">${t("Data:")} <a href="https://open-meteo.com/" target="_blank" rel="noopener">Open-Meteo.com</a></p>`
        : `<p class="sub">${t("The forecast appears here on {day}, the Monday of the race week.", { day: new Date(W.from + "Z").toLocaleDateString(LOCALES[lang], { day: "numeric", month: "long" }) })}</p>` });
  }
}

/* ---------------------------------------------------------------- race */

const lapsOf = (code, from = S) => { const L = from.laps, i = from.drivers.findIndex(d => d.code === code); return L.d.flatMap((d, k) => d === i ? [k] : []).sort((a, b) => L.n[a] - L.n[b]); };

const forRace = { get: () => shown ||= new Set(S.drivers.slice(0, 3).map(d => d.code)), set: v => { shown = v; } };
function chips(grid, redraw, chosen = forRace, list = S.drivers.map(d => d.code)) {
  const el = document.createElement("div");
  el.className = "chips"; el.style.gridColumn = "span 12"; el.style.margin = 0;
  const paint = () => el.querySelectorAll("[data-d]").forEach(b => b.setAttribute("aria-pressed", chosen.get().has(b.dataset.d)));
  for (const d of list.map(c => driver(c))) {
    const b = button(el, d.code, () => { const now = chosen.get(); now.has(d.code) ? now.delete(d.code) : now.add(d.code); paint(); redraw(); });
    b.dataset.d = d.code; b.style.setProperty("--c", colorOf(d.code)); b.title = d.name;
  }
  button(el, "All", () => { chosen.set(new Set(list)); paint(); redraw(); });
  button(el, "None", () => { chosen.set(new Set()); paint(); redraw(); });
  grid.append(el); paint();
}
const neutralAreas = () => ({
  silent: true, itemStyle: { color: "rgba(245,197,24,.10)" }, label: { color: "#f5c518", fontSize: 11, position: "insideTop" },
  data: (S.neutral || []).map(p => [{ xAxis: p.from - .5, name: p.kind === "RED" ? t("Red flag") : p.kind }, { xAxis: p.to + .5 }]),
});
function lines(values, more = {}) {
  const codes = S.drivers.map(d => d.code).filter(c => shown.has(c));
  return [{ type: "line", data: [], markArea: neutralAreas(), silent: true }, ...codes.map(code => {
    const color = colorOf(code);
    return { type: "line", name: code, data: values(code), showSymbol: false, symbolSize: 8, connectNulls: false, color, lineStyle: { width: 2 },
      emphasis: { focus: "series", lineStyle: { width: 3 } }, endLabel: { show: true, formatter: code, color: readable(color), fontSize: 12 }, labelLayout: { moveOverlap: "shiftY" }, ...more };
  })];
}
const byLap = (format, order = 1) => ({ trigger: "axis", formatter: ps => {
  const rows = ps.filter(p => p.seriesName.length === 3 && p.value?.[1] != null).sort((a, b) => order * (a.value[1] - b.value[1]));
  return rows.length ? `${t("Lap")} ${ps[0].axisValue}<br>${rows.map(p => `${p.marker}${p.seriesName} <b>${format(p.value[1])}</b>`).join("<br>")}` : "";
} });
const lapAxis = () => axis({ type: "value", name: "Lap", min: 1, max: S.meta.laps, axisPointer: { snap: true, label: { show: false } } });
const lapGrid = { left: 58, right: 48, top: 24, bottom: 44 };
const perDriver = (get, format) => () => {
  const codes = S.drivers.map(d => d.code).filter(c => shown.has(c)), maps = codes.map(c => new Map(get(c)));
  return [["Lap", ...codes], range(S.meta.laps).map(i => [i + 1, ...maps.map(m => m.get(i + 1) == null ? "–" : format(m.get(i + 1)))])];
};

// the stints of the selected drivers, clean laps only
function stintRows() {
  const L = S.laps, mean = v => v.reduce((a, b) => a + b) / v.length, median = v => { const s = [...v].sort((a, b) => a - b), m = s.length >> 1; return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2; };
  return S.drivers.flatMap(({ code }) => !shown.has(code) ? [] : S.stints.filter(s => s.code === code).sort((a, b) => a.from - b.from).map(s => {
    const mine = lapsOf(code).filter(k => L.ok[k] && L.t[k] && L.n[k] >= s.from && L.n[k] <= s.to), n = mine.length;
    let wear = null;
    if (n >= 8 && ["SOFT", "MEDIUM", "HARD"].includes(s.c)) {       // on a wet track the times follow the water, not the tyres
      const x = mine.map(k => L.n[k]), y = mine.map(k => L.t[k] + S.meta.fuel * L.n[k]), mx = mean(x), my = mean(y);
      wear = x.reduce((a, v, i) => a + (v - mx) * (y[i] - my), 0) / x.reduce((a, v) => a + (v - mx) ** 2, 0);
    }
    return { ...s, n, median: n >= 3 ? median(mine.map(k => L.t[k])) : null, wear };
  }).filter(r => r.median != null || r.to - r.from > 2));       // one or two laps behind the safety car are not a stint
}
function stintAnalysis() {
  const R = stintRows(), least = (rows, key) => rows.filter(r => r[key] != null).sort((a, b) => a[key] - b[key])[0], notes = [];
  const fast = least(R, "median"), kind = least(R, "wear");
  if (!R.length) return `<p class="sub">${t(shown.size ? "Not enough clean laps in this session." : "Choose at least one driver.")}</p>`;
  const where = r => ({ name: esc(driver(r.code).name), from: r.from, to: r.to, tyre: tyreName(r.c) });
  if (fast) notes.push(["Fastest stint", t("{name}, laps {from}–{to} on {tyre}: median {time}.", { ...where(fast), time: lapTime(fast.median) })]);
  if (kind) notes.push(["Lowest degradation", t("{name}, laps {from}–{to} on {tyre}: {gap} s per lap.", { ...where(kind), gap: signed(kind.wear) })]);
  const stops = [...new Set(R.map(r => r.code))].flatMap(c => { const p = S.pits.filter(p => p.code === c).map(p => p.lap); return p.length ? [[c, Math.min(...p)]] : []; }).sort((a, b) => a[1] - b[1]), last = stops.at(-1);
  if (last && last[1] > stops[0][1]) notes.push(["First pit stop", t("{name} on lap {n}, {other} not before lap {m}.", { name: esc(driver(stops[0][0]).name), n: stops[0][1], other: esc(driver(last[0]).name), m: last[1] })]);
  const mark = (text, best) => `<span class="${best ? "win" : "even"}">${text}</span>`;
  return (notes.length ? `<div class="facts">${notes.map(([a, b]) => `<p><strong>${t(a)}</strong>${b}</p>`).join("")}</div>` : "")
    + `<div class="tight">${table(["Driver", "Tyre", "Laps", "Median", "Degradation"], R.map((r, i) => [R[i - 1]?.code === r.code ? "" : tag(r.code), tyre(r.c), `${r.from}–${r.to}`, mark(lapTime(r.median), r === fast), mark(signed(r.wear), r === kind)]), 2)}</div>`;
}

function story(grid) {
  const L = S.laps, end = {};
  L.n.forEach((n, k) => { if (L.end[k] != null) (end[n] ||= {})[L.d[k]] = L.end[k]; });
  let ref = S.drivers[0].code;
  const position = code => { const d = driver(code); return [...(d.grid ? [[0, d.grid]] : []), ...lapsOf(code).map(k => [L.n[k], L.pos[k]])]; };
  const gap = code => { const r = S.drivers.findIndex(d => d.code === ref); return lapsOf(code).map(k => [L.n[k], end[L.n[k]]?.[r] != null && L.end[k] != null ? +(L.end[k] - end[L.n[k]][r]).toFixed(3) : null]); };
  const time = code => lapsOf(code).map(k => [L.n[k], L.t[k]]);
  const good = L.t.filter((t, k) => t && L.ok[k]).sort((a, b) => a - b), low = good[0] || 60, high = good[Math.floor(good.length * .98)] || 120;
  const zoom = [{ type: "inside", zoomOnMouseWheel: "ctrl" }];
  const options = {
    position: () => ({ grid: lapGrid, tooltip: byLap(v => `P${v}`), xAxis: { ...lapAxis(), min: 0 }, yAxis: valueAxis({ inverse: true, min: 1, max: S.drivers.length, interval: 3, axisLabel: { formatter: "P{value}" } }), dataZoom: zoom, series: lines(position) }),
    gap: () => ({ grid: lapGrid, tooltip: byLap(v => `${signed(v)} s`), xAxis: lapAxis(), yAxis: valueAxis({ inverse: true, axisLabel: { formatter: v => `${signed(v, 0)} s` } }), dataZoom: zoom, series: lines(gap) }),
    time: () => ({ grid: lapGrid, tooltip: byLap(lapTime), xAxis: lapAxis(), yAxis: valueAxis({ min: Math.floor(low - .5), max: Math.ceil(high + 1.5), axisLabel: { formatter: v => lapTime(v).slice(0, -2) } }), dataZoom: zoom, series: lines(time, { clip: true, ...(shown.size > 6 ? { endLabel: { show: false } } : {}) }) }),
  };
  const redraw = () => { cards.forEach(([el, k]) => el.chart.setOption(base(options[k]()), { replaceMerge: ["series"] })); stints.innerHTML = stintAnalysis(); };
  chips(grid, redraw);
  const timeCard = card(grid, { title: "Lap times", sub: "Click the names above to choose the drivers. Pit stop and safety car laps go off the top of the chart.", height: 420, option: options.time(), data: perDriver(time, lapTime) });
  const stints = $(".stints", card(grid, { title: "Stint analysis", sub: t("Clean laps only. Median: the typical lap time of the stint. Degradation: seconds lost per lap, fuel effect removed (assumed {n} s/lap). Green: the best.", { n: S.meta.fuel }), html: `<div class="stints">${stintAnalysis()}</div>` }));
  const cards = [
    [timeCard, "time"],
    [card(grid, { title: "Positions", sub: "Lap by lap", height: 460, option: options.position(), data: perDriver(position, v => v) }), "position"],
    [card(grid, { title: "Gap", sub: "Seconds to the reference driver at the end of every lap. Lower on the chart: further behind.", height: 420, option: options.gap(), data: perDriver(gap, v => signed(v)) }), "gap"],
  ];
  const pick = document.createElement("select");
  pick.setAttribute("aria-label", t("Reference driver"));
  pick.innerHTML = S.drivers.map(d => `<option value="${d.code}">vs ${d.code}</option>`).join("");
  pick.onchange = () => { ref = pick.value; redraw(); };
  $(".tools", cards[2][0]).prepend(pick);
}

function pace(grid) {
  const P = S.pace, first = P[0]?.box[2];
  if (!P.length) return card(grid, { title: "Race pace", html: `<p class="sub">${t("Not enough clean laps in this session.")}</p>` });
  card(grid, { title: "Race pace", sub: "Clean laps only: no pit stops, no neutralisations, no big mistakes. The box holds half of the laps, the line is the median.", width: "w8", height: 480,
    option: { grid: { left: 64, right: 12, top: 12, bottom: 30 }, xAxis: axis({ type: "category", data: P.map(p => p.code), axisLabel: { interval: 0, color: INK, fontSize: 12, hideOverlap: false, rotate: innerWidth < 700 ? 60 : 0 } }),
      yAxis: valueAxis({ scale: true, axisLabel: { formatter: v => lapTime(v).slice(0, -2) } }),
      tooltip: { formatter: p => { const r = P[p.dataIndex]; return `${esc(driver(r.code).name)}<br>${t("Median")} <b>${lapTime(r.box[2])}</b><br>${t("Mean")} ${lapTime(r.mean)}<br>${t("Spread")} ±${r.std.toFixed(3)} s<br>${t("{n} clean laps", { n: r.n })}`; } },
      series: [{ type: "boxplot", boxWidth: [8, 26], data: P.map(p => ({ value: p.box, itemStyle: { color: colorOf(p.code) + "55", borderColor: colorOf(p.code), borderWidth: 2 } })) }] } });
  card(grid, { title: "Pace ranking", sub: "Median of the clean laps", width: "w4", html: table(["Driver", "Median", "Gap", "Laps"], P.map(p => [tag(p.code), lapTime(p.box[2]), signed(p.box[2] - first), p.n])) });
}

function strategy(grid) {
  const names = S.drivers.map(d => d.code), most = Math.max(...S.stints.map(s => s.stint));
  const byStint = range(most).map(i => i + 1).filter(n => S.stints.some(s => s.stint === n));
  card(grid, { title: "Tyre strategy", sub: "Drivers in finishing order", height: 40 + names.length * 25,
    option: { grid: { left: 46, right: 16, top: 6, bottom: 40 }, xAxis: valueAxis({ name: "Lap", max: S.meta.laps }), yAxis: axis({ type: "category", data: names, inverse: true, axisLabel: { color: INK, interval: 0 }, axisLine: { show: false } }),
      tooltip: { formatter: p => { const s = p.data.s; return `${s.code} · ${tyreName(s.c)}<br>${t("Laps")} <b>${s.from}–${s.to}</b> (${s.to - s.from + 1})<br>${t("Tyre age at the end: {n} laps", { n: s.life ?? "–" })}`; } },
      series: byStint.map(n => ({ type: "bar", stack: "s", barWidth: 15, data: names.map(code => { const s = S.stints.find(x => x.stint === n && x.code === code);
        return s ? { value: s.to - s.from + 1, s, itemStyle: { color: TYRES[s.c] || SOFT, borderColor: CARD, borderWidth: 1 }, label: { show: s.to - s.from > 5, formatter: `${s.c[0]} ${s.to - s.from + 1}`, color: s.c === "SOFT" || s.c === "WET" ? "#fff" : "#0b0b0b", fontSize: 11 } } : { value: 0, s: { code, c: "UNKNOWN", from: 0, to: 0 } }; }) })) },
    data: () => [["Driver", "Stint", "Tyre", "From", "To", "Laps"], S.stints.map(s => [tag(s.code), s.stint, tyre(s.c), s.from, s.to, s.to - s.from + 1])] });
  degradation(grid);
  const pits = [...S.pits].sort((a, b) => a.lane - b.lane);
  card(grid, { title: "Pit stops", sub: "Time spent in the pit lane, stop included", width: "w5", html: pits.length ? table(["Driver", "Lap", "Pit lane"], pits.map(p => [tag(p.code), p.lap, `${p.lane.toFixed(1)} s`])) : `<p class="sub">${t("No pit stops.")}</p>` });
}
function degradation(grid) {
  const D = S.degradation;
  if (!D.length) return;
  card(grid, { title: "Tyre degradation", sub: `${D.map(d => `${tyreName(d.c)} ${signed(d.slope)} ${t("s/lap")}`).join(" · ")}. ${S.meta.race ? t("Median of all the cars, fuel effect removed (assumed {n} s/lap).", { n: S.meta.fuel }) : t("Median of the long runs, fuel effect not removed.")}`, width: "w7", height: 360,
    option: { grid: { left: 58, right: 16, top: 36, bottom: 44 }, xAxis: axis({ type: "value", name: "Tyre age (laps)", min: "dataMin" }), yAxis: valueAxis({ axisLabel: { formatter: v => `${signed(v, 1)} s` } }),
      tooltip: { trigger: "axis", formatter: ps => `${t("Tyre age (laps)")}: ${ps[0].axisValue}<br>${ps.map(p => `${p.marker}${p.seriesName} <b>${signed(p.value[1])} s</b>`).join("<br>")}` },
      legend: { top: 0, left: 0, textStyle: { color: SOFT }, icon: "roundRect", itemHeight: 4 },
      series: D.map(d => ({ type: "line", name: tyreName(d.c), data: d.curve, showSymbol: false, symbolSize: 8, color: TYRES[d.c] || SOFT, lineStyle: { width: 2 } })) },
    data: () => [["Tyre", "Age", "Time lost"], D.flatMap(d => d.curve.map(([a, v]) => [tyre(d.c), a, signed(v)]))] });
}

/* ---------------------------------------------------------------- practice and qualifying */

function laps(grid) {
  const R = S.ranking, first = R[0].best, names = R.map(r => r.code), height = 40 + R.length * 25;
  const bars = (values, format, o = {}) => ({ grid: { left: 46, right: 74, top: 4, bottom: 8 }, xAxis: { type: "value", show: false, ...o.x }, yAxis: axis({ type: "category", data: o.names || names, inverse: true, axisLabel: { color: INK, interval: 0 }, axisLine: { show: false } }),
    tooltip: { formatter: p => o.tip(p.dataIndex) },
    series: [{ type: "bar", barWidth: 15, data: values.map((v, i) => ({ value: v, itemStyle: { color: colorOf((o.names || names)[i]), borderRadius: [0, 4, 4, 0] } })), label: { show: true, position: "right", color: INK, fontSize: 12, formatter: p => format(p.value, p.dataIndex) } }] });
  card(grid, { title: "Best laps", sub: t("Gap to {name}, {time}", { name: names[0], time: lapTime(first) }), width: "w6", height, option: bars(R.map(r => +(r.best - first).toFixed(3)), v => v ? signed(v) : lapTime(first), { tip: i => `${esc(driver(names[i]).name)}<br><b>${lapTime(R[i].best)}</b><br>${tyreName(R[i].compound)}, ${t("lap {n}", { n: R[i].lap })}` }),
    data: () => [["Driver", "Best lap", "Gap", "Tyre"], R.map(r => [tag(r.code), lapTime(r.best), signed(r.best - first), tyre(r.compound)])] });
  const T = [...R].filter(r => r.speed).sort((a, b) => b.speed - a.speed), floor = Math.min(...T.map(r => r.speed)) - 8;
  if (T.length) card(grid, { title: "Top speed", sub: "Highest value at the speed traps (km/h). The bars do not start from zero.", width: "w6", height, option: bars(T.map(r => r.speed), v => v, { names: T.map(r => r.code), x: { min: floor }, tip: i => `${esc(driver(T[i].code).name)}<br><b>${T[i].speed} km/h</b>` }),
    data: () => [["Driver", "Top speed"], T.map(r => [tag(r.code), r.speed])] });
  const bestSector = [0, 1, 2].map(i => Math.min(...R.map(r => r.sectors[i] ?? 1e9))), bestIdeal = Math.min(...R.map(r => r.ideal ?? 1e9));
  card(grid, { title: "Sectors and ideal lap", sub: "Best sectors of the session, and the lap each driver would have done by putting them together. Highlighted: best of all.", width: "w7",
    html: table(["Driver", "Sector 1", "Sector 2", "Sector 3", "Ideal lap", "Left on the table"], R.map(r => [tag(r.code), ...r.sectors.map((s, i) => ({ cls: s === bestSector[i] ? "best" : "", html: s?.toFixed(3) ?? "–" })), { cls: r.ideal === bestIdeal ? "best" : "", html: lapTime(r.ideal) }, r.ideal ? (r.best - r.ideal).toFixed(3) : "–"]), 1, "aaaaad") });
  const L = S.laps, start = Math.min(...L.end.filter(Boolean)), pts = L.t.flatMap((t, k) => t && L.end[k] && t < first * 1.06 ? [[+((L.end[k] - start) / 60).toFixed(1), t, S.drivers[L.d[k]].code, L.c[k], L.n[k]]] : []);
  const kinds = [...new Set(pts.map(p => p[3]))];
  card(grid, { title: "How the session evolved", sub: "Every fast lap, by tyre", width: "w5", height: 470,
    option: { grid: { left: 62, right: 14, top: 36, bottom: 44 }, legend: { top: 0, left: 0, textStyle: { color: SOFT }, icon: "circle" }, xAxis: axis({ type: "value", name: "Minutes from the first lap" }), yAxis: valueAxis({ scale: true, axisLabel: { formatter: v => lapTime(v).slice(0, -2) } }),
      tooltip: { formatter: p => `${p.value[2]}, ${t("lap {n}", { n: p.value[4] })}<br><b>${lapTime(p.value[1])}</b><br>${tyreName(p.value[3])}` },
      series: kinds.map(c => ({ type: "scatter", name: tyreName(c), symbolSize: 9, itemStyle: { color: TYRES[c] || SOFT, borderColor: CARD, borderWidth: 1 }, data: pts.filter(p => p[3] === c) })) },
    data: () => [["Driver", "Lap", "Time", "Tyre"], [...pts].sort((a, b) => a[1] - b[1]).slice(0, 100).map(p => [tag(p[2]), p[4], lapTime(p[1]), tyre(p[3])])] });
  degradation(grid);
}

/* ---------------------------------------------------------------- long runs */

function runs(grid) {
  const R = S.runs, codes = [...new Set(R.map(r => r.code))], fuel = S.meta.fuel;
  if (!R.length) return card(grid, { title: "Long runs", html: `<p class="sub">${t("Nobody did at least five laps in a row at race pace in this session.")}</p>` });
  const chosen = { get: () => runners ||= new Set(codes.slice(0, 6)), set: v => { runners = v; } };
  const mine = () => R.filter(r => chosen.get().has(r.code)), first = R[0].mean;
  const pace = () => ({ grid: { ...lapGrid, left: 64 }, tooltip: byLap(lapTime), xAxis: axis({ type: "value", name: "Lap of the run", min: 1, max: "dataMax", minInterval: 1, axisPointer: { snap: true, label: { show: false } } }),
    yAxis: valueAxis({ scale: true, axisLabel: { formatter: v => lapTime(v).slice(0, -2) } }),
    series: mine().map(r => ({ type: "line", name: r.code, data: r.laps, symbol: "circle", symbolSize: 8, showAllSymbol: true, color: colorOf(r.code), itemStyle: { color: TYRES[r.c] || SOFT, borderColor: CARD, borderWidth: 1 },
      lineStyle: { width: 2, color: colorOf(r.code), type: R.find(x => x.code === r.code) === r ? "solid" : "dashed" }, emphasis: { focus: "series" }, endLabel: { show: true, formatter: r.code, color: readable(colorOf(r.code)), fontSize: 12 }, labelLayout: { moveOverlap: "shiftY" } })) });
  const worn = () => mine().map(r => ({ r, v: +(r.slope + fuel).toFixed(3) })).sort((a, b) => a.v - b.v);
  const wear = () => { const W = worn(); return { grid: { left: 46, right: 96, top: 4, bottom: 8 }, xAxis: { type: "value", show: false, min: Math.min(0, ...W.map(w => w.v)) }, yAxis: axis({ type: "category", data: W.map(w => w.r.code), inverse: true, axisLabel: { color: INK, interval: 0 }, axisLine: { show: false } }),
    tooltip: { formatter: p => { const { r, v } = W[p.dataIndex]; return `${esc(driver(r.code).name)}<br><b>${signed(v)} ± ${r.error.toFixed(3)} ${t("s/lap")}</b><br>${tyreName(r.c)}, ${t("{n} laps", { n: r.n })}`; } },
    series: [{ type: "bar", barWidth: 15, data: W.map(w => ({ value: w.v, itemStyle: { color: colorOf(w.r.code), borderRadius: [0, 4, 4, 0] } })), label: { show: true, position: "right", color: INK, fontSize: 12, formatter: p => `${signed(p.value, 2)} ± ${W[p.dataIndex].r.error.toFixed(2)}` } }] }; };
  const HEAD = ["Driver", "Tyre", "Laps", "Average", "Gap", "Trend", "Degradation"], row = r => [tag(r.code), tyre(r.c) + (r.life ? ` (${r.life})` : ""), r.n, lapTime(r.mean), signed(r.mean - first), signed(r.slope), signed(r.slope + fuel)];
  const summary = () => table(HEAD, mine().map(row), 2, "aadaaaa");
  const draw = () => {
    a.chart.setOption(base(pace()), { replaceMerge: ["series"] });
    b.chart.getDom().style.height = `${40 + mine().length * 26}px`; b.chart.resize(); b.chart.setOption(base(wear()), true);
    $(".scroll", c).outerHTML = summary();
  };
  chips(grid, draw, chosen, codes);
  const a = card(grid, { title: "Race pace runs", sub: "Consecutive laps at race pace, recognised from the lap times. The dots have the colour of the tyre.", height: 440, option: pace(),
    data: () => [["Driver", "Tyre", "Laps", "Lap times"], R.map(r => [tag(r.code), tyre(r.c), r.n, r.laps.map(l => lapTime(l[1])).join(" · ")]), 2] });
  const b = card(grid, { title: "Tyre degradation", sub: t("Seconds lost per lap, once the fuel effect is removed (assumed {n} s/lap).", { n: fuel }), width: "w5", height: 40 + mine().length * 26, option: wear() });
  const c = card(grid, { title: "Average pace", sub: "In brackets, the age of the tyre at the start. Trend: seconds per lap, as measured.", width: "w7", html: summary() });
  card(grid, { title: "How to read them", html: `<p class="sub">${t("A run has at least five laps close to each other and slower than a qualifying lap; laps in traffic are left out. Fuel load and engine mode are not public: small differences between teams can come from there.")}</p>` });
}

/* ---------------------------------------------------------------- telemetry of two laps */

// corners and, in yellow, the end of sectors 1 and 2: on every chart that follows the lap
let lastName = -1;
const trackLines = (total, sectors, names, from = S) => ({ silent: true, symbol: "none", animation: false, z: 1, label: { show: names, position: "end", distance: 4, color: SOFT, fontSize: 11, formatter: p => p.name }, lineStyle: { color: "#3b404b", type: "solid", width: 1 },
  data: [...from.track.corners.map((c, i) => {
      // on a small screen the numbers that would overlap are left out
      if (!i) lastName = -1;
      const room = innerWidth > 700 || c.u - lastName > .055;
      if (room) lastName = c.u;
      return { xAxis: c.u * total, name: room ? c.n : "" };
    }),
    ...(sectors || []).map((u, i) => ({ xAxis: u * total, name: `S${i + 1}`, lineStyle: { color: "#f5c518", width: 1.5, type: "dashed" }, label: { show: names, color: "#f5c518", fontWeight: 700, distance: 17 } }))] });

/* Charts of the telemetry: key, name, height, unit, vertical axis */
const CHARTS = [
  ["delta", "Gap", 140, "s", { splitNumber: 2 }],
  ["sections", "Straights and corners", 46, "", {}],
  ["speed", "Speed", 265, "km/h", { interval: 50 }],
  ["throttle", "Throttle", 105, "%", { min: 0, max: 100, interval: 50 }],
  ["brake", "Brake", 50, "", { min: 0, max: 100, axisLabel: { show: false }, splitLine: { show: false } }],
  ["gear", "Gear", 105, "", { min: 1, max: 8, interval: 1, splitLine: { show: false }, axisLabel: { formatter: v => v % 2 ? "" : v } }],
  ["rpm", "RPM", 105, "", { scale: true, splitNumber: 2 }],
  ["level", "Battery", 150, "MJ", { min: 0, interval: 1 }],
  ["battery", "Battery power", 130, "kW", { min: -400, max: 400, interval: 200 }],
];
// the charts that the user has switched off: at the beginning they are all visible
const hidden = new Set();
try { const kept = JSON.parse(localStorage.getItem("chartsOff")); if (Array.isArray(kept)) { hidden.clear(); kept.forEach(k => hidden.add(k)); } } catch { /* storage not allowed */ }

let request = 0;
async function duel(grid, q) {
  const id = ++request, best = Object.fromEntries(S.ranking.map(r => [r.code, r.lap])), codes = S.drivers.map(d => d.code).filter(c => best[c]);
  if (codes.length < 2) return card(grid, { title: "Telemetry", html: `<p class="sub">${t("Not enough laps in this session.")}</p>` });
  // the second lap can come from the same session of another year
  const wanted = /^(\d{4}):(\d+)$/.exec(q.get("y") || ""), O = wanted ? await otherYear(grid, +wanted[1], +wanted[2], id) : S;
  if (!O) return;
  const bestB = Object.fromEntries(O.ranking.map(r => [r.code, r.lap])), codesB = O.drivers.map(d => d.code).filter(c => bestB[c]);
  const read = (v, fallback, list, laps) => { const [c, l] = (v || "").split(":"); const code = list.includes(c) ? c : fallback; return { code, lap: +l || laps[code] }; };
  const A = read(q.get("a"), codes[0], codes, best), B = read(q.get("b"), O === S ? codes.find(c => c !== A.code) : codesB.includes(A.code) ? A.code : codesB[0], codesB, bestB);
  A.from = S; B.from = O;
  const same = A.code === B.code, [ca, cb] = duelColors(A.code, B.code, S, O), label = x => O !== S ? `${x.code} ${x.from.meta.year}` : same ? `${x.code} L${x.lap}` : x.code;
  const set = (a, b, y = O === S ? "" : `${O.meta.year}:${O.meta.round}`) => go(here("duel"), `a=${a.code}:${a.lap}&b=${b.code}:${b.lap}${y ? `&y=${y}` : ""}`);
  const timeOf = x => { const L = x.from.laps, k = lapsOf(x.code, x.from).find(k => L.n[k] === x.lap); return k == null ? {} : { t: L.t[k], s: [L.s1[k], L.s2[k], L.s3[k]], c: L.c[k], life: L.life[k] }; };
  const ta = timeOf(A), tb = timeOf(B), diff = ta.t && tb.t ? tb.t - ta.t : null;
  const side = (x, lap, cls, color) => { const L = x.from.laps, fastest = cls === "a" ? best : bestB; return `<div class="side ${cls}" style="--c:${color}">${face(x.code)}<div class="pick"><div class="time">${lapTime(lap.t)}</div><div class="sub">${tyre(lap.c)}${lap.life ? `, ${t("{n} laps old", { n: lap.life })}` : ""}</div>
    <div><select data-s="${cls}" data-k="code" aria-label="${t("Driver")}">${(cls === "a" ? codes : codesB).map(c => `<option ${c === x.code ? "selected" : ""}>${c}</option>`).join("")}</select>
    <select data-s="${cls}" data-k="lap" aria-label="${t("Lap")}">${lapsOf(x.code, x.from).filter(k => L.t[k]).map(k => `<option value="${L.n[k]}" ${L.n[k] === x.lap ? "selected" : ""}>${t("Lap")} ${L.n[k]}${L.n[k] === fastest[x.code] ? ` (${t("best")})` : ""}</option>`).join("")}</select>${cls === "b" ? `<select data-s="b" data-k="year" aria-label="${t("Year")}"><option value="${O === S ? "" : `${O.meta.year}:${O.meta.round}`}">${O.meta.year}</option></select>` : ""}</div></div></div>`; };
  const top = document.createElement("section");
  top.className = "card";
  top.innerHTML = `<div class="versus">${side(A, ta, "a", ca)}<div class="gap">${diff == null ? "vs" : `${Math.abs(diff).toFixed(3)} s`}<small>${diff == null ? "" : diff === 0 ? t("same time") : `<span style="color:${readable(diff > 0 ? ca : cb)}">${esc(t("{a} faster", { a: label(diff > 0 ? A : B) }))}</span>`}</small></div>${side(B, tb, "b", cb)}</div>
    ${ta.s && tb.s ? `<div class="sectors">${range(3).map(i => { const [x, y] = [ta.s[i], tb.s[i]], d = x == null || y == null ? 0 : y - x, value = (v, wins, c) => `<span ${wins ? `class="first" style="color:${readable(c)}"` : ""}>${v == null ? "–" : v.toFixed(3)}</span>`;
      return `<div>${value(x, d > 0, ca)}<b title="${t(`Sector ${i + 1}`)}">S${i + 1}<small ${d ? `style="color:${readable(d > 0 ? ca : cb)}"` : ""}>${d ? `${Math.abs(d).toFixed(3)} s` : "="}</small></b>${value(y, d < 0, cb)}</div>`; }).join("")}</div>` : ""}`;
  grid.append(top);
  // quick choices: the first two of the session, or two team-mates, with their best laps
  const quick = document.createElement("div"), firstTwo = codes.slice(0, 2), isBest = (x, y) => O === S && A.code === x && B.code === y && A.lap === best[x] && B.lap === best[y];
  const teams = [...new Set(S.drivers.map(d => d.team))].map(name => [name, codes.filter(c => driver(c).team === name).slice(0, 2)]).filter(([, two]) => two.length === 2);
  const pick = ([x, y]) => set({ code: x, lap: best[x] }, { code: y, lap: best[y] }, "");
  quick.className = "quick";
  quick.innerHTML = `<select aria-label="${t("Compare team-mates")}"><option value="">${t("Compare team-mates")}</option>${teams.map(([name, two], i) => `<option value="${i}" ${isBest(...two) ? "selected" : ""}>${esc(name)} (${two.join(" – ")})</option>`).join("")}</select>`;
  const reset = button(quick, "First two", () => pick(firstTwo), `btn ${isBest(...firstTwo) ? "on" : ""}`);
  reset.title = firstTwo.join(" – "); quick.prepend(reset);
  $("select", quick).onchange = e => e.target.value && pick(teams[e.target.value][1]);
  top.prepend(quick);
  top.querySelectorAll(".versus select").forEach(s => s.onchange = () => {
    const now = { a: { ...A }, b: { ...B } }, x = now[s.dataset.s];
    if (s.dataset.k === "year") return go(here("duel"), `a=${A.code}:${A.lap}&b=${B.code}${s.value ? `&y=${s.value}` : ""}`);
    if (s.dataset.k === "code") { x.code = s.value; x.lap = (s.dataset.s === "a" ? best : bestB)[s.value]; } else x.lap = +s.value;
    set(now.a, now.b);
  });
  years().then(list => { const el = $('[data-k="year"]', top); if (el && list.length) el.innerHTML = [{ year: S.meta.year }, ...list].sort((a, b) => b.year - a.year).map(y => { const v = y.round ? `${y.year}:${y.round}` : ""; return `<option value="${v}" ${y.year === O.meta.year ? "selected" : ""}>${y.year}</option>`; }).join(""); });

  let C;
  try { C = (await api(`/api/compare/${S.meta.year}/${S.meta.round}/${S.meta.code}?a=${A.code}:${A.lap}&b=${B.code}:${B.lap}${O === S ? "" : `&other=${O.meta.year}:${O.meta.round}`}`)).body; }
  catch (e) { if (id === request && grid.isConnected) card(grid, { title: "Telemetry not available", html: `<p class="sub">${esc(e.message)}</p>` }); return; }
  if (id !== request || !grid.isConnected) return;
  const na = label(A), nb = label(B); compared = [na, nb];
  const X = C.dist, total = X[X.length - 1];
  // the faster lap is the reference: it is the zero line of the gap, in its colour
  const swap = diff < 0, [ref, chaser, refColor, chaserColor] = swap ? [nb, na, cb, ca] : [na, nb, ca, cb], gaps = swap ? C.delta.map(v => 0 - v) : C.delta;

  const power = C.a.level || C.b.level, warn = Math.abs(C.lengths[1] / C.lengths[0] - 1) > .015;
  const sections = lapSections(C, total);
  const usable = CHARTS.filter(([k]) => k === "delta" || k === "sections" || C.a[k] || C.b[k]), sides = [[na, C.a, ca], [nb, C.b, cb]];
  const active = () => { const list = usable.filter(([k]) => !hidden.has(k)); return list.length ? list : usable.slice(0, 2); };
  const speeds = [...C.a.speed, ...C.b.speed], limits = { speed: { min: Math.floor((Math.min(...speeds) - 45) / 50) * 50, max: Math.ceil((Math.max(...speeds) + 35) / 50) * 50 }, level: { max: Math.ceil(C.capacity) } };
  const HEADROOM = 52, FOOT = 60, SPACE = 18, heightOf = list => HEADROOM + FOOT + list.reduce((h, r) => h + r[2] + SPACE, -SPACE);
  const zip = v => X.map((x, i) => [x, v[i]]);
  // who gains, in the colour of the driver: a positive value is for the first one
  const gained = (v, digits) => Math.abs(v) < .005 ? t("no difference") : `<b style="color:${readable(v > 0 ? ca : cb)}">${t("{name} gains {gap} s", { name: esc(v > 0 ? na : nb), gap: Math.abs(v).toFixed(digits) })}</b>`;
  const telemetry = () => {
    const list = active(), every = range(list.length); let y = HEADROOM;
    const boxes = list.map(r => { const g = { left: 62, right: 14, top: y, height: r[2] }; y += r[2] + SPACE; return g; });
    const trace = (i, name, values, color, more) => ({ type: "line", name, xAxisIndex: i, yAxisIndex: i, data: zip(values), showSymbol: false, color, lineStyle: { width: list[i][0] === "speed" ? 2 : 1.5 }, ...more });
    const speedAt = list.findIndex(([k]) => k === "speed");
    return { animation: false, legend: { top: 0, left: 0, data: [na, nb], textStyle: { color: INK }, icon: "roundRect", itemHeight: 4, selectedMode: false }, grid: boxes,
      axisPointer: { link: [{ xAxisIndex: "all" }], lineStyle: { color: SOFT } },
      tooltip: { trigger: "axis", transitionDuration: 0, formatter: ps => { const i = Math.max(0, Math.min(X.length - 1, Math.round(ps[0].axisValue / total * (X.length - 1)))), s = sections.find(s => i < s.to) || sections.at(-1); return `${(X[i] / 1000).toFixed(2)} km<br>${s.name}: ${gained(s.gain, 2)}<br>${t("Gap")} ${esc(chaser)} <b>${signed(gaps[i])} s</b><br>${sides.map(([n, x, c]) => `<i class="tag" style="--c:${c}"></i>${esc(n)} <b>${Math.round(x.speed[i])} km/h</b>, ${t("gear {n}", { n: x.gear[i] })}, ${t("throttle {n}%", { n: x.throttle[i] })}${x.brake[i] ? `, ${t("braking")}` : ""}${x.level ? `, ${t("battery {n} MJ", { n: x.level[i].toFixed(1) })} (${signed(x.battery[i], 0)} kW)` : ""}`).join("<br>")}`; } },
      xAxis: list.map((_, i) => axis({ type: "value", gridIndex: i, min: 0, max: total, axisLabel: { show: i === list.length - 1, formatter: v => `${(v / 1000).toFixed(1)} km` } })),
      yAxis: list.map(([k, n, , unit, o], i) => k === "sections" ? axis({ type: "category", gridIndex: i, data: [t("Corners"), t("Straights")], axisLine: { show: false }, axisLabel: { fontSize: 11, interval: 0 }, axisPointer: { show: false } }) : valueAxis({ gridIndex: i, name: k === "level" || k === "battery" ? `${t(n)}, ${t("estimate")} (${unit})` : unit ? `${t(n)} (${unit})` : n, nameGap: 44, nameTextStyle: { color: SOFT, fontSize: 11 }, ...o, ...limits[k] })),
      dataZoom: [{ type: "inside", xAxisIndex: every, zoomOnMouseWheel: "ctrl", filterMode: "none" }, { id: "slider", type: "slider", xAxisIndex: every, bottom: 6, height: 14, filterMode: "none", borderColor: "transparent", backgroundColor: RAISED, fillerColor: "rgba(162,167,178,.22)", handleStyle: { color: SOFT, borderColor: SOFT }, moveHandleSize: 0, brushSelect: false, textStyle: { color: SOFT }, labelFormatter: v => `${(v / 1000).toFixed(1)} km`, showDataShadow: false }],
      series: [...every.map(i => ({ type: "line", xAxisIndex: i, yAxisIndex: i, data: [], silent: true, markLine: trackLines(total, C.sectors, i === 0) })),
        ...list.flatMap(([k], i) => k === "sections" ? [sectionBlocks(sections, X, i, ca, cb)] : k === "delta" ? [trace(i, chaser, gaps, chaserColor, { markLine: { silent: true, symbol: "none", animation: false, z: 1, label: { show: false }, lineStyle: { color: refColor, type: "solid", width: 2 }, data: [{ yAxis: 0, name: ref }] } })] : sides.filter(r => r[1][k]).map(([n, x, c]) => trace(i, n, x[k], c, ["brake", "gear", "rpm"].includes(k) ? { step: "end" } : {}))),
        ...(speedAt < 0 ? [] : [{ id: "speeds", type: "scatter", z: 10, xAxisIndex: speedAt, yAxisIndex: speedAt, silent: true, symbolSize: 1, data: [], labelLayout: { hideOverlap: true } }])] };
  };
  // the head of the saved picture: lap time, gap and sectors, the best ones in white
  const faster = (x, y) => x != null && (y == null || x <= y);
  const line = (name, lap, other, color) => ({ color, cells: [[name, 22, true], [lapTime(lap.t), 200, true], [other.t != null && lap.t > other.t ? signed(lap.t - other.t) : "", 350, false],
    ...(lap.s || []).flatMap((v, i) => v == null ? [] : [[`S${i + 1}`, 520 + i * 200, false], [v.toFixed(3), 562 + i * 200, faster(v, other.s?.[i])]])] });
  const tel = card(grid, { title: "Telemetry", sub: warn ? "The two layouts have different lengths: the comparison is approximate." : t("Where the gap is below zero, {b} is ahead.", { b: esc(chaser) }), width: "w8", height: heightOf(active()), option: telemetry(),
    picture: { rows: [line(na, ta, tb, ca), line(nb, tb, ta, cb)], crop: 24, clean: on => tel.chart.setOption({ dataZoom: [{}, { id: "slider", show: !on }], legend: { show: !on } }) },
    data: () => [["Distance", "Gap", `${na} km/h`, `${nb} km/h`, t("{x} gear", { x: na }), t("{x} gear", { x: nb })], range(X.length).filter(i => i % 10 === 0).map(i => [`${X[i]} m`, signed(gaps[i]), Math.round(C.a.speed[i]), Math.round(C.b.speed[i]), C.a.gear[i], C.b.gear[i]])] });
  const choice = document.createElement("div");
  choice.className = "chips";
  for (const [k, n] of usable) {
    const b = button(choice, n, () => {
      const { startValue, endValue } = tel.chart.getOption().dataZoom[0];
      hidden.has(k) ? hidden.delete(k) : active().length > 1 && hidden.add(k);
      try { localStorage.setItem("chartsOff", JSON.stringify([...hidden])); } catch { /* storage not allowed */ }
      choice.querySelectorAll("button").forEach((x, i) => x.setAttribute("aria-pressed", active().includes(usable[i])));
      tel.chart.getDom().style.height = `${heightOf(active())}px`; tel.chart.resize();
      tel.chart.setOption(base(telemetry()), true);
      tel.chart.dispatchAction({ type: "dataZoom", startValue, endValue });
      labels();
    });
    b.setAttribute("aria-pressed", active().some(r => r[0] === k));
  }
  $("header", tel).after(choice);
  const sum = corner => sections.reduce((v, s) => v + (s.corner === corner ? s.gain : 0), 0);
  choice.insertAdjacentHTML("afterend", `<div class="facts">${[["On the straights", false], ["In the corners, braking included", true]].map(([n, k]) => `<p><strong>${t(n)}</strong>${gained(sum(k), 2)}</p>`).join("")}<p>${t("Under the gap: seconds gained in every straight and corner, in the colour of who gains them. Precise to about 0.04 s.")}</p></div>`);
  const zoomTo = z => tel.chart.dispatchAction({ type: "dataZoom", startValue: z ? Math.max(0, z[0] * total - 60) : 0, endValue: z ? Math.min(total, z[1] * total + 60) : total });

  const right = document.createElement("div");
  right.className = "w4"; right.style.cssText = "display:grid;gap:16px;align-content:start;min-width:0";
  grid.append(right);
  const map = card(right, { title: "Track map", sub: t("Coloured by who gains time. Press play for the ghost lap: the charts follow it.") + (S.track.estimated ? ` ${t("Corner numbers are not published yet: letters mark the slow points.")}` : ""), html: '<div id="map"></div><div class="live"></div><div class="play"></div>' });
  const track = drawMap($("#map", map), C, ca, cb);
  const live = i => { $(".live", map).innerHTML = [["", `<b style="color:${readable(ca)}">${esc(na)}</b>`, `<b style="color:${readable(cb)}">${esc(nb)}</b>`], [t("Speed"), `${Math.round(C.a.speed[i])} km/h`, `${Math.round(C.b.speed[i])} km/h`], [t("Gear"), C.a.gear[i], C.b.gear[i]], ...(power ? [[t("Battery"), ...[C.a, C.b].map(x => x.level ? `${x.level[i].toFixed(1)} MJ` : "–")]] : []), [t("Gap"), ...(swap ? [`${signed(gaps[i])} s`, ""] : ["", `${signed(gaps[i])} s`])]].flat().map(v => `<span>${v}</span>`).join(""); };
  live(0);
  tel.chart.on("updateAxisPointer", e => { const v = e.axesInfo?.[0]?.value; if (v == null || track.playing) return; const i = Math.min(X.length - 1, Math.max(0, Math.round(v / total * (X.length - 1)))); track.at(i, i); live(i); });
  ghost($(".play", map), $(".tools", tel), C, track, live, follower(tel.chart, total, [ca, cb], HEADROOM, FOOT));
  remarks(card(right, { title: "Race engineer", sub: "Differences smaller than the resolution of the telemetry are not mentioned." }), C.insights, zoomTo);
  button($(".tools", tel), "Whole lap", () => zoomTo(null));
  const labels = speedLabels(tel, C, X, readable(ca), readable(cb), () => active().findIndex(([k]) => k === "speed"));

  card(grid, { title: "Corner by corner", sub: t("Section around every corner. Time: positive when {a} gains. Braking: metres before the corner. Full throttle: metres after it (negative: before). Both precise to about 20 m.", { a: esc(na) }), width: "w7",
    html: table([S.track.estimated ? "Section" : "Turn", "Time", ...["{x} min km/h", "{x} brakes at", "{x} full throttle"].flatMap(k => [na, nb].map(x => t(k, { x })))], C.corners.map(c => [esc(c.n), signed(c.gain), c.a.min, c.b.min, ...["brake", "full"].flatMap(k => [c.a[k], c.b[k]].map(v => v == null ? "–" : `${v} m`))])) });
  const reach = Math.ceil(Math.max(...["a", "b"].flatMap(k => [...C[k].lat, ...C[k].lon].map(Math.abs))));
  card(grid, { title: "G-force", sub: "Up: acceleration. Down: braking. Sides: cornering. Estimated from speed and position.", width: "w5", height: 420,
    option: { legend: { top: 0, left: 0, textStyle: { color: SOFT }, icon: "circle" }, grid: { left: 48, right: 14, top: 36, bottom: 44 }, tooltip: { formatter: p => `${p.seriesName}<br>${t("Lateral (g)")} ${p.value[0]}<br>${t("Longitudinal (g)")} ${p.value[1]}` },
      xAxis: valueAxis({ name: "Lateral (g)", min: -reach, max: reach }), yAxis: valueAxis({ name: "Longitudinal (g)", nameGap: 32 }),
      series: [[na, C.a, ca], [nb, C.b, cb]].map(([name, x, color]) => ({ type: "scatter", name, symbolSize: 5, itemStyle: { color, opacity: .65 }, data: x.lat.map((v, i) => [v, x.lon[i]]) })) } });
  // [name, key, unit, what is better: 1 more, -1 less, nothing when it does not say who is better, smallest gap that counts]
  const st = [["Top speed", "top", " km/h", 1, 1], ["Minimum speed", "min", " km/h", 1, 1], ["Full throttle", "full", "%", 1, .5], ["Braking", "brake", "%", -1, .5], ["Coasting", "coast", "%", -1, .5], ["Gear changes", "shifts", ""]];
  const profile = ([n, k, u, better, least], va, vb) => {
    const gap = better && va != null && vb != null ? (va - vb) * better : 0, clear = better && Math.abs(gap) >= least - 1e-6;
    return [t(n), ...[[va, gap], [vb, -gap]].map(([v, g]) => ({ cls: "", html: `<span class="${!clear ? "even" : g > 0 ? "win" : "lose"}">${v == null ? "–" : `${v}${u}`}</span>` }))];
  };
  card(grid, { title: "Lap profile", sub: "Green: better. Red: worse. No colour: almost equal, or not a matter of better or worse. Percentages of the lap time.", html: `<div class="profile" style="--a:${readable(ca)};--b:${readable(cb)}">${table(["", na, nb], [...st.map(r => profile(r, C.a.stats[r[1]], C.b.stats[r[1]])),
    ...(power ? [["Speed lost at full throttle", "clip", " s", -1, .2], ["Battery used (estimate)", "out", " MJ"], ["Battery recovered (estimate)", "in", " MJ"]].map(r => profile(r, C.a.energy?.[r[1]], C.b.energy?.[r[1]])) : [])])}</div>` });
}

const others = new Map();
async function otherYear(grid, year, round, id) {
  const key = `${year}/${round}/${S.meta.code}`, from = S;
  if (others.has(key)) return others.get(key);
  const el = card(grid, { title: `${S.meta.gp} ${year}`, html: `<p class="sub">${t("Loading the other year. The first time it takes about a minute.")}</p><div class="bar"></div>` });
  for (let tries = 0; tries < 200; tries++) {
    const { status, body } = await api(`/api/session/${key}`);
    if (id !== request || !grid.isConnected || S !== from) return null;
    if (status === 200) { el.remove(); others.set(key, body); return body; }
    await wait(2000);
  }
  throw new Error(t("The analysis is taking too long. Please try again later."));
}
const years = async () => S.years ||= (await api(`/api/years/${S.meta.year}/${S.meta.round}/${S.meta.code}`)).body;

/* The lap cut into straights and corners. A corner starts when the first of the two drivers lifts and ends
   when both are again at full throttle; a short burst between two corners is part of them, and a long
   sequence is cut where the speed is highest. `gain`: seconds, positive for the first driver. */
function lapSections(C, total) {
  const n = C.dist.length, step = total / (n - 1), v = C.a.speed.map((x, i) => (x + C.b.speed[i]) / 2);
  const kind = range(n - 1).map(i => [C.a, C.b].some(x => x.throttle[i] < 95 || x.brake[i] > 0));
  const cut = () => { const out = []; kind.forEach((corner, i) => { const last = out.at(-1); last?.corner === corner ? last.to = i + 1 : out.push({ corner, from: i, to: i + 1 }); }); return out; };
  const turnInto = (corner, which) => cut().filter(r => r.corner !== corner && which(r)).forEach(r => kind.fill(corner, r.from, r.to));
  const drop = r => { const w = v.slice(r.from, r.to + 1); return Math.max(...w) - Math.min(...w); };
  turnInto(false, r => (r.to - r.from) * step < 50 || drop(r) < 8);                                        // a lift, not a corner
  turnInto(true, r => (r.to - r.from) * step < 150 && r.from > 0 && r.to < n - 1);
  const tops = turningPoints(v, 14).filter(p => p.top).map(p => p.i), room = 80 / step, turns = S.track.corners;
  return cut().flatMap(r => {
    const at = r.corner ? tops.filter(i => i - r.from > room && r.to - i > room) : [], edges = [r.from, ...at, r.to];
    return edges.slice(1).map((to, k) => ({ corner: r.corner, from: edges[k], to }));
  }).map(r => {
    const mine = turns.filter(c => c.u * (n - 1) >= r.from && c.u * (n - 1) < r.to).map(c => c.n), label = mine.length > 1 ? `${mine[0]}-${mine.at(-1)}` : mine[0];
    return { ...r, gain: C.delta[r.to] - C.delta[r.from], name: !r.corner ? t("Straight") : label ? esc(t(S.track.estimated ? "Section {n}" : "Turn {n}", { n: label })) : t("Corner") };
  });
}
// two rows of blocks, straights above and corners below: the number is what the driver of that colour gains there
function sectionBlocks(sections, X, i, ca, cb) {
  const text = s => Math.abs(s.gain).toFixed(2), most = Math.max(.05, ...sections.map(s => Math.abs(s.gain)));
  return { type: "custom", z: 5, xAxisIndex: i, yAxisIndex: i, silent: true, clip: true, encode: { x: [0, 1], y: 2 }, data: sections.map(s => [X[s.from], X[s.to], s.corner ? 0 : 1]),
    renderItem: (params, api) => {
      const box = params.coordSys, s = sections[params.dataIndex], row = s.corner ? 0 : 1, h = api.size([0, 1])[1] - 3;
      const span = q => [Math.max(box.x, api.coord([X[q.from], row])[0]), Math.min(box.x + box.width, api.coord([X[q.to], row])[0])], middle = q => { const [x, y] = span(q); return (x + y) / 2; };
      const [x0, x1] = span(s), y = api.coord([0, row])[1];
      if (x1 - x0 < 1) return;
      // where the numbers would overlap, the biggest ones stay
      const kept = []; sections.filter(q => q.corner === s.corner && span(q)[1] - span(q)[0] > 8).sort((p, q) => Math.abs(q.gain) - Math.abs(p.gain)).forEach(q => { if (kept.every(k => Math.abs(middle(k) - middle(q)) > 30)) kept.push(q); });
      const none = Math.abs(s.gain) < .005, color = none ? SOFT : s.gain > 0 ? ca : cb;
      return { type: "group", children: [
        { type: "rect", shape: { x: x0 + .5, y: y - h / 2, width: Math.max(1, x1 - x0 - 1), height: h, r: 3 }, style: { fill: color, opacity: none ? .12 : .16 + .34 * Math.abs(s.gain) / most } },
        ...(kept.includes(s) ? [{ type: "text", style: { text: text(s), x: Math.min(box.x + box.width - 13, Math.max(box.x + 13, middle(s))), y, align: "center", verticalAlign: "middle", fill: none ? SOFT : mix(readable(color), "#ffffff", .3), font: "700 12px system-ui, sans-serif", stroke: CARD, lineWidth: 2 } }] : [])] };
    } };
}

// lowest and highest speeds along the lap: a point counts when the speed then changes by at least `depth`
function turningPoints(v, depth) {
  const out = []; let hi = 0, lo = 0, dir = 0;
  for (let i = 1; i < v.length; i++) {
    if (v[i] > v[hi]) hi = i;
    if (v[i] < v[lo]) lo = i;
    if (dir >= 0 && v[hi] - v[i] >= depth) { out.push({ i: hi, top: true }); dir = -1; lo = i; }
    else if (dir <= 0 && v[i] - v[lo] >= depth) { out.push({ i: lo, top: false }); dir = 1; hi = i; }
  }
  // the start and the finish are not corners
  return out.filter(p => p.i > 5 && p.i < v.length - 6);
}

// above the higher speed, below how much the other driver is slower, each in the colour of its driver
const speedText = (a, b) => a >= b ? `{a|${a}}\n{b|${a === b ? "+0" : `−${a - b}`}}` : `{b|${b}}\n{a|−${b - a}}`;
// minimum speeds in the corners and top speeds on the straights, written on the chart (and on the saved picture)
const FONT = { fontSize: 13, fontWeight: 700, lineHeight: 14 };
let speedsOn = true;       // all written, until the button is switched off
function speedLabels(tel, C, X, inkA, inkB, where) {
  const chart = tel.chart, points = turningPoints(C.a.speed.map((v, i) => (v + C.b.speed[i]) / 2), 14), picked = new Set();
  const rows = points.map(p => {
    const [va, vb] = [C.a.speed, C.b.speed].map(v => Math[p.top ? "max" : "min"](...v.slice(Math.max(0, p.i - 8), p.i + 9)));
    return { value: [X[p.i], p.top ? Math.max(va, vb) : Math.min(va, vb)], label: { show: true, position: p.top ? "top" : "bottom", distance: 3, formatter: speedText(Math.round(va), Math.round(vb)),
      rich: { a: { color: inkA, ...FONT }, b: { color: inkB, ...FONT } }, textBorderColor: CARD, textBorderWidth: 2 } };
  });
  if (speedsOn) rows.forEach((_, k) => picked.add(k));
  const draw = () => { if (where() >= 0) chart.setOption({ series: [{ id: "speeds", data: rows.filter((_, k) => picked.has(k)) }] }); all.hidden = where() < 0; all.classList.toggle("on", picked.size === rows.length); };
  const all = button($(".tools", tel), "Speeds", () => { speedsOn = picked.size !== rows.length; picked.clear(); if (speedsOn) rows.forEach((_, k) => picked.add(k)); draw(); }, "btn");
  $(".tools", tel).prepend(all);
  chart.getZr().on("click", e => {
    const at = [e.offsetX, e.offsetY], gridIndex = where();
    if (gridIndex < 0 || !chart.containPixel({ gridIndex }, at)) return;
    const x = chart.convertFromPixel({ gridIndex }, at)[0], k = points.reduce((b, p, j) => Math.abs(X[p.i] - x) < Math.abs(X[points[b].i] - x) ? j : b, 0);
    picked.has(k) ? picked.delete(k) : picked.add(k); draw();
  });
  draw();
  return draw;
}

function drawMap(el, C, ca, cb) {
  const r = S.track.rotation * Math.PI / 180, turn = (x, y) => [x * Math.cos(r) - y * Math.sin(r), -(x * Math.sin(r) + y * Math.cos(r))];
  const line = t => t.x.map((x, i) => turn(x, t.y[i])), a = line(C.a), b = line(C.b), xs = a.map(p => p[0]), ys = a.map(p => p[1]);
  const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)], size = Math.max(x1 - x0, y1 - y0), pad = size * .09, w = size / 60;
  const parts = 25, n = a.length;
  const pieces = range(parts).map(k => { const i = Math.round(k * (n - 1) / parts), j = Math.round((k + 1) * (n - 1) / parts);
    return `<polyline points="${a.slice(i, j + 1).map(p => p.map(Math.round).join()).join(" ")}" fill="none" stroke="${C.delta[j] - C.delta[i] >= 0 ? ca : cb}" stroke-width="${w}" stroke-linecap="butt"/>`; }).join("");
  const labels = S.track.corners.map(c => { const g = c.angle * Math.PI / 180, [x, y] = turn(c.x + Math.cos(g) * size * .05, c.y + Math.sin(g) * size * .05); return `<text x="${x}" y="${y}" fill="${SOFT}" font-size="${size / 32}" text-anchor="middle" dominant-baseline="middle">${esc(c.n)}</text>`; }).join("");
  const [s, e] = [a[0], a[2]], len = Math.hypot(e[0] - s[0], e[1] - s[1]) || 1, nx = -(e[1] - s[1]) / len * w * 1.6, ny = (e[0] - s[0]) / len * w * 1.6;
  el.innerHTML = `<svg viewBox="${x0 - pad} ${y0 - pad} ${x1 - x0 + 2 * pad} ${y1 - y0 + 2 * pad}" role="img" aria-label="${t("Track map")}">${pieces}<line x1="${s[0] - nx}" y1="${s[1] - ny}" x2="${s[0] + nx}" y2="${s[1] + ny}" stroke="${INK}" stroke-width="${w / 2}"/>${labels}
    <circle r="${w * 1.25}" fill="${cb}" stroke="${CARD}" stroke-width="${w * .45}"/><circle r="${w * 1.25}" fill="${ca}" stroke="${CARD}" stroke-width="${w * .45}"/></svg>`;
  const [dotB, dotA] = el.querySelectorAll("circle");
  const put = (dot, p, f) => { const i = Math.floor(f), j = Math.min(n - 1, i + 1), k = f - i; dot.setAttribute("cx", p[i][0] + (p[j][0] - p[i][0]) * k); dot.setAttribute("cy", p[i][1] + (p[j][1] - p[i][1]) * k); };
  const api = { playing: false, at: (i, j) => { put(dotA, a, i); put(dotB, a, j); } };   // both on the same line: only the gap matters
  api.at(0, 0);
  return api;
}

/* The charts during the ghost lap: what is still to come is grey, and the colours arrive with the cars.
   It is a veil above the chart, so the chart itself is not drawn again at every step. */
function follower(chart, total, colors, top, bottom) {
  const box = chart.getDom(), veil = document.createElement("div"), marks = colors.map(c => { const m = document.createElement("div"); m.className = "cursor"; m.style.background = c; return m; });
  veil.className = "veil"; box.append(veil, ...marks);
  let now = null;
  const draw = () => {
    [veil, ...marks].forEach(x => { x.hidden = !now; });
    if (!now) return;
    const left = 62, right = chart.getWidth() - 14, height = `${chart.getHeight() - top - bottom}px`, at = now.map(u => chart.convertToPixel({ xAxisIndex: 0 }, u * total)), from = Math.min(right, Math.max(left, ...at));
    Object.assign(veil.style, { top: `${top}px`, height, left: `${from}px`, width: `${right - from + 2}px` });
    marks.forEach((m, k) => { m.hidden = at[k] < left || at[k] > right; Object.assign(m.style, { top: `${top}px`, height, left: `${at[k] - 1}px` }); });
  };
  chart.on("rendered", () => now && draw());       // zoom, new size, charts switched on or off
  draw();
  return u => { now = u; draw(); };
}

function ghost(el, tools, C, track, live, follow) {
  let raf, clock = 0, last, speed = 4;
  const end = Math.max(C.a.time.at(-1), C.b.time.at(-1));
  const find = (t, v) => { let lo = 0, hi = t.length - 1; if (v <= t[0]) return 0; if (v >= t[hi]) return hi; while (hi - lo > 1) { const m = (lo + hi) >> 1; t[m] <= v ? lo = m : hi = m; } return lo + (v - t[lo]) / Math.max(1e-6, t[hi] - t[lo]); };
  const size = C.a.time.length - 1, say = text => plays.forEach(b => { b.textContent = text; });
  const stop = () => { cancelAnimationFrame(raf); track.playing = false; say(`▶ ${t("Play")}`); };
  const finish = () => { stop(); clock = 0; follow(null); quit.hidden = true; };
  const frame = now => {
    // the first frame can carry a time earlier than the click
    clock += Math.max(0, now - (last ?? now)) / 1000 * speed; last = now;
    const i = find(C.a.time, clock), j = find(C.b.time, clock); track.at(i, j); live(Math.floor(i)); follow([i / size, j / size]);
    if (clock >= end) return finish();
    raf = requestAnimationFrame(frame);
  };
  const toggle = () => { if (track.playing) return stop(); track.playing = true; say(`❚❚ ${t("Pause")}`); quit.hidden = false; last = null; raf = requestAnimationFrame(frame); };
  // the same button beside the map and above the charts
  const plays = [el, tools].map(place => button(place, `▶ ${t("Play")}`, toggle, "btn"));
  tools.prepend(plays[1]);
  const quit = button(el, "Stop", () => { finish(); track.at(0, 0); live(0); }, "btn"); quit.hidden = true;
  const rates = [1, 4, 10].map(v => button(el, `${v}×`, b => { speed = v; rates.forEach(x => x.classList.toggle("on", x === b)); }, v === speed ? "btn on" : "btn"));
  stopPlay = stop;
}

/* ---------------------------------------------------------------- energy */

// kW of the combustion engine, as in energy.py
const engineOf = year => year < 2027 ? 400 : year < 2028 ? 420 : 450;
function energy(grid) {
  const E = [...S.energy.rows].sort((a, b) => a.clip - b.clip), names = E.map(r => r.code), height = 60 + E.length * 26;
  batteryLevels(grid);
  const y = o => axis({ type: "category", data: o, inverse: true, axisLabel: { color: INK, interval: 0 }, axisLine: { show: false } });
  card(grid, { title: "Speed lost at full throttle", sub: t("Seconds per lap in which the car slows down with the throttle fully open: the battery is empty, or the motor is charging it. Measured.") + (S.meta.race ? ` ${t("Average of the clean laps.")}` : ` ${t("Best lap of every driver.")}`), width: "w6", height,
    option: { grid: { left: 46, right: 60, top: 4, bottom: 8 }, xAxis: { type: "value", show: false }, yAxis: y(names), tooltip: { formatter: p => { const r = E[p.dataIndex]; return `${esc(driver(r.code).name)}<br><b>${r.clip.toFixed(1)} s</b><br>${t("Biggest drop: {n} km/h", { n: Math.round(r.lost) })}`; } },
      series: [{ type: "bar", barWidth: 15, data: E.map(r => ({ value: r.clip, itemStyle: { color: colorOf(r.code), borderRadius: [0, 4, 4, 0] } })), label: { show: true, position: "right", color: INK, fontSize: 12, formatter: p => `${p.value.toFixed(1)} s` } }] },
    data: () => [["Driver", "Seconds", "Biggest drop"], E.map(r => [tag(r.code), r.clip.toFixed(1), `${Math.round(r.lost)} km/h`])] });
  const U = [...S.energy.rows].sort((a, b) => b.out - a.out);
  card(grid, { title: "Battery per lap (estimate)", sub: "Energy that the electric motor gives to the wheels, and energy it recovers, in MJ.", width: "w6", height,
    option: { grid: { left: 46, right: 40, top: 30, bottom: 8 }, legend: { top: 0, left: 0, textStyle: { color: SOFT }, icon: "roundRect", itemHeight: 8 }, xAxis: { type: "value", show: false }, yAxis: y(U.map(r => r.code)),
      tooltip: { trigger: "axis", axisPointer: { type: "none" }, formatter: ps => `${esc(driver(ps[0].name).name)}<br>${ps.map(p => `${p.marker}${p.seriesName} <b>${p.value.toFixed(1)} MJ</b>`).join("<br>")}` },
      series: [["Used", "out", "#338ced"], ["Recovered", "in", "#00a888"]].map(([n, k, color]) => ({ type: "bar", name: t(n), color, barWidth: 8, barGap: "25%", itemStyle: { borderRadius: [0, 3, 3, 0] }, data: U.map(r => r[k]), label: { show: true, position: "right", color: SOFT, fontSize: 11, formatter: p => p.value.toFixed(1) } })) },
    data: () => [["Driver", "Used", "Recovered", "Recovered at full throttle"], U.map(r => [tag(r.code), `${r.out.toFixed(1)} MJ`, `${r.in.toFixed(1)} MJ`, `${r.clipIn.toFixed(1)} MJ`])] });
  card(grid, { title: "How the estimate works", html: `<p class="sub">${t("The teams do not publish the battery data. The power at the wheels is calculated from the acceleration; what the engine (about {n} kW) cannot give must come from the battery, what is missing goes into it. All the cars are assumed to have the same drag and engine: a car with more drag looks like one that uses less battery. Trust the differences along the lap more than the totals, which can be wrong by 1-2 MJ.", { n: engineOf(S.meta.year) })}</p><p class="sub">${t("The charge at the start is not public either: a timed lap is assumed to start with a full battery, a race lap with the same charge that it has at the end.")}</p>` });
}

async function batteryLevels(grid) {
  const from = S, el = document.createElement("div");
  el.className = "grid"; el.style.gridColumn = "span 12";
  grid.append(el);
  let D;
  try { D = (await api(`/api/battery/${S.meta.year}/${S.meta.round}/${S.meta.code}`)).body; } catch { return el.remove(); }
  if (S !== from || !el.isConnected) return;
  const codes = D.rows.map(r => r.code), total = D.dist.at(-1), chosen = { get: () => levels ||= new Set(codes.slice(0, 3)), set: v => { levels = v; } };
  let levels = null;
  const option = () => ({ grid: { left: 58, right: 48, top: 38, bottom: 30 }, xAxis: axis({ type: "value", min: 0, max: total, axisLabel: { formatter: v => `${(v / 1000).toFixed(1)} km` }, axisPointer: { label: { show: false } } }), yAxis: valueAxis({ name: `${t("Battery")} (MJ)`, nameGap: 40, min: 0, max: Math.ceil(D.capacity), interval: 1 }),
    tooltip: { trigger: "axis", formatter: ps => { const rows = ps.filter(p => p.seriesName.length === 3); return rows.length ? `${(rows[0].value[0] / 1000).toFixed(2)} km<br>${[...rows].sort((a, b) => b.value[1] - a.value[1]).map(p => `${p.marker}${p.seriesName} <b>${p.value[1].toFixed(1)} MJ</b>`).join("<br>")}` : ""; } },
    series: [{ type: "line", data: [], silent: true, markLine: trackLines(total, D.sectors, true) }, ...D.rows.filter(r => chosen.get().has(r.code)).map(r => ({ type: "line", name: r.code, data: r.level.map((v, i) => [D.dist[i], v]), showSymbol: false, color: colorOf(r.code), lineStyle: { width: 2 }, emphasis: { focus: "series" }, endLabel: { show: true, formatter: r.code, color: readable(colorOf(r.code)), fontSize: 12 }, labelLayout: { moveOverlap: "shiftY" } }))] });
  chips(el, () => c.chart.setOption(base(option()), { replaceMerge: ["series"] }), chosen, codes);
  const c = card(el, { title: "Battery charge along the best lap (estimate)", sub: t("Falls when the electric motor pushes, rises when it recharges. Full: {n} MJ, the most the rules allow to use.", { n: D.capacity.toLocaleString(LOCALES[lang]) }), height: 360, option: option(),
    data: () => [["Driver", "Lap", "Lowest", "At the finish"], D.rows.map(r => [tag(r.code), r.lap, `${Math.min(...r.level).toFixed(1)} MJ`, `${r.level.at(-1).toFixed(1)} MJ`])] });
}

/* ---------------------------------------------------------------- conditions */

function weather(grid) {
  const W = S.weather, wet = W.rain.some(Boolean);
  const plot = (title, list, unit, width, extra) => card(grid, { title, width, height: 320, option: { legend: list.length > 1 ? { top: 0, left: 0, textStyle: { color: SOFT }, icon: "roundRect", itemHeight: 4 } : undefined, grid: { left: 52, right: 14, top: 36, bottom: 44 },
    tooltip: { trigger: "axis", formatter: ps => `${t("Minute")} ${Math.round(ps[0].axisValue)}<br>${ps.map(p => `${p.marker}${p.seriesName} <b>${p.value[1]} ${unit}</b>`).join("<br>")}` },
    xAxis: axis({ type: "value", name: "Minutes from the start of the recording", max: "dataMax" }), yAxis: valueAxis({ scale: true, axisLabel: { formatter: `{value} ${unit}` } }),
    series: list.map(([name, v, color]) => ({ type: "line", name: t(name), color, showSymbol: false, lineStyle: { width: 2 }, data: W.min.map((m, i) => [m, v[i]]) })) }, ...extra,
    data: () => [["Minute", ...list.map(l => l[0])], W.min.map((m, i) => [m, ...list.map(l => l[1][i])])] });
  plot(t("Temperatures") + (wet ? ` (${t("it rained")})` : ""), [["Track", W.track, "#e76624"], ["Air", W.air, "#338ced"]], "°C", "");
  plot("Wind", [["Wind", W.wind, "#338ced"]], "m/s", "w6");
  plot("Humidity", [["Humidity", W.hum, "#338ced"]], "%", "w6");
}

/* ---------------------------------------------------------------- season */

async function showSeason(year, id) {
  document.body.classList.remove("next"); document.body.classList.add("season");
  if (!calendar || (year && calendar.year !== year)) calendar = (await api(`/api/calendar${year ? `?year=${year}` : ""}`)).body;
  if (id !== visit) return;
  year = year || calendar.year;
  fillPickers(); clear(); message(`${t("Season")} ${year}`, "Loading the results", true);
  const D = (await api(`/api/season/${year}`)).body;
  if (id !== visit) return;
  document.title = `${t("Season")} ${year} — ${SITE_NAME}`;
  main.innerHTML = `<div class="head"><div><h1>${t("Season")} ${year}</h1><p class="sub">${t("After {n} rounds, sprints included", { n: D.rounds.length })}</p></div></div><div class="grid" style="margin-top:22px"></div>`;
  const grid = $(".grid", main), x = D.rounds.map(r => r.race);
  const colorIn = d => shade(d.color, !!d.code && D.drivers.some(x => x.team === d.team && x.code < d.code)), named = (d, name) => `<i class="tag" style="--c:${colorIn(d)}"></i>${esc(name)}`;
  const progress = (list, name) => ({ grid: { left: 48, right: 110, top: 14, bottom: 78 }, xAxis: axis({ type: "category", data: x, axisLabel: { rotate: 45, interval: 0, fontSize: 11 } }), yAxis: valueAxis(),
    tooltip: { trigger: "axis", formatter: ps => `${ps[0].axisValue}<br>${[...ps].sort((a, b) => b.value - a.value).map(p => `${p.marker}${esc(p.seriesName)} <b>${p.value}</b>`).join("<br>")}` },
    series: list.slice(0, 8).map(d => ({ type: "line", name: name(d), data: d.progress, color: colorIn(d), showSymbol: false, symbolSize: 8, lineStyle: { width: 2 }, emphasis: { focus: "series" }, endLabel: { show: true, color: readable(colorIn(d)), formatter: name(d) }, labelLayout: { moveOverlap: "shiftY" } })) });
  card(grid, { title: "Drivers' championship", sub: "Points after every round, first eight", height: 440, option: progress(D.drivers, d => d.code), data: () => [["Round", ...D.drivers.slice(0, 8).map(d => d.code)], x.map((r, i) => [r, ...D.drivers.slice(0, 8).map(d => d.progress[i])])] });
  const n = v => v ? v : "–";
  card(grid, { title: "Driver statistics", html: table(["Pos", "Driver", "Team", "Points", "Wins", "Podiums", "Poles", "Avg grid*", "Avg finish", "Places gained", "DNF", "Last 5"], D.drivers.map((d, i) => [i + 1, named(d, d.name), { cls: "l", html: esc(d.team) }, d.points, n(d.wins), n(d.podiums), n(d.poles), d.quali, d.race, { cls: d.gained > 0 ? "up" : d.gained < 0 ? "down" : "", html: signed(d.gained, 0) }, n(d.out), d.form.map(f => f ?? "R").join(" · ")]), 3, "aaaDDDDaadD-") + '<p class="sub">' + t("* Average qualifying position, before penalties.") + "</p>" });
  card(grid, { title: "Constructors' championship", sub: "Points after every round, first eight", width: "w6", height: 440, option: progress(D.teams, x => x.team), data: () => [["Pos", "Team", "Points"], D.teams.map((x, i) => [i + 1, named(x, x.team), x.points]), 2] });
  const versus = (a, b, [p, q]) => ({ cls: "", html: `${p > q ? `<b>${p}</b>` : p} – ${q > p ? `<b>${q}</b>` : q}` });
  card(grid, { title: "Team-mates head to head", sub: "Who finished ahead, when both were classified", width: "w6", html: table(["Team", "Drivers", "Qualifying", "Race"], D.duels.map(d => [named({ color: d.color }, d.team), { cls: "l", html: `${esc(d.a)} – ${esc(d.b)}` }, versus(d.a, d.b, d.quali), versus(d.a, d.b, d.race)]), 2) });
}

/* ---------------------------------------------------------------- */

let resizing;
addEventListener("resize", () => { clearTimeout(resizing); resizing = setTimeout(() => charts.forEach(c => c.resize()), 120); });
addEventListener("hashchange", route);
