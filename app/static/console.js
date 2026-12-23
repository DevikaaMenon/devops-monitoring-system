/* orders/console: plain JavaScript, no build step, no external requests. */
(() => {
  "use strict";

  // ============================================================ helpers
  const $ = (id) => document.getElementById(id);
  const cssVar = (n) => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
  const NS = "http://www.w3.org/2000/svg";

  function h(tag, attrs = {}, ...kids) {
    const n = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (v == null || v === false) continue;
      if (k === "class") n.className = v;
      else if (k === "style") n.style.cssText = v;
      else if (k.startsWith("on")) n.addEventListener(k.slice(2), v);
      else n.setAttribute(k, v === true ? "" : v);
    }
    for (const kid of kids.flat()) if (kid != null && kid !== false) n.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
    return n;
  }
  function svgEl(tag, attrs = {}) {
    const n = document.createElementNS(NS, tag);
    for (const k in attrs) n.setAttribute(k, attrs[k]);
    return n;
  }
  function icon(paths, cls) {
    const s = svgEl("svg", { viewBox: "0 0 24 24", "aria-hidden": "true" });
    if (cls) s.setAttribute("class", cls);
    s.innerHTML = paths;     // static, trusted markup from ICONS below
    return s;
  }
  const ICONS = {
    book: '<path d="M5 4.5A1.5 1.5 0 0 1 6.5 3H19v15H6.5A1.5 1.5 0 0 0 5 19.5z"/><path d="M5 19.5A1.5 1.5 0 0 0 6.5 21H19v-3"/><path d="M9 7h6"/>',
    laptop: '<rect x="4.5" y="5" width="15" height="10" rx="1.6"/><path d="M2.5 19h19"/>',
    phone: '<rect x="7" y="2.5" width="10" height="19" rx="2.6"/><path d="M11 18.5h2"/>',
    headphones: '<path d="M4 15v-3a8 8 0 0 1 16 0v3"/><rect x="3" y="14" width="4.5" height="6.5" rx="1.6"/><rect x="16.5" y="14" width="4.5" height="6.5" rx="1.6"/>',
    keyboard: '<rect x="2.5" y="6" width="19" height="12" rx="2.2"/><path d="M6.5 10h.01M10 10h.01M14 10h.01M17.5 10h.01M7.5 14h9"/>',
    check: '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
    warn: '<path d="M12 4 2.8 19.5h18.4z"/><path d="M12 10v4M12 17h.01"/>',
    cross: '<path d="M6 6l12 12M18 6 6 18"/>',
    info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/>',
    trash: '<path d="M4 7h16M9.5 7V4.5h5V7M6.5 7l1 13h9l1-13"/>',
  };
  const PRODUCTS = ["book", "laptop", "phone", "headphones", "keyboard"];

  async function api(path, opts = {}) {
    const res = await fetch(path, {
      cache: "no-store", ...opts,
      headers: { Accept: "application/json", ...(opts.body ? { "Content-Type": "application/json" } : {}) },
    });
    let body = null;
    try { body = await res.json(); } catch { /* empty */ }
    return { ok: res.ok, status: res.status, body: body || {} };
  }
  const post = (path, payload) => api(path, { method: "POST", body: JSON.stringify(payload || {}) });

  const fmt = (v, d = 2) => v == null || Number.isNaN(v) ? "–" : Math.abs(v) >= 100 ? v.toFixed(0) : Math.abs(v) >= 10 ? v.toFixed(1) : v.toFixed(d);
  const pct = (v, d) => v == null ? "–" : (v * 100).toFixed(d ?? (v * 100 < 10 ? 2 : 1));
  const bytes = (b) => b == null ? "–" : b >= 1 << 30 ? `${(b / (1 << 30)).toFixed(1)} GiB` : b >= 1 << 20 ? `${(b / (1 << 20)).toFixed(0)} MiB` : `${(b / 1024).toFixed(0)} KiB`;
  const clock = (t) => new Date(t).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
  const hm = (t) => new Date(t * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  const dur = (s) => s == null ? "–" : s < 60 ? `${s}s` : s < 3600 ? `${Math.floor(s / 60)}m` : s < 86400 ? `${Math.floor(s / 3600)}h ${Math.floor(s % 3600 / 60)}m` : `${Math.floor(s / 86400)}d`;
  const ago = (t) => t == null ? "" : `${dur(Math.max(0, Math.round(Date.now() / 1000 - t)))} ago`;
  const short = (p) => (p || "").split("-").pop();   // orders-api-58bc74f844-qpn72 -> qpn72

  function status(level, text) {
    const ic = level === "good" ? ICONS.check : level === "warning" ? ICONS.warn : ICONS.cross;
    return h("span", { class: `status ${level}` }, icon(ic), text);
  }
  function toast(msg) {
    const t = $("toast"); t.textContent = msg; t.classList.add("show");
    clearTimeout(toast.t); toast.t = setTimeout(() => t.classList.remove("show"), 3800);
  }
  function log(msg) {
    const box = $("log");
    if (!box.dataset.used) { box.textContent = ""; box.dataset.used = "1"; }
    box.prepend(h("div", {}, h("span", { class: "t" }, clock(Date.now())), h("span", {}, msg)));
  }
  // A destructive button asks once more: the first click arms it for 3 s.
  function armed(btn, run) {
    btn.addEventListener("click", async () => {
      if (!btn.dataset.armed) {
        btn.dataset.armed = "1"; btn.dataset.label = btn.textContent;
        btn.textContent = "Confirm"; btn.classList.add("confirm");
        btn.disarm = setTimeout(() => disarm(btn), 3000);
        return;
      }
      disarm(btn); btn.disabled = true;
      try { await run(); } finally { btn.disabled = false; }
    });
  }
  function disarm(btn) {
    clearTimeout(btn.disarm); delete btn.dataset.armed;
    if (btn.dataset.label) btn.textContent = btn.dataset.label;
    btn.classList.remove("confirm");
  }

  // ============================================================ state
  const S = { view: "overview", minutes: 15, insights: null, cluster: null, stats: null, lastOrderId: 0 };

  // Pod colours follow the pod: first come, first served, in the palette's fixed order.
  const slots = new Map();
  function podColor(pod) {
    if (!slots.has(pod)) slots.set(pod, slots.size);
    const i = slots.get(pod);
    return i < 8 ? cssVar(`--s${i + 1}`) : cssVar("--ink-3");
  }

  // ============================================================ routing
  const VIEWS = {
    overview: ["Overview", "Golden signals for orders-api, straight from Prometheus."],
    cluster: ["Cluster", "Deployments, pods and events in the demo-app namespace."],
    orders: ["Orders", "The store itself. Orders are kept in Redis and shared by every replica."],
    chaos: ["Chaos", "Break things on purpose and watch the platform respond."],
  };
  function route() {
    const v = (location.hash.match(/^#\/(\w+)/) || [])[1];
    S.view = VIEWS[v] ? v : "overview";
    document.querySelectorAll(".view").forEach((s) => { s.hidden = s.dataset.view !== S.view; });
    document.querySelectorAll(".nav a").forEach((a) => a.toggleAttribute("aria-current", a.dataset.view === S.view));
    document.querySelectorAll(".nav a[aria-current]").forEach((a) => a.setAttribute("aria-current", "page"));
    $("view-title").textContent = VIEWS[S.view][0];
    $("view-sub").textContent = VIEWS[S.view][1];
    document.title = `${VIEWS[S.view][0]} · orders console`;
    refreshNow();
  }
  window.addEventListener("hashchange", route);

  const host = location.hostname, proto = location.protocol;
  $("l-grafana").href = `${proto}//${host}:30030/d/app-overview`;
  $("l-prom").href = `${proto}//${host}:30090/targets`;
  $("l-alerts").href = `${proto}//${host}:30090/alerts`;

  // ============================================================ charts
  const tip = $("tooltip");
  function niceScale(v) {
    if (!(v > 0)) return { max: 1, step: 0.25 };
    const raw = v / 4, p = Math.pow(10, Math.floor(Math.log10(raw)));
    const step = [1, 2, 2.5, 5, 10].map((m) => m * p).find((x) => x >= raw);
    return { max: step * Math.max(2, Math.ceil(v / step - 1e-9)), step };
  }
  function lineChart(el, series, o) {
    el.textContent = "";
    const pts = series.flatMap((s) => s.points);
    if (!pts.length) { el.append(h("div", { class: "empty" }, o.empty || "Waiting for data")); return; }
    const W = el.clientWidth, H = el.clientHeight;
    const m = { l: 40, r: o.endLabels ? 62 : 8, t: 8, b: 20 };
    const t0 = Math.min(...pts.map((p) => p[0])), t1 = Math.max(...pts.map((p) => p[0]));
    const { max: ymax, step } = niceScale(Math.max(o.minMax || 0, ...pts.map((p) => p[1])) * 1.05);
    const x = (t) => m.l + (t1 === t0 ? 0 : (t - t0) / (t1 - t0)) * (W - m.l - m.r);
    const y = (v) => m.t + (1 - v / ymax) * (H - m.t - m.b);
    const svg = svgEl("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": o.label });
    const defs = svgEl("defs"); svg.append(defs);
    const ax = svgEl("g", { class: "axis" });
    for (let i = 0; i <= Math.round(ymax / step); i++) {
      const v = step * i;
      ax.append(svgEl("line", { class: "gridline", x1: m.l, x2: W - m.r, y1: y(v), y2: y(v) }));
      const tx = svgEl("text", { x: m.l - 8, y: y(v) + 3.5, "text-anchor": "end" }); tx.textContent = o.fmtAxis(v); ax.append(tx);
    }
    const nT = Math.max(2, Math.min(6, Math.floor((W - m.l - m.r) / 95)));
    for (let i = 0; i <= nT; i++) {
      const t = t0 + ((t1 - t0) / nT) * i;
      const tx = svgEl("text", { x: x(t), y: H - 3, "text-anchor": i === 0 ? "start" : i === nT ? "end" : "middle" });
      tx.textContent = hm(t); ax.append(tx);
    }
    svg.append(ax);
    if (o.threshold != null && o.threshold <= ymax) {
      svg.append(svgEl("line", { class: "threshold", x1: m.l, x2: W - m.r, y1: y(o.threshold), y2: y(o.threshold) }));
      const tl = svgEl("text", { class: "threshold-label", x: W - m.r, y: y(o.threshold) - 5, "text-anchor": "end" });
      tl.textContent = o.thresholdLabel; svg.append(tl);
    }
    const labels = [];
    series.forEach((s, si) => {
      if (!s.points.length) return;
      const d = s.points.map((p, i) => `${i ? "L" : "M"}${x(p[0]).toFixed(1)},${y(p[1]).toFixed(1)}`).join("");
      if (o.area && !s.muted) {
        const gid = `g${Math.random().toString(36).slice(2, 8)}${si}`;
        const lg = svgEl("linearGradient", { id: gid, x1: 0, y1: 0, x2: 0, y2: 1 });
        lg.append(svgEl("stop", { offset: "0", "stop-color": s.color, "stop-opacity": .32 }), svgEl("stop", { offset: "1", "stop-color": s.color, "stop-opacity": 0 }));
        defs.append(lg);
        svg.append(svgEl("path", { d: `${d}L${x(s.points.at(-1)[0])},${y(0)}L${x(s.points[0][0])},${y(0)}Z`, fill: `url(#${gid})` }));
      }
      svg.append(svgEl("path", { d, fill: "none", stroke: s.color, "stroke-width": s.muted ? 1.4 : 2, "stroke-opacity": s.muted ? .4 : 1, "stroke-linejoin": "round", "stroke-linecap": "round" }));
      if (o.endLabels && !s.muted) labels.push({ y: y(s.points.at(-1)[1]), name: s.name });
    });
    labels.sort((a, b) => a.y - b.y);
    for (let i = 1; i < labels.length; i++) if (labels[i].y - labels[i - 1].y < 13) labels[i].y = labels[i - 1].y + 13;
    for (const l of labels) { const t = svgEl("text", { class: "end-label", x: W - m.r + 8, y: l.y + 4 }); t.textContent = l.name; svg.append(t); }

    // hover: crosshair + tooltip
    const cross = svgEl("line", { class: "crosshair", y1: m.t, y2: H - m.b, visibility: "hidden" });
    const dots = series.map((s) => svgEl("circle", { r: 4, fill: s.color, stroke: "#0c0f19", "stroke-width": 2, visibility: "hidden" }));
    const hit = svgEl("rect", { x: m.l, y: 0, width: Math.max(0, W - m.l - m.r), height: H, fill: "transparent" });
    svg.append(cross, ...dots, hit);
    const times = [...new Set(pts.map((p) => p[0]))].sort((a, b) => a - b);
    hit.addEventListener("pointermove", (ev) => {
      const px = ev.clientX - svg.getBoundingClientRect().left;
      let best = times[0];
      for (const t of times) if (Math.abs(x(t) - px) < Math.abs(x(best) - px)) best = t;
      cross.setAttribute("x1", x(best)); cross.setAttribute("x2", x(best)); cross.setAttribute("visibility", "visible");
      tip.textContent = "";
      tip.append(h("div", { class: "t" }, new Date(best * 1000).toLocaleTimeString()));
      series.forEach((s, i) => {
        const p = s.points.find((q) => q[0] === best);
        if (!p) { dots[i].setAttribute("visibility", "hidden"); return; }
        dots[i].setAttribute("cx", x(p[0])); dots[i].setAttribute("cy", y(p[1])); dots[i].setAttribute("visibility", "visible");
        tip.append(h("div", { class: "r" }, h("span", {}, h("i", { class: "sw", style: `background:${s.color}` }), s.name), h("b", {}, o.fmtValue(p[1]))));
      });
      tip.style.display = "block";
      const r = el.getBoundingClientRect();
      let left = r.left + scrollX + x(best) + 14;
      if (left + tip.offsetWidth > scrollX + document.documentElement.clientWidth - 8) left -= tip.offsetWidth + 28;
      tip.style.left = `${left}px`; tip.style.top = `${r.top + scrollY + 6}px`;
    });
    hit.addEventListener("pointerleave", () => { tip.style.display = "none"; cross.setAttribute("visibility", "hidden"); dots.forEach((d) => d.setAttribute("visibility", "hidden")); });
    el.append(svg);
  }

  // ============================================================ data: insights
  async function loadInsights() {
    let r;
    try { r = await api(`/api/insights?minutes=${S.minutes}`); } catch { r = { body: { available: false, reason: "console can't reach the app" } }; }
    S.insights = r.body;
    const b = S.insights;
    $("banner").hidden = !!b.available;
    if (!b.available) $("banner").textContent = `Live metrics unavailable: ${b.reason || "unknown"}. Everything else still works.`;
    renderOverview();
    renderPods();
  }

  function setBig(id, text, unit) {
    const n = $(id); n.textContent = text;
    if (unit) n.append(h("small", {}, unit));
  }
  function setFoot(id, node) { const n = $(id); n.textContent = ""; n.append(node); }

  function series(key) { const b = S.insights; return b && b.available && b.series[key] && b.series[key][0] ? b.series[key][0].points : []; }

  function renderOverview() {
    const b = S.insights;
    const empty = b && !b.available ? "Prometheus not reachable" : "Waiting for data";
    if (b && b.available) {
      const n = b.now;
      setBig("k-rps", fmt(n.request_rate), "req/s");
      setBig("k-err", pct(n.error_ratio, 1), "%");
      const er = n.error_ratio ?? 0;
      setFoot("k-err-f", er >= .05 ? status("critical", "alert threshold") : er >= .01 ? status("warning", "elevated") : status("good", "healthy"));
      const p95 = series("latency_p95").at(-1)?.[1] ?? n.latency_p95;
      setBig("k-p95", p95 == null ? "–" : (p95 * 1000).toFixed(0), "ms");
      // SLO: 99 % availability; the budget is the 1 % of requests allowed to fail
      if (n.availability_1h == null) { setBig("k-slo", "–"); }
      else {
        setBig("k-slo", pct(n.availability_1h, 2), "%");
        const left = Math.max(0, Math.min(1, 1 - (1 - n.availability_1h) / 0.01));
        const fill = $("k-budget-fill");
        fill.style.width = `${(left * 100).toFixed(1)}%`;
        fill.style.background = left > .5 ? cssVar("--good") : left > .2 ? cssVar("--warning") : cssVar("--critical");
        $("k-budget").textContent = `${(left * 100).toFixed(0)}% of error budget left · SLO 99 %`;
      }
      const av = n.replicas_available ?? 0, want = n.replicas_desired ?? 0;
      setBig("k-rep", `${fmt(av, 0)}`, `/ ${fmt(want, 0)}`);
      setFoot("k-rep-f", want && av >= want ? status("good", "all available") : status("warning", "degraded"));
      if (n.db_up == null) { setBig("k-db", "–"); }
      else if (n.db_up >= 1) {
        setBig("k-db", n.db_latency_p95 == null ? "up" : (n.db_latency_p95 * 1000).toFixed(1), n.db_latency_p95 == null ? null : "ms p95");
        setFoot("k-db-f", h("span", {}, h("span", { class: "dot good", style: "margin-right:6px" }), `${fmt(n.db_ops, 0)} ops/s · ${bytes(n.db_memory)}`));
      } else {
        setBig("k-db", "down");
        setFoot("k-db-f", status("critical", "orders failing"));
      }
      // alerts
      const box = $("alerts"); box.textContent = "";
      if (!b.alerts.length) box.append(h("div", { class: "ok-line" }, status("good", "Nothing pending or firing")));
      for (const a of b.alerts) {
        box.append(h("div", { class: `alert ${a.state}` }, status(a.state === "firing" ? "critical" : "warning", a.state === "firing" ? "Firing" : "Pending"),
          h("span", { class: "mono" }, a.name), h("span", { class: "sev" }, a.severity)));
      }
      const firing = b.alerts.filter((a) => a.state === "firing").length;
      $("nav-alerts").hidden = !firing; $("nav-alerts").textContent = firing;
    }
    if (S.view !== "overview") return;
    const c1 = cssVar("--s1");
    lineChart($("c-rps"), [{ name: "req/s", color: c1, points: series("request_rate") }],
      { label: "Requests per second", area: true, empty, fmtAxis: (v) => fmt(v, 1), fmtValue: (v) => `${fmt(v)} req/s` });
    lineChart($("c-lat"), [{ name: "p95", color: c1, points: series("latency_p95").map((p) => [p[0], p[1] * 1000]) }],
      { label: "Latency p95", area: true, empty, fmtAxis: (v) => `${+v.toFixed(1)}`, fmtValue: (v) => `${v.toFixed(1)} ms` });
    lineChart($("c-err"), [{ name: "5xx", color: c1, points: series("error_ratio") }],
      { label: "Error ratio", area: true, empty, minMax: .06, threshold: .05, thresholdLabel: "5 %", fmtAxis: (v) => `${+(v * 100).toFixed(1)}%`, fmtValue: (v) => `${pct(v)} %` });
    lineChart($("c-rep"), [{ name: "available", color: c1, points: series("replicas") }],
      { label: "Available replicas", area: true, empty, minMax: 2, fmtAxis: (v) => `${+v.toFixed(1)}`, fmtValue: (v) => `${v.toFixed(0)} pods` });

    const raw = (b && b.available ? b.series.pod_rate : []).filter((s) => s.labels.pod && s.points.length);
    const tLast = Math.max(0, ...raw.map((s) => s.points.at(-1)[0]));
    const pods = raw.map((s) => ({ full: s.labels.pod, name: short(s.labels.pod), points: s.points, muted: s.points.at(-1)[0] < tLast - 60 }))
      .sort((a, c) => (c.muted - a.muted) || a.full.localeCompare(c.full));
    pods.forEach((p) => { p.color = p.muted ? cssVar("--ink-3") : podColor(p.full); });
    lineChart($("c-pod"), pods, { label: "Requests per second by pod", endLabels: true, empty, fmtAxis: (v) => fmt(v, 1), fmtValue: (v) => `${fmt(v)} req/s` });
    const live = pods.filter((p) => !p.muted), gone = pods.filter((p) => p.muted);
    const lg = $("c-pod-legend"); lg.textContent = "";
    for (const p of live) lg.append(h("span", {}, h("i", { class: "sw", style: `background:${p.color}` }), p.full));
    if (gone.length) lg.append(h("span", {}, h("i", { class: "sw", style: `background:${cssVar("--ink-3")};opacity:.5` }), `replaced (${gone.length})`));
    const tb = $("c-pod-table"); tb.textContent = "";
    if (pods.length) {
      tb.append(h("table", { class: "tbl" },
        h("thead", {}, h("tr", {}, h("th", {}, "Pod"), h("th", { class: "num" }, "Latest req/s"), h("th", { class: "num" }, "Average"))),
        h("tbody", {}, [...live, ...gone].map((p) => h("tr", {},
          h("td", { class: "mono" }, p.muted ? `${p.full} (replaced)` : p.full),
          h("td", { class: "num" }, fmt(p.points.at(-1)[1])),
          h("td", { class: "num" }, fmt(p.points.reduce((a, q) => a + q[1], 0) / p.points.length)))))));
    }
  }

  // ============================================================ data: cluster
  async function loadCluster() {
    let r;
    try { r = await api("/api/cluster"); } catch { r = { body: { available: false } }; }
    S.cluster = r.body;
    const live = $("live");
    live.className = `live glass-soft ${r.body.available ? "on" : (S.insights && S.insights.available ? "on" : "off")}`;
    $("live-text").textContent = r.body.available || (S.insights && S.insights.available) ? "live" : "offline";
    if (r.body.available) {
      $("env-ns").textContent = r.body.namespace;
      $("nav-pods").textContent = r.body.pods.filter((p) => !p.terminating).length;
    }
    renderPods();
    renderChaosState();
  }
  const latest = (key) => {
    const out = new Map();
    for (const s of (S.insights && S.insights.available ? S.insights.series[key] || [] : [])) if (s.labels.pod && s.points.length) out.set(s.labels.pod, s.points.at(-1)[1]);
    return out;
  };
  function podLevel(p) {
    if (p.terminating) return ["warning", "Terminating"];
    if (p.reason) return ["critical", p.reason];
    if (p.phase === "Running" && p.ready) return ["good", "Ready"];
    if (p.phase === "Running") return ["warning", "Not ready"];
    if (p.phase === "Pending") return ["warning", "Pending"];
    return ["critical", p.phase];
  }
  function renderPods() {
    const c = S.cluster;
    // overview pod map
    const map = $("podmap"); map.textContent = "";
    if (!c || !c.available) { map.append(h("div", { class: "muted small" }, c && c.reason ? c.reason : "Cluster API not available")); }
    else {
      for (const app of ["orders-api", "loadgen", "redis"]) {
        const pods = c.pods.filter((p) => p.app === app);
        map.append(h("div", { class: "podgroup" }, h("span", { class: "gname mono" }, app),
          h("div", { class: "cells" }, pods.length ? pods.map((p) => {
            const [lvl, txt] = podLevel(p);
            return h("span", { class: "cell", title: `${p.name} · ${txt} · restarts ${p.restarts}` }, h("i", { class: `dot ${lvl}` }));
          }) : h("span", { class: "muted small" }, "0 pods"))));
      }
    }
    if (S.view !== "cluster") return;
    if (document.querySelector("#pods [data-armed]")) return;   // don't wipe a pending "Confirm"
    // deployments
    const deps = $("deps"); deps.textContent = "";
    const pods = $("pods"); pods.textContent = "";
    const events = $("events"); events.textContent = "";
    if (!c || !c.available) {
      deps.append(h("div", { class: "muted" }, "The cluster API is only available when the app runs inside Kubernetes."));
      return;
    }
    for (const d of c.deployments) {
      const lim = c.limits[d.name];
      const lvl = d.available >= d.desired ? "good" : d.available ? "warning" : "critical";
      deps.append(h("div", { class: "dep" },
        h("span", { class: "name" }, h("span", { class: `dot ${lvl}` }), d.name),
        h("span", { class: "img mono", title: d.image }, d.image),
        h("span", { class: "rep" }, h("b", {}, `${d.available}/${d.desired}`), " available"),
        lim ? stepper(d.desired, lim.min, lim.max, (n) => scale(d.name, n)) : h("span", { class: "muted small" }, "fixed")));
    }
    // pods
    const cpu = latest("pod_cpu"), mem = latest("pod_memory");
    const shown = c.pods.slice().sort((a, b) => a.app.localeCompare(b.app) || a.name.localeCompare(b.name));
    $("pods-sub").textContent = `${shown.length} pods · cpu and memory from cAdvisor`;
    for (const p of shown) {
      const [lvl, txt] = podLevel(p);
      const cores = cpu.get(p.name);
      const limit = p.app === "orders-api" ? 0.25 : p.app === "redis" ? 0.3 : 0.1;
      const del = h("button", { class: "btn sm danger", title: "Delete this pod" }, icon(ICONS.trash), "Delete");
      armed(del, () => deletePod(p.name));
      pods.append(h("div", { class: `pod ${lvl === "critical" ? "bad" : lvl === "warning" ? "warn" : ""}` },
        h("div", { class: "ph" }, h("div", { style: "min-width:0" }, h("div", { class: "pname", title: p.name }, p.name), h("div", { class: "app" }, `${p.app} · ${p.containers_ready}/${p.containers} containers`)), status(lvl, txt)),
        h("dl", {},
          h("div", {}, h("dt", {}, "CPU"), h("dd", {}, cores == null ? "–" : `${(cores * 1000).toFixed(0)}m`)),
          h("div", {}, h("dt", {}, "Memory"), h("dd", {}, bytes(mem.get(p.name)))),
          h("div", {}, h("dt", {}, "Restarts"), h("dd", {}, p.restarts)),
          h("div", {}, h("dt", {}, "Age"), h("dd", {}, dur(p.age_seconds)))),
        h("div", { class: "meter", title: "CPU use of the container limit" }, h("i", { style: `width:${cores == null ? 0 : Math.min(100, cores / limit * 100).toFixed(0)}%` })),
        h("div", { class: "foot" }, h("span", { class: "mono" }, p.ip || "no IP"), del)));
    }
    // events
    if (!c.events.length) events.append(h("div", { class: "muted small" }, "No events in the last hour."));
    for (const e of c.events) {
      events.append(h("div", { class: `ev ${e.type}` }, icon(e.type === "Warning" ? ICONS.warn : ICONS.info),
        h("div", { class: "what" }, h("div", {}, h("b", {}, e.reason), h("span", { class: "obj" }, e.object.replace(/^Pod\//, "")), e.count > 1 ? h("span", { class: "muted small" }, `  ×${e.count}`) : null),
          h("div", { class: "msg" }, e.message)),
        h("span", { class: "when" }, ago(e.time))));
    }
  }
  function stepper(value, min, max, onChange) {
    const out = h("output", {}, value);
    const dec = h("button", { "aria-label": "Fewer", disabled: value <= min }, "−");
    const inc = h("button", { "aria-label": "More", disabled: value >= max }, "+");
    const go = async (n) => { dec.disabled = inc.disabled = true; out.textContent = n; await onChange(n); };
    dec.onclick = () => go(value - 1); inc.onclick = () => go(value + 1);
    return h("div", { class: "stepper glass-soft" }, dec, out, inc);
  }
  async function scale(name, n) {
    const r = await post("/api/cluster/scale", { deployment: name, replicas: n }).catch(() => null);
    if (r && r.ok) { log(`Scaled ${name} to ${n}`); toast(`${name} → ${n} replica${n === 1 ? "" : "s"}`); }
    else toast(`Scaling failed: ${(r && r.body.error) || "no response"}`);
    await loadCluster();
  }
  async function deletePod(name) {
    const r = await post("/api/cluster/delete-pod", { pod: name }).catch(() => null);
    if (r && r.ok) { log(`Deleted pod ${name}`); toast(`Deleted ${short(name)}; the Deployment will replace it`); }
    else toast(`Delete failed: ${(r && r.body.error) || "no response"}`);
    await loadCluster();
  }

  // ============================================================ data: header stats
  async function loadStats() {
    try {
      const { body } = await api("/api/stats");
      S.stats = body;
      $("env-version").textContent = body.version;
      $("env-pod").textContent = short(body.pod);
      $("env-pod").title = body.pod;
      const db = $("env-db"); db.textContent = "";
      db.append(h("span", { class: `dot ${body.store.up ? "good" : "critical"}` }), `${body.store.backend} · ${body.store.up ? "up" : "down"}`);
      if (S.view === "orders") renderBars();
    } catch { /* next tick */ }
  }

  // ============================================================ orders
  let product = "book", qty = 1;
  const pgrid = $("products");
  for (const p of PRODUCTS) {
    pgrid.append(h("button", { class: "product", role: "radio", "aria-checked": String(p === product), "data-p": p,
      onclick: () => { product = p; pgrid.querySelectorAll(".product").forEach((b) => b.setAttribute("aria-checked", String(b.dataset.p === p))); } },
      icon(ICONS[p]), p));
  }
  const setQty = (v) => { qty = Math.max(1, Math.min(99, v)); $("q-val").textContent = qty; };
  $("q-dec").onclick = () => setQty(qty - 1);
  $("q-inc").onclick = () => setQty(qty + 1);
  $("order-result").textContent = "Pick a product and place an order.";

  $("order-btn").onclick = async () => {
    const btn = $("order-btn"); btn.disabled = true;
    const box = $("order-result");
    const r = await post("/api/orders", { product, quantity: qty }).catch((e) => ({ ok: false, status: 0, body: { error: e.message } }));
    if (r.ok) {
      box.className = "result ok"; box.textContent = "";
      box.append(status("good", `Order #${r.body.id}`), `  ${r.body.quantity} × ${r.body.product}, handled by `, h("span", { class: "mono" }, short(r.body.served_by)));
      log(`Order #${r.body.id}: ${r.body.quantity} × ${r.body.product} via ${short(r.body.served_by)}`);
    } else {
      box.className = "result err"; box.textContent = "";
      box.append(status("critical", `HTTP ${r.status || "error"}`), `  ${r.body.error || "request failed"}`);
      log(`Order failed: HTTP ${r.status} ${r.body.error || ""}`);
    }
    btn.disabled = false; loadOrders(); loadStats();
  };
  $("burst-btn").onclick = async () => {
    const btn = $("burst-btn"); btn.disabled = true;
    const res = await Promise.all(Array.from({ length: 20 }, () => post("/api/orders", {
      product: PRODUCTS[Math.floor(Math.random() * PRODUCTS.length)], quantity: 1 + Math.floor(Math.random() * 3),
    }).catch(() => ({ ok: false }))));
    const ok = res.filter((r) => r.ok), pods = new Set(ok.map((r) => r.body.served_by));
    const box = $("order-result"); box.className = ok.length === 20 ? "result ok" : "result err"; box.textContent = "";
    box.append(status(ok.length === 20 ? "good" : "critical", `${ok.length}/20 created`), `  across ${pods.size} pod${pods.size === 1 ? "" : "s"}`);
    log(`Burst: ${ok.length}/20 orders across ${pods.size} pods`);
    btn.disabled = false; loadOrders(); loadStats();
  };

  async function loadOrders() {
    if (S.view !== "orders") return;
    const r = await api("/api/orders?limit=40").catch(() => null);
    const tb = $("orders-body"); tb.textContent = "";
    if (!r || !r.ok) { tb.append(h("tr", {}, h("td", { colspan: 5 }, status("critical", r ? (r.body.error || `HTTP ${r.status}`) : "no response")))); return; }
    if (!r.body.orders.length) { tb.append(h("tr", {}, h("td", { colspan: 5, class: "muted" }, "No orders yet."))); return; }
    const prev = S.lastOrderId;
    for (const o of r.body.orders) {
      tb.append(h("tr", { class: prev && o.id > prev ? "fresh" : "" },
        h("td", { class: "num muted" }, o.id),
        h("td", {}, h("span", { class: "prod" }, icon(ICONS[o.product] || ICONS.info), o.product)),
        h("td", { class: "num" }, o.quantity),
        h("td", {}, h("span", { class: "mono", style: "display:inline-flex;align-items:center;gap:7px" }, h("i", { class: "sw", style: `background:${podColor(o.served_by)}` }), short(o.served_by))),
        h("td", { class: "num muted" }, o.created_at ? ago(o.created_at) : "")));
    }
    S.lastOrderId = r.body.orders[0].id;
  }
  function renderBars() {
    const s = S.stats; const box = $("bars"); box.textContent = "";
    if (!s || !s.units_by_product) { box.append(h("div", { class: "muted small" }, s && !s.store.up ? "Database unavailable" : "No data")); $("totals").textContent = ""; return; }
    const entries = Object.entries(s.units_by_product).sort((a, b) => b[1] - a[1]);
    const max = Math.max(1, ...entries.map((e) => e[1]));
    const total = entries.reduce((a, e) => a + e[1], 0);
    $("totals").textContent = `${s.orders.toLocaleString()} orders · ${total.toLocaleString()} units`;
    for (const [p, n] of entries) {
      box.append(h("div", { class: "bar", title: `${p}: ${n.toLocaleString()} units (${(n / (total || 1) * 100).toFixed(1)} %)` },
        h("span", { class: "n" }, icon(ICONS[p] || ICONS.info), p),
        h("div", { class: "track" }, h("i", { style: `width:${(n / max * 100).toFixed(1)}%` })),
        h("span", { class: "v" }, n.toLocaleString())));
    }
  }

  // ============================================================ load balancing sampler
  const lb = { counts: new Map(), recent: [], timer: null };
  function renderLb() {
    const box = $("lb"); box.textContent = "";
    const total = [...lb.counts.values()].reduce((a, b) => a + b, 0);
    if (!total) { box.append(h("div", { class: "muted small" }, "Not sampling.")); }
    for (const [pod, n] of [...lb.counts].sort((a, b) => a[0].localeCompare(b[0]))) {
      box.append(h("div", { class: "lbr", title: pod }, h("span", { class: "n" }, h("i", { class: "sw", style: `background:${podColor(pod)}` }), short(pod)),
        h("div", { class: "track" }, h("i", { style: `width:${(n / total * 100).toFixed(1)}%;background:${podColor(pod)}` })),
        h("span", { class: "v" }, `${n} · ${(n / total * 100).toFixed(0)}%`)));
    }
    const strip = $("lb-strip"); strip.textContent = "";
    for (const p of lb.recent) strip.append(h("i", { style: `background:${podColor(p)}`, title: p }));
  }
  $("lb-toggle").onclick = () => {
    const b = $("lb-toggle");
    if (lb.timer) { clearInterval(lb.timer); lb.timer = null; b.textContent = "Sample"; return; }
    const tick = async () => {
      const r = await api("/").catch(() => null);
      if (!r || !r.body.pod) return;
      lb.counts.set(r.body.pod, (lb.counts.get(r.body.pod) || 0) + 1);
      lb.recent.push(r.body.pod); if (lb.recent.length > 70) lb.recent.shift();
      renderLb();
    };
    lb.timer = setInterval(tick, 330); tick(); b.textContent = "Stop";
  };
  $("lb-reset").onclick = () => { lb.counts.clear(); lb.recent.length = 0; renderLb(); };
  renderLb();

  // ============================================================ chaos
  function readyAppPods() {
    const c = S.cluster;
    return c && c.available ? c.pods.filter((p) => p.app === "orders-api" && p.ready && !p.terminating) : [];
  }
  // Admin endpoints are per pod and reached through the Service, so repeat until each ready pod answered.
  async function toAllPods(path, payload) {
    const want = Math.max(1, readyAppPods().length || Math.round(S.insights?.now?.replicas_available || 1));
    const reached = new Set();
    for (let i = 0; i < 40 && reached.size < want; i++) {
      const r = await post(path, payload).catch(() => null);
      if (r && r.ok && r.body.pod) reached.add(r.body.pod);
    }
    return { reached, want };
  }
  function renderChaosState() {
    const c = S.cluster;
    const sel = $("kill-pod"); const keep = sel.value; sel.textContent = "";
    const order = { "orders-api": 0, redis: 1, loadgen: 2 };
    const pods = (c && c.available ? c.pods.filter((p) => !p.terminating) : [])
      .sort((a, b) => (order[a.app] ?? 9) - (order[b.app] ?? 9) || a.name.localeCompare(b.name));
    if (!pods.length) sel.append(h("option", { value: "" }, "no pods"));
    for (const p of pods) sel.append(h("option", { value: p.name }, `${p.app} · ${short(p.name)}`));
    if ([...sel.options].some((o) => o.value === keep)) sel.value = keep;
    const dep = (n) => c && c.available ? c.deployments.find((d) => d.name === n) : null;
    const redis = dep("redis"), lg = dep("loadgen");
    const dbs = $("db-state"); dbs.textContent = "";
    if (redis) dbs.append(redis.desired === 0 ? status("critical", "stopped") : redis.available ? status("good", "running") : status("warning", "starting"));
    $("lg-val").textContent = lg ? lg.desired : "–";
    $("lg-dec").disabled = !lg || lg.desired <= 0;
    $("lg-inc").disabled = !lg || lg.desired >= 3;
    $("lg-state").textContent = lg ? `${lg.available} running` : "";
  }

  armed($("kill-btn"), async () => {
    const name = $("kill-pod").value;
    if (name) await deletePod(name);
  });
  armed($("live-btn"), async () => {
    const r = await post("/admin/break-liveness").catch(() => null);
    if (r && r.ok) { log(`Liveness broken on ${r.body.pod}`); toast(`${short(r.body.pod)} will be restarted in about 15 s`); }
    else toast("Request failed");
  });
  $("unready-btn").onclick = async () => {
    const seconds = Number($("unready-sec").value);
    for (let i = 0; i < 4; i++) {
      const r = await post("/admin/toggle-ready", { seconds }).catch(() => null);
      if (!r || !r.ok) break;
      if (r.body.ready === false) { log(`${r.body.pod} unready for ${seconds}s`); toast(`${short(r.body.pod)} out of service for ${seconds} s`); return; }
    }
    toast("Could not make a pod unready");
  };
  $("err-range").oninput = (e) => { $("err-out").textContent = `${e.target.value} %`; };
  $("err-apply").onclick = async () => {
    const rate = Number($("err-range").value) / 100;
    $("err-apply").disabled = true;
    const { reached, want } = await toAllPods("/admin/error-rate", { rate });
    $("err-apply").disabled = false;
    const msg = `Error rate ${(rate * 100).toFixed(0)} % on ${reached.size}/${want} pods`;
    log(`${msg}: ${[...reached].map(short).join(", ")}`); toast(msg);
  };
  $("err-heal").onclick = async () => {
    $("err-heal").disabled = true;
    const { reached, want } = await toAllPods("/admin/error-rate", { rate: 0 });
    $("err-heal").disabled = false;
    log(`Healed ${reached.size}/${want} pods`); toast(`Error rate 0 on ${reached.size}/${want} pods`);
  };
  armed($("db-stop"), () => scale("redis", 0));
  $("db-start").onclick = () => scale("redis", 1);
  $("lg-dec").onclick = () => { const d = S.cluster.deployments.find((x) => x.name === "loadgen"); scale("loadgen", d.desired - 1); };
  $("lg-inc").onclick = () => { const d = S.cluster.deployments.find((x) => x.name === "loadgen"); scale("loadgen", d.desired + 1); };
  $("log").append(h("div", {}, h("span", { class: "t" }, "—"), h("span", { class: "muted" }, "Nothing yet.")));

  // ============================================================ loop
  document.querySelectorAll(".seg button").forEach((b) => b.addEventListener("click", () => {
    S.minutes = Number(b.dataset.min);
    document.querySelectorAll(".seg button").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
    loadInsights();
  }));
  let rt;
  window.addEventListener("resize", () => { clearTimeout(rt); rt = setTimeout(renderOverview, 120); });

  function refreshNow() { loadStats(); loadInsights(); loadCluster(); loadOrders(); }
  route();
  setInterval(() => { if (!document.hidden) { loadInsights(); loadStats(); loadOrders(); } }, 5000);
  setInterval(() => { if (!document.hidden) loadCluster(); }, 3000);
})();
