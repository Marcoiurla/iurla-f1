"use strict";
/* The page of a session that has not started yet. */

async function showPreview(year, event, session, id) {
  clear();
  const starts = new Date(session.date + "Z");
  message(`${event.gp} ${year} · ${t(session.name)}`, "Preparing the preview", true);
  const P = (await api(`/api/preview/${year}/${event.round}/${session.code}`)).body;
  if (id !== visit) return;
  document.title = `${event.gp} ${year} · ${t(session.name)} — ${SITE_NAME}`;
  const when = starts.toLocaleString(LOCALES[lang], { weekday: "long", day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" });
  main.innerHTML = `<div class="head"><div><h1>${esc(event.event)} ${year}</h1><p class="sub">${esc(t(session.name))} · ${when} (${t("your time")}) · ${esc(event.location)}</p></div><div class="count" role="timer"></div></div><div class="grid" style="margin-top:22px"></div>`;
  const grid = $(".grid", main), count = $(".count", main);

  const tick = () => {
    if (id !== visit) return clearInterval(timer);
    const s = Math.floor((starts - Date.now()) / 1000);
    // the simulated clock of the tests can be in the past
    if (s <= 0) { count.textContent = ""; clearInterval(timer); return; }
    const [d, h, m] = [Math.floor(s / 86400), Math.floor(s / 3600) % 24, Math.floor(s / 60) % 60], two = v => String(v).padStart(2, "0");
    count.textContent = `${d ? `${d}${t("d")} ` : ""}${two(h)}:${two(m)}:${two(s % 60)}`;
    if (s === 1) setTimeout(() => { calendar = null; route(); }, 3000);
  };
  const timer = setInterval(tick, 1000); tick();

  if (P.test) {
    card(grid, { title: "Pre-season test", html: `<p class="sub">${t("Lap times, long runs and telemetry of every day appear here by themselves, a few minutes after the end of the day.")}</p>` });
    return circuitCards(grid, year, event.round);
  }
  const color = code => shade(P.drivers[code].color, Object.entries(P.drivers).some(([c, d]) => d.team === P.drivers[code].team && c < code));
  const name = code => `<i class="tag" style="--c:${color(code)}"></i>${esc(P.drivers[code].name)}`;
  const percent = v => v === 0 ? "<1%" : `${v}%`;
  const forecast = (title, sub, rows, heads, keys, note) => card(grid, { title, sub, width: "w6",
    html: table(["Driver", ...heads], rows.slice(0, 10).map(r => [name(r.code), ...keys.map((k, i) => i ? percent(r[k]) : `${percent(r[k])}<span class="meter"><i style="width:${r[k]}%;--c:${color(r.code)}"></i></span>`)])) + `<p class="note">${note}</p>` });
  const acc = P.accuracy, basis = P.practice ? "Based on recent form and on the practice of this weekend." : "Based on recent form. It is updated with the practice sessions.";
  const cards = {
    quali: () => P.quali && forecast("Qualifying forecast", basis, P.quali, ["Pole", "Top 3"], ["win", "top3"],
      t("Tested on the {n} rounds of {year}: average error {error} positions (copying the previous round: {naive}). The exact pole is hard to guess: {first} out of {n}.", { n: acc.rounds, year: acc.season, ...acc.quali })),
    race: () => forecast("Race forecast", P.grid ? "Based on the grid and on recent form." : "The grid is not known yet: it is the expected one.", P.race, ["Win", "Podium", "Points"], ["win", "top3", "top10"],
      t("Tested on the {n} rounds of {year} with the grid known: winner guessed {first} times out of {n}, {top3} podium places out of 3. Before qualifying it is much less precise.", { n: acc.rounds, year: acc.season, ...acc.race })),
  };
  (["R", "S"].includes(session.code) ? ["race", "quali"] : ["quali", "race"]).forEach(k => cards[k]());

  const G = P.strategy;
  if (G) {
    const bar = plan => `<div>${plan.map(([c, n]) => `<b style="--n:${n};--t:${TYRES[c] || SOFT}">${tyreName(c)} ${n}</b>`).join("")}</div>`;
    const used = Object.entries(G.used.stops).map(([n, cars]) => t("{cars} with {n} stops", { cars, n })).join(", ");
    card(grid, { title: "Best strategies", sub: t("Fastest ways to cover {laps} laps in the dry, without a safety car. A stop costs {loss} s.", { laps: G.laps, loss: G.loss }), width: "w7",
      html: G.plans.map((p, i) => `<div class="plan">${bar(p.plan)}<span>${i ? `+${p.gap.toFixed(1)} s` : t("fastest")}</span></div>`).join("") +
        `<p class="note">${t("In {year}, among the first ten: {used}. The winner:", { year: G.used.year, used })}</p><div class="plan">${bar(G.used.winner)}<span>${G.used.year}</span></div>` +
        `<p class="note">${t("Differences under 5 s are a tie. In the tests on 2026 the number of stops was right in {ok} races out of {n}: a safety car changes everything.", { ok: acc.strategy.ok, n: acc.strategy.n })}</p>` });
    const most = Math.max(...Object.values(G.tyres).map(x => x.wear));
    card(grid, { title: "Expected tyre wear", sub: G.practice ? "From the long runs of this weekend and from last year's race." : "From last year's race. It is updated with the practice sessions.", width: "w5",
      html: table(["Tyre", "Time lost per lap", "Laps analysed"], Object.entries(G.tyres).map(([c, x]) => [tyre(c), `${x.wear.toFixed(3)} s<span class="meter"><i style="width:${100 * x.wear / most}%;--c:${TYRES[c]}"></i></span>`, x.laps || "–"])) +
        `<p class="note">${t("With few laps the usual values of the compound weigh more.")}</p>` });
  }
  if (P.last) card(grid, { title: t("Last race here: {year}", { year: P.last.year }), width: "w6",
    html: table(["Pos", "Driver", "Team", "Grid"], P.last.rows.map(r => [/^\d+$/.test(r.status) ? r.pos : "DNF", `<i class="tag" style="--c:${r.color}"></i>${esc(r.name)}`, { cls: "l", html: esc(r.team) }, r.grid || t("Pit lane")]), 3) });
  if (P.record.length) card(grid, { title: "Best at this circuit", sub: "Drivers of today, all their races here", width: "w6",
    html: table(["Driver", "Races", "Wins", "Podiums", "First on the grid", "Best", "Avg finish"], P.record.map(r => [name(r.code), r.races, r.wins || "–", r.podiums || "–", r.poles || "–", r.best ? `P${r.best}` : "–", r.avg])) });
  if (!P.last) card(grid, { title: "New circuit", html: `<p class="sub">${t("There are no past races here: only the form of the season counts.")}</p>` });

  await circuitCards(grid, year, event.round);
  if (id !== visit) return;

  if (P.pending) {
    const el = document.createElement("p");
    el.className = "note"; el.textContent = t("Some data are still being analysed: the page updates by itself.");
    main.append(el);
    await wait(15000);
    if (id === visit) route();
  }
}

route();   // the start: here, in the last file of the site, so that nothing waits for the outside widget
