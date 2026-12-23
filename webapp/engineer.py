"""The race engineer: turns the numbers into remarks.

Every remark is computed from the data and carries the figures that support it. Differences
smaller than the resolution of the public telemetry (4-5 samples per second) are not mentioned.

The page is translated in the browser, so a text is sent as a template with its values:
{"k": "{a} gains {s}s", "p": {"a": "VER", "s": "0.120"}}. A value can be a template too, and a
list of templates is joined. The templates are the keys of static/i18n.js."""
import statistics

BRAKE_NOISE = 20    # m: at 300 km/h the car covers about 20 m between two samples
SPEED_NOISE = 4     # km/h
GAIN_NOISE = 0.04   # s: precision of the gap along the lap
ENERGY_NOISE = 0.6  # MJ: the battery use is an estimate


def lap_str(s):
    return f"{int(s // 60)}:{s % 60:06.3f}"


def T(template, **values):
    return {"k": template, "p": values} if values else template


def joined(parts, sep=", "):
    return {"join": parts, "sep": sep}


def remark(icon, title, text, **link):
    return {"icon": icon, "title": title, "text": text, **link}


def names(summary):
    return {d["code"]: d for d in summary["drivers"]}


def race(summary):
    out, drivers, pace = [], summary["drivers"], summary["pace"]
    who = names(summary)
    classified = [d for d in drivers if d["cls"].isdigit()]

    if pace and drivers:
        best, winner = pace[0], drivers[0]
        median = lap_str(best["box"][2])
        mine = next((p for p in pace if p["code"] == winner["code"]), None)
        if best["code"] == winner["code"] and len(pace) > 1:
            text = T("{name} won and also had the best race pace: median {time}, {gap}s a lap quicker than {other}.",
                     name=winner["name"], time=median, gap=f"{pace[1]['box'][2] - best['box'][2]:.3f}",
                     other=pace[1]["code"])
        elif mine and mine is not best:
            text = T("{best} had the best median pace ({time}), but {name} won while being {gap}s a lap slower.",
                     best=who[best["code"]]["name"], time=median, name=winner["name"],
                     gap=f"{mine['box'][2] - best['box'][2]:.3f}")
        else:
            text = T("{best} had the best median pace ({time}).", best=who[best["code"]]["name"], time=median)
        out.append(remark("🏁", "Who was really the fastest", text, tab="pace"))

    # pace position compared with the result
    rank = {p["code"]: i + 1 for i, p in enumerate(pace)}
    gaps = [(d["pos"] - rank[d["code"]], d) for d in classified if d["code"] in rank and d["pos"]]
    if gaps:
        worst = max(gaps, key=lambda g: g[0])
        if worst[0] >= 3:
            d = worst[1]
            out.append(remark("🎯", "Result below the pace",
                              T("{name} was P{pace} for pace but finished P{pos}.", name=d["name"],
                                pace=rank[d["code"]], pos=int(d["pos"])), tab="story"))

    movers = [(d["grid"] - d["pos"], d) for d in classified if d["grid"] and d["pos"]]
    if movers:
        gain, d = max(movers, key=lambda m: m[0])
        if gain >= 2:
            out.append(remark("🚀", "Best recovery",
                              T("{name} gained {n} places: from P{grid} to P{pos}.", name=d["name"], n=int(gain),
                                grid=int(d["grid"]), pos=int(d["pos"])), tab="story"))

    deg = [d for d in summary["degradation"] if d["slope"] is not None]
    if deg:
        text = [joined([T("{tyre} {slope}s per lap ({n} stints)", tyre=d["c"].title(), slope=f"{d['slope']:+.3f}",
                          n=d["stints"]) for d in deg], "; "), ". "]
        if any(d["slope"] < 0 for d in deg):
            text += ["Negative: the track improved more than the tyres wore out.", " "]
        text.append(T("Fuel effect removed assuming {fuel}s per lap.", fuel=summary["meta"]["fuel"]))
        out.append(remark("🛞", "Tyre degradation", text, tab="strategy"))

    pits = [p for p in summary.get("pits", []) if p["lane"]]
    if len(pits) >= 5:
        best = min(pits, key=lambda p: p["lane"])
        median = statistics.median(p["lane"] for p in pits)
        out.append(remark("🔧", "Quickest pit stop",
                          T("{name} on lap {lap}: {lane}s in the pit lane, {gap}s better than the median.",
                            name=who[best["code"]]["name"], lap=best["lap"], lane=f"{best['lane']:.1f}",
                            gap=f"{median - best['lane']:.1f}"), tab="strategy"))

    steady = [p for p in pace if p["n"] >= 20]
    if steady:
        s = min(steady, key=lambda p: p["box"][3] - p["box"][1])
        out.append(remark("📏", "Most consistent",
                          T("{name}: half of the clean laps within {gap}s.", name=who[s["code"]]["name"],
                            gap=f"{s['box'][3] - s['box'][1]:.3f}"), tab="pace"))

    neutral = summary.get("neutral", [])
    if neutral:
        label = {"SC": "Safety car", "VSC": "Virtual safety car", "RED": "Red flag"}
        out.append(remark("🚨", "Neutralisations", joined(
            [T("{what}: lap {lap}", what=label[p["kind"]],
               lap=p["from"] if p["from"] == p["to"] else f"{p['from']}-{p['to']}") for p in neutral]), tab="story"))
    energy(out, summary)
    return out


def energy(out, summary):
    """Speed lost at full throttle: measured, not estimated."""
    rows = sorted((summary.get("energy") or {}).get("rows", []), key=lambda r: r["clip"])
    if len(rows) >= 6 and rows[-1]["clip"] - rows[0]["clip"] >= 1:
        out.append(remark("🔋", "Battery on the straights",
                          T("At full throttle {more} loses speed for {a}s a lap, {less} only for {b}s: "
                            "the battery is empty or recharging.", more=rows[-1]["code"], a=f"{rows[-1]['clip']:.1f}",
                            less=rows[0]["code"], b=f"{rows[0]['clip']:.1f}"), tab="energy"))


def timed(summary):
    out, ranking, who = [], summary["ranking"], names(summary)
    if not ranking:
        return out
    quali = summary["meta"]["code"] in ("Q", "SQ")
    # in qualifying the result counts, not the fastest lap of the session
    first = ranking[0]
    if quali:
        pole = summary["drivers"][0]
        first = next((r for r in ranking if r["code"] == pole["code"]), first)
        out.append(remark("⚡", "Pole position", T("{name} with a best lap of {time}.", name=pole["name"],
                                                  time=lap_str(first["best"])), tab="laps"))
    elif len(ranking) > 1:
        out.append(remark("⚡", "Fastest lap",
                          T("{name} {time}, {gap}s ahead of {other}.", name=who[first["code"]]["name"],
                            time=lap_str(first["best"]), gap=f"{ranking[1]['best'] - first['best']:.3f}",
                            other=ranking[1]["code"]), tab="laps"))

    front = [r for r in ranking[:10] if r["ideal"]]
    if front:
        ideal = min(ranking, key=lambda r: r["ideal"] or 1e9)
        if ideal["code"] != ranking[0]["code"]:
            out.append(remark("🧩", "The hidden fastest lap",
                              T("Adding up the best sectors, {name} would have been the fastest with {time}.",
                                name=who[ideal["code"]]["name"], time=lap_str(ideal["ideal"])), tab="laps"))
        lost = max(front, key=lambda r: r["best"] - r["ideal"])
        if lost["best"] - lost["ideal"] >= 0.05 and lost is not ideal:
            out.append(remark("💸", "Time left on the table",
                              T("{name} never put the best sectors together: {gap}s lost.",
                                name=who[lost["code"]]["name"], gap=f"{lost['best'] - lost['ideal']:.3f}"), tab="laps"))

    teams = {}
    for r in ranking:
        teams.setdefault(who[r["code"]]["team"], []).append(r)
    pairs = [(rs[1]["best"] - rs[0]["best"], rs) for rs in teams.values() if len(rs) == 2]
    if pairs:
        for title, icon, pick in (("Closest team-mates", "🤝", min), ("Biggest team-mate gap", "📐", max)):
            gap, rs = pick(pairs, key=lambda p: p[0])
            out.append(remark(icon, title, T("{team}: {a} ahead of {b} by {gap}s.", team=who[rs[0]["code"]]["team"],
                                             a=rs[0]["code"], b=rs[1]["code"], gap=f"{gap:.3f}"),
                              a=rs[0]["code"], b=rs[1]["code"], tab="duel"))

    speeds = [r for r in ranking if r["speed"]]
    if speeds:
        top = max(speeds, key=lambda r: r["speed"])
        out.append(remark("💨", "Top speed",
                          T("{name}: {speed} km/h, with the lap time that is P{pos}.", name=who[top["code"]]["name"],
                            speed=f"{top['speed']:.0f}", pos=ranking.index(top) + 1), tab="laps"))
    # in practice a negative trend only says that the drivers were not pushing
    deg = [d for d in summary["degradation"] if d["slope"] > 0] if not quali else []
    if deg:
        out.append(remark("🛞", "Long runs", ["Lap time trend with tyre age, fuel not removed:", " ", joined(
            [T("{tyre} {slope}s per lap", tyre=d["c"].title(), slope=f"{d['slope']:+.3f}") for d in deg], "; ")],
                          tab="laps"))
    energy(out, summary)
    return out


def duel(a, b, comparison):
    """Where and why one lap is faster than the other."""
    delta = comparison["delta"][-1]
    out = []
    if abs(delta) < 0.0005:
        out.append(remark("⏱️", "Same lap time", T("{a} and {b} set the same time.", a=a, b=b)))
        fast, slow, sign = a, b, 1
    else:
        fast, slow, sign = (a, b, 1) if delta > 0 else (b, a, -1)
        out.append(remark("⏱️", T("{a} is faster by {gap}s", a=fast, gap=f"{abs(delta):.3f}"),
                          "The remarks below say where the time comes from. Click one to zoom in."))
    fk, sk = ("a", "b") if sign == 1 else ("b", "a")

    corners = [dict(c, g=sign * c["gain"]) for c in comparison["corners"] if c["gain"] is not None]
    for c in sorted(corners, key=lambda c: -c["g"])[:3]:
        if c["g"] >= GAIN_NOISE:
            out.append(remark("🟢", T("{turn}: {a} gains {gap}s", turn=turn(c), a=fast, gap=f"{c['g']:.3f}"),
                              explain(c, fk, sk), zoom=[c["from"], c["to"]]))
    for c in sorted(corners, key=lambda c: c["g"])[:2]:
        if c["g"] <= -GAIN_NOISE:
            out.append(remark("🔴", T("{turn}: {a} recovers {gap}s", turn=turn(c), a=slow, gap=f"{-c['g']:.3f}"),
                              explain(c, sk, fk), zoom=[c["from"], c["to"]]))

    f, s = comparison[fk]["stats"], comparison[sk]["stats"]
    traits = []
    for key, noise, template in (
            ("top", SPEED_NOISE, "{a} reaches the higher top speed ({x} against {y} km/h)."),
            ("full", 1.5, "{a} spends more of the lap flat out ({x}% against {y}%)."),
            ("coast", 1.5, "{a} coasts more, without throttle or brake ({x}% against {y}%).")):
        if abs(f[key] - s[key]) >= noise:
            traits.append(T(template, a=fast if f[key] > s[key] else slow, x=f"{max(f[key], s[key]):.0f}",
                            y=f"{min(f[key], s[key]):.0f}"))
    if traits:
        out.append(remark("🧠", "Driving and set-up", joined(traits, " ")))

    ea, eb = comparison["a"].get("energy"), comparison["b"].get("energy")
    if ea and eb:
        parts = []
        if abs(ea["clip"] - eb["clip"]) >= 0.8:
            more, less = ((a, ea), (b, eb)) if ea["clip"] > eb["clip"] else ((b, eb), (a, ea))
            parts.append(T("{a} loses speed at full throttle for {x}s, {b} for {y}s.", a=more[0], b=less[0],
                           x=f"{more[1]['clip']:.1f}", y=f"{less[1]['clip']:.1f}"))
        if abs(ea["out"] - eb["out"]) >= ENERGY_NOISE:
            more, less = ((a, ea), (b, eb)) if ea["out"] > eb["out"] else ((b, eb), (a, ea))
            parts.append(T("{a} seems to use more battery: about {x} MJ against {y} (estimate).", a=more[0],
                           x=f"{more[1]['out']:.1f}", y=f"{less[1]['out']:.1f}"))
        if parts:
            out.append(remark("🔋", "Battery", joined(parts, " ")))
    return out


def turn(c):
    name = "Turn" if c["n"][0].isdigit() else "Section"
    return T(name + " {n}", n=c["n"])


def explain(c, w, l):
    """What driver `w` does better than driver `l` in a corner. The rest would not explain the gain."""
    win, lose, why = c[w], c[l], []
    if win["entry"] and lose["entry"] and win["entry"] - lose["entry"] >= SPEED_NOISE:
        why.append(T("arrives {n} km/h faster", n=f"{win['entry'] - lose['entry']:.0f}"))
    if win["brake"] and lose["brake"] and lose["brake"] - win["brake"] >= BRAKE_NOISE:
        why.append(T("brakes about {n} m later", n=f"{lose['brake'] - win['brake']:.0f}"))
    if win["min"] and lose["min"] and win["min"] - lose["min"] >= SPEED_NOISE:
        why.append(T("carries {n} km/h more at the slowest point ({x} against {y})",
                     n=f"{win['min'] - lose['min']:.0f}", x=f"{win['min']:.0f}", y=f"{lose['min']:.0f}"))
    if win["full"] is not None and lose["full"] is not None and lose["full"] - win["full"] >= BRAKE_NOISE:
        why.append(T("is back to full throttle about {n} m sooner", n=f"{lose['full'] - win['full']:.0f}"))
    if not why:
        return "No single cause stands out: the differences are small, spread along the whole section."
    return {"join": why, "sep": ", ", "cap": True, "end": "."}
