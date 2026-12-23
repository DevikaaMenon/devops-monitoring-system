#!/usr/bin/env python3
"""Give the Grafana dashboards the console's look.

Reads grafana/theme/glass.css and grafana/theme/header.html and, in every dashboard:
  - adds (or refreshes) a header panel at the top that carries the stylesheet,
  - colours series and thresholds with the console's palette.

Safe to run again: the result only changes when the theme or a dashboard changed.
    python3 scripts/grafana_theme.py          # rewrite the dashboards
    python3 scripts/grafana_theme.py --check  # exit 1 if they are out of date (CI)

Grafana must run with GF_PANELS_DISABLE_SANITIZE_HTML=true, or the <style> is stripped
and the dashboards simply keep Grafana's default look.
"""
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
DASHBOARDS = ROOT / "grafana" / "dashboards"
THEME = ROOT / "grafana" / "theme"
HEADER_ID = 900          # panel id reserved for the header
HEADER_H = 2

# Dark steps of the console's categorical palette, in its fixed order.
SERIES = ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef", "#eb6263"]
# Status colours as the console shows them on dark glass.
STATUS = {"green": "#3ddc5a", "orange": "#fbb315", "yellow": "#fbb315", "red": "#ff6b6b",
          "dark-red": "#ff6b6b", "semi-dark-red": "#ff6b6b", "blue": SERIES[0]}
PRODUCTS = ["book", "laptop", "phone", "headphones", "keyboard"]
JOBS = ["kubernetes-pods", "kube-state-metrics", "prometheus", "node-exporter", "kubernetes-cadvisor"]
# Pods are coloured by the app they belong to (their name prefix), so replicas share a colour.
APPS = ["orders-api", "loadgen", "redis", "prometheus", "grafana", "kube-state-metrics", "node-exporter"]
STATUS_CODES = {"200": SERIES[0], "201": SERIES[2], "400": SERIES[6], "404": SERIES[3],
                "500": SERIES[7], "503": SERIES[4]}


def header_panel(uid):
    css = (THEME / "glass.css").read_text()
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)          # drop comments
    css = re.sub(r"\s+", " ", css).strip()
    html = (THEME / "header.html").read_text()
    for name in ("app-overview", "k8s-workloads", "node-platform"):
        html = html.replace("{%s}" % name, "on" if name == uid else "")
    html = re.sub(r">\s+<", "><", html.strip())
    return {
        "id": HEADER_ID, "type": "text", "title": "", "transparent": True,
        "gridPos": {"x": 0, "y": 0, "w": 24, "h": HEADER_H},
        "options": {"mode": "html", "content": f"<style>{css}</style>{html}",
                    "code": {"language": "plaintext", "showLineNumbers": False, "showMiniMap": False}},
    }


def override(matcher, value, color):
    return {"matcher": {"id": matcher, "options": value},
            "properties": [{"id": "color", "value": {"mode": "fixed", "fixedColor": color}}]}


def colour_series(panel):
    """Fixed palette colours for series whose names are known in advance."""
    targets = [t for t in panel.get("targets", []) if not t.get("hide")]
    legends = [t.get("legendFormat") or "" for t in targets]
    fc = panel.setdefault("fieldConfig", {}).setdefault("defaults", {})
    ovr = [o for o in panel["fieldConfig"].get("overrides", []) if not o.get("_theme")]
    ours = []
    if legends == ["{{status}}"]:
        ours = [override("byRegexp", "^2..$", SERIES[0]), override("byRegexp", "^4..$", SERIES[6]),
                override("byRegexp", "^5..$", SERIES[7])]
        ours += [override("byName", code, c) for code, c in STATUS_CODES.items()]
    elif legends == ["{{job}}"] and panel["type"] == "timeseries":
        ours = [override("byName", j, SERIES[i]) for i, j in enumerate(JOBS)]
    elif legends == ["{{pod}}"] and panel["type"] == "timeseries":
        exprs = " ".join(t.get("expr", "") for t in targets)
        if "orders-api" in exprs or "http_" in exprs:
            # Only orders-api replicas: shades of one hue keep them apart without implying different apps.
            fc["color"] = {"mode": "shades", "fixedColor": SERIES[0]}
        else:
            ours = [override("byRegexp", "^%s-.*" % a, SERIES[i]) for i, a in enumerate(APPS)]
    elif legends == ["{{product}}"]:
        ours = [override("byName", p, SERIES[i]) for i, p in enumerate(PRODUCTS)]
    elif len(legends) > 1 and all("{{" not in lg for lg in legends) and panel["type"] == "timeseries":
        ours = [override("byName", lg, SERIES[i]) for i, lg in enumerate(legends) if lg]
    elif len(legends) == 1 and "{{" not in legends[0] and panel["type"] in ("timeseries",):
        fc["color"] = {"mode": "fixed", "fixedColor": SERIES[0]}
    elif len(legends) > 1 and all(lg.endswith((" desired", " available")) for lg in legends):
        ours = [override("byRegexp", ".* desired$", SERIES[1]), override("byRegexp", ".* available$", SERIES[0])]
    for o in ours:
        o["_theme"] = True
    panel["fieldConfig"]["overrides"] = ovr + ours


def restyle(panel):
    fc = panel.setdefault("fieldConfig", {}).setdefault("defaults", {})
    for step in fc.get("thresholds", {}).get("steps", []):
        if step.get("color") in STATUS:
            step["color"] = STATUS[step["color"]]
    if panel["type"] == "timeseries":
        custom = fc.setdefault("custom", {})
        custom["lineWidth"] = 2
        custom["gradientMode"] = "opacity"
        custom["fillOpacity"] = max(custom.get("fillOpacity") or 0, 18)
        custom.setdefault("showPoints", "never")
        custom["axisBorderShow"] = False
    if panel["type"] == "stat":
        # Coloured numbers rather than solid coloured tiles: quieter, like the console's tiles.
        opts = panel.setdefault("options", {})
        if opts.get("colorMode") == "background":
            opts["colorMode"] = "value"
        fc.setdefault("color", {"mode": "thresholds"})
        if not fc.get("thresholds", {}).get("steps"):
            fc["thresholds"] = {"mode": "absolute", "steps": [{"color": STATUS["green"], "value": None}]}
    if panel["type"] == "bargauge":
        # One flat colour per bar (its threshold) instead of a red-to-green rainbow.
        opts = panel.setdefault("options", {})
        opts["displayMode"] = "basic"
        opts["showUnfilled"] = True
    colour_series(panel)


def themed(dashboard):
    d = json.loads(json.dumps(dashboard))                 # work on a copy
    uid = d["uid"]
    panels = [p for p in d["panels"] if p.get("id") != HEADER_ID]
    if len(panels) == len(d["panels"]):                   # first run: make room at the top
        for p in panels:
            p["gridPos"]["y"] += HEADER_H
    for p in panels:
        restyle(p)
    d["panels"] = [header_panel(uid)] + panels
    d["graphTooltip"] = 1                                 # shared crosshair, like the console
    return d


def dump(d):
    return json.dumps(d, indent=2, ensure_ascii=True) + "\n"


def main():
    check = "--check" in sys.argv[1:]
    stale = []
    for path in sorted(DASHBOARDS.glob("*.json")):
        before = path.read_text()
        after = dump(themed(json.loads(before)))
        if after != before:
            stale.append(path.name)
            if not check:
                path.write_text(after)
    if check and stale:
        print("Out of date, run python3 scripts/grafana_theme.py:", ", ".join(stale))
        return 1
    print(("Up to date" if check else "Themed") + f": {len(list(DASHBOARDS.glob('*.json')))} dashboards"
          + ("" if check else f" ({len(stale)} changed)"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
