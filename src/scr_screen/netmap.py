"""Network map: an SVG drawing of the grid with every bus colored by its SCR flag.

Bus positions come from the network's own coordinates (pandapower ``bus.geo``)
when every in-service bus has them; otherwise an automatic layout is computed
from the network topology. The SVG uses the report's color variables, so it
follows light and dark mode, and every bus has a hover tooltip.
"""

from __future__ import annotations

import json
import math
from html import escape

MAX_MAP_BUSES = 400  # above this, a full map becomes unreadable
MAX_LABELS = 8  # label only the weakest flagged buses, to keep the map readable (every flagged bus pulses)

FLAG_CLASS = {"very weak": "vw", "weak": "wk", "none": "ok"}


def bus_label(net, bus: int) -> str:
    """Display label for a bus: its name if it has one, else its index."""
    name = net.bus.at[bus, "name"] if "name" in net.bus.columns else None
    if name is None or (isinstance(name, float) and math.isnan(name)) or str(name).strip() == "":
        return str(bus)
    return str(name)


def render_network_svg(net, results: dict[int, tuple[float, str]],
                       width: int = 900, height: int = 620,
                       scmva: dict[int, float] | None = None,
                       n1: dict[int, float] | None = None,
                       heat: bool = True) -> tuple[str | None, str]:
    """Draw the network.

    Args:
        net: pandapower network.
        results: {bus index: (SCR, flag)} for the buses that were screened.
        scmva: optional {bus index: SCMVA}. When given, each bus carries its SCMVA
            so the report's plant-size slider can recolor the map in the browser.
        n1: optional {bus index: worst single-outage SCMVA}, for the map's N-1 view.
        heat: draw heat-map shading (a blurred circle in each bus's flag color)
            under the network, so weak areas stand out like a contour plot.

    Returns:
        (svg or None, note). svg is None when the network is too large to map;
        the note explains how positions were obtained (or why there is no map).
    """
    buses = [int(b) for b in net.bus.index[net.bus["in_service"]]]
    if len(buses) > MAX_MAP_BUSES:
        return None, (f"Network map omitted: {len(buses)} buses exceeds the map limit "
                      f"of {MAX_MAP_BUSES}. See the results table.")

    edges = _edges(net, set(buses))
    pos, note = _positions(net, buses, edges)

    # Scale positions into the drawing area (higher y is drawn higher up).
    pad_x, pad_top, pad_bottom = 40, 30, 30
    xs = [p[0] for p in pos.values()]
    ys = [p[1] for p in pos.values()]
    span_x = (max(xs) - min(xs)) or 1.0
    span_y = (max(ys) - min(ys)) or 1.0
    scale = min((width - 2 * pad_x - 120) / span_x, (height - pad_top - pad_bottom) / span_y)
    off_x = (width - scale * span_x) / 2 - 40
    px = {b: (off_x + (x - min(xs)) * scale,
              pad_top + (max(ys) - y) * scale) for b, (x, y) in pos.items()}

    sources = _source_buses(net)
    scmva = scmva or {}
    n1 = n1 or {}
    out = [f"<svg class='netmap' viewBox='0 0 {width} {height}' role='img' "
           "xmlns='http://www.w3.org/2000/svg'>"
           "<title>Network map: buses colored by SCR flag</title>"]
    if heat:
        out.append(_heat_layer(buses, px, edges, results, scmva, n1))
    out.append("<g class='edges'>")

    # Staggered entrance animation: about one second in total, whatever the size.
    step_edge = min(18.0, 700.0 / max(len(edges), 1))
    for i, (a, b, kind) in enumerate(edges):
        (x1, y1), (x2, y2) = px[a], px[b]
        dash = " stroke-dasharray='5 4'" if kind == "trafo" else ""
        out.append(f"<line x1='{x1:.1f}' y1='{y1:.1f}' x2='{x2:.1f}' y2='{y2:.1f}' "
                   f"class='edge'{dash} style='animation-delay:{i * step_edge:.0f}ms'/>")
    out.append("</g><g class='buses'>")

    flagged = sorted((results[b][0], b) for b in buses
                     if b in results and results[b][1] in ("weak", "very weak"))
    highlight = {b for _, b in flagged[:MAX_LABELS]}
    labels = []
    step_bus = min(25.0, 900.0 / max(len(buses), 1))
    for i, b in enumerate(buses):
        x, y = px[b]
        label = escape(bus_label(net, b))
        src = b in sources
        if b in results:
            value, flag = results[b]
            cls = FLAG_CLASS[flag]
            tip = f"Bus {label}: SCR {value:.2f} ({flag})"
        else:
            value, flag, cls = None, None, "na"
            tip = f"Bus {label}: not screened"
        big = flag in ("weak", "very weak")
        delay = f"animation-delay:{300 + i * step_bus:.0f}ms"
        data = (f" data-bus='{b}' data-x='{x:.1f}' data-y='{y:.1f}' data-label='{label}'"
                f" data-src='{1 if src else 0}'")
        if b in scmva:
            data += f" data-scmva='{scmva[b]:.17g}'"
        if b in n1:
            data += f" data-n1='{n1[b]:.17g}'"
        halo = (f"<circle cx='{x:.1f}' cy='{y:.1f}' r='9' class='halo {cls}'/>" if big else "")
        if src:
            s_ = 15 if big else 12
            shape = (f"<rect x='{x - s_ / 2:.1f}' y='{y - s_ / 2:.1f}' width='{s_}' height='{s_}' "
                     f"rx='2' class='node {cls}' style='{delay}'/>")
        else:
            shape = (f"<circle cx='{x:.1f}' cy='{y:.1f}' r='{9 if big else 6}' "
                     f"class='node {cls}' style='{delay}'/>")
        suffix = " · generator/source bus" if src else ""
        out.append(f"<g class='bus'{data}>{halo}{shape}<title>{tip}{suffix}</title></g>")
        if b in highlight:
            labels.append(f"<text x='{x + 12:.1f}' y='{y - 9:.1f}' class='lbl'>Bus {label} · {value:.2f}</text>")

    out.append("</g><g class='labels'>")
    out.extend(labels)  # labels on top of all shapes
    out.append("</g></svg>")
    return "".join(out), note


# ---------------------------------------------------------------------------

def _heat_layer(buses, px, edges, results, scmva, n1) -> str:
    """Blurred circles in each bus's flag color: a visual aid, like a contour plot.

    Strength is calculated only at buses; the shading between them is not a
    computed field. The radius follows the typical line length on the drawing.
    """
    lengths = sorted(math.dist(px[a], px[b]) for a, b, _ in edges if a in px and b in px)
    typical = lengths[len(lengths) // 2] if lengths else 60.0
    r = max(16.0, min(60.0, 0.7 * typical))
    blur = r * 0.45
    out = [f"<defs><filter id='scr-heat-blur' x='-50%' y='-50%' width='200%' height='200%'>"
           f"<feGaussianBlur stdDeviation='{blur:.1f}'/></filter></defs>"
           "<g class='heat' filter='url(#scr-heat-blur)' aria-hidden='true'>"]
    for b in buses:
        if b not in results:
            continue
        cls = FLAG_CLASS[results[b][1]]
        x, y = px[b]
        data = f" data-bus='{b}'"
        if b in scmva:
            data += f" data-scmva='{scmva[b]:.17g}'"
        if b in n1:
            data += f" data-n1='{n1[b]:.17g}'"
        out.append(f"<circle cx='{x:.1f}' cy='{y:.1f}' r='{r:.1f}' class='hz {cls}'{data}/>")
    out.append("</g>")
    return "".join(out)


def _edges(net, live: set[int]) -> list[tuple[int, int, str]]:
    edges = []
    for _, ln in net.line.iterrows():
        if ln["in_service"] and int(ln["from_bus"]) in live and int(ln["to_bus"]) in live:
            edges.append((int(ln["from_bus"]), int(ln["to_bus"]), "line"))
    for _, tr in net.trafo.iterrows():
        if tr["in_service"] and int(tr["hv_bus"]) in live and int(tr["lv_bus"]) in live:
            edges.append((int(tr["hv_bus"]), int(tr["lv_bus"]), "trafo"))
    return edges


def _source_buses(net) -> set[int]:
    src = set()
    for table in ("gen", "ext_grid"):
        if table in net and len(net[table]) > 0:
            df = net[table]
            src |= {int(b) for b in df.loc[df["in_service"], "bus"]}
    return src


# Branches of the IEEE 39-bus (New England) test system, by bus number (lines and transformers).
IEEE39_BRANCHES = frozenset({
    (1, 2), (1, 39), (2, 3), (2, 25), (2, 30), (3, 4), (3, 18), (4, 5), (4, 14), (5, 6), (5, 8), (6, 7),
    (6, 11), (6, 31), (7, 8), (8, 9), (9, 39), (10, 11), (10, 13), (10, 32), (11, 12), (12, 13), (13, 14),
    (14, 15), (15, 16), (16, 17), (16, 19), (16, 21), (16, 24), (17, 18), (17, 27), (19, 20), (19, 33),
    (20, 34), (21, 22), (22, 23), (22, 35), (23, 24), (23, 36), (25, 26), (25, 37), (26, 27), (26, 28),
    (26, 29), (28, 29), (29, 38)})


def _shared_ieee39_layout() -> dict[int, tuple[float, float]]:
    """Bus number -> (x, y) from the suite's shared one-line drawing (data/layout_ieee39.yaml).

    The file's y axis points down; the map's coordinates point up, so y is negated. The file is read
    line by line (``  <bus>: [x, y]``) so no YAML library is needed.
    """
    import re
    from importlib.resources import files

    text = files("scr_screen").joinpath("data/layout_ieee39.yaml").read_text(encoding="utf-8")
    out = {}
    for m in re.finditer(r"^\s+(\d+):\s*\[\s*([-\d.]+)\s*,\s*([-\d.]+)\s*\]", text, re.M):
        out[int(m.group(1))] = (float(m.group(2)), -float(m.group(3)))
    return out


def _ieee39_numbers(net, buses, edges) -> dict | None:
    """Bus index -> IEEE 39 bus number, if this network is the IEEE 39-bus system; else None.

    Matched by bus names 1-39 and the exact set of 46 branches, so a modified or different
    39-bus network is never drawn with this layout.
    """
    if len(buses) != 39:
        return None
    num = {}
    for b in buses:
        try:
            num[b] = int(float(str(net.bus.at[b, "name"]).strip()))
        except (TypeError, ValueError):
            return None
    if sorted(num.values()) != list(range(1, 40)):
        return None
    pairs = {tuple(sorted((num[a], num[b]))) for a, b, _ in edges if a in num and b in num}
    return num if pairs == IEEE39_BRANCHES else None


def _positions(net, buses, edges):
    """Use the network's one-line drawing if it has one; the suite's shared drawing for the
    IEEE 39-bus system; the network's own coordinates; else an automatic layout."""
    coords = {}
    if "geo" in net.bus.columns:
        for b in buses:
            xy = _parse_geo(net.bus.at[b, "geo"])
            if xy is None:
                coords = {}
                break
            coords[b] = xy
    drawing = bool(coords) and all(_is_drawing(net.bus.at[b, "geo"]) for b in buses)
    if coords and len({c for c in coords.values()}) > 1 and drawing:
        return coords, ("Bus positions follow a one-line drawing of this network; they are a drawing, "
                        "not geographic.")
    num = _ieee39_numbers(net, buses, edges)
    if num:
        shared = _shared_ieee39_layout()
        return ({b: shared[n] for b, n in num.items()},
                "Bus positions follow the shared one-line drawing of the IEEE 39-bus system; "
                "they are a drawing, not geographic.")
    if coords and len({c for c in coords.values()}) > 1:
        return coords, "Bus positions from the network's own coordinates."

    import networkx as nx

    g = nx.Graph()
    g.add_nodes_from(buses)
    g.add_edges_from((a, b) for a, b, _ in edges)
    if len(buses) <= 150:
        layout = nx.kamada_kawai_layout(g)
    else:
        layout = nx.spring_layout(g, seed=1)
    return ({b: (float(p[0]), float(p[1])) for b, p in layout.items()},
            "Bus positions computed automatically from the network topology "
            "(the network has no coordinates); distances are not geographic.")


def _is_drawing(value) -> bool:
    """True if a bus.geo point is marked as a one-line drawing position (not geographic)."""
    try:
        data = json.loads(value) if isinstance(value, str) else value
        return bool(data.get("drawing"))
    except (ValueError, TypeError, AttributeError):
        return False


def _parse_geo(value):
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return None
    try:
        data = json.loads(value) if isinstance(value, str) else value
        x, y = data["coordinates"][:2]
        return float(x), float(y)
    except (ValueError, KeyError, TypeError, IndexError):
        return None
