"""v0.7.0: citation footer, Auto/Light/Dark switch, shared IEEE 39-bus drawing, release workflow."""
import re
from pathlib import Path

import pandapower.networks as pn
import pytest

import scr_screen
from scr_screen import __doi__, __version__
from scr_screen.netmap import _ieee39_numbers, _positions, _shared_ieee39_layout
from scr_screen.report import suite_footer

ROOT = Path(__file__).resolve().parents[1]
DOI = "10.5281/zenodo.23130832"


def test_doi_is_the_all_versions_doi():
    assert __doi__ == DOI


def test_suite_footer_text_and_link():
    f = suite_footer()
    assert f.startswith(f"Screening only · SCR-Screen v{__version__} · Developed by Shaibu Ibrahim, P.E. · Cite: ")
    assert f"<a href='https://doi.org/{DOI}'>doi:{DOI}</a>" in f
    assert f.endswith(" · MIT")


def test_versions_agree():
    toml = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    cff = (ROOT / "CITATION.cff").read_text(encoding="utf-8")
    lite = (ROOT / "docs/lite/index.html").read_text(encoding="utf-8")
    assert f'version = "{__version__}"' in toml
    assert f"version: {__version__}" in cff
    assert f"SCR-Screen v{__version__}" in lite and f"https://doi.org/{DOI}" in lite


def test_readme_has_pypi_badge():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "[![PyPI](https://img.shields.io/pypi/v/scr-screen)](https://pypi.org/project/scr-screen/)" in readme


def test_release_workflow():
    wf = (ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8")
    for piece in ("types: [published]", "environment: pypi", "id-token: write", "pypa/gh-action-pypi-publish@release/v1",
                  "python -m build", "pytest"):
        assert piece in wf, piece
    assert "password" not in wf and "PYPI_API_TOKEN" not in wf


def test_shared_layout_file_matches_bundled_example():
    shared = _shared_ieee39_layout()
    assert sorted(shared) == list(range(1, 40))
    assert shared[1] == (1.0, -5.6) and shared[36] == (15.4, -6.2)


def _edges(net):
    e = [(int(a), int(b), "line") for a, b in zip(net.line.from_bus, net.line.to_bus)]
    e += [(int(a), int(b), "trafo") for a, b in zip(net.trafo.hv_bus, net.trafo.lv_bus)]
    return e


def test_pandapower_case39_uses_the_shared_drawing():
    net = pn.case39()   # carries pandapower's own coordinates, not the one-line drawing
    buses = list(net.bus.index)
    pos, note = _positions(net, buses, _edges(net))
    shared = _shared_ieee39_layout()
    assert "shared one-line drawing" in note
    assert all(pos[b] == shared[int(net.bus.at[b, "name"])] for b in buses)


def test_modified_39_bus_network_is_not_matched():
    net = pn.case39()
    net.line.drop(net.line.index[0], inplace=True)   # remove one branch: no longer the IEEE 39-bus system
    assert _ieee39_numbers(net, list(net.bus.index), _edges(net)) is None
    net = pn.case39()
    net.bus["name"] = [f"B{i}" for i in range(len(net.bus))]
    assert _ieee39_numbers(net, list(net.bus.index), _edges(net)) is None


def test_layout_file_is_packaged():
    assert (Path(scr_screen.__file__).parent / "data" / "layout_ieee39.yaml").is_file()
    toml = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert '"data/*.yaml"' in toml


def _dash(tmp_path):
    from scr_screen.cli import main
    ex = ROOT / "examples"
    out = tmp_path / "d.html"
    main(["scan", str(ex / "ieee39_assumed.json"), "--plant-mw", "300", "--groups", str(ex / "ieee39_groups_example.csv"),
          "--n1", "--emt-triage", "--dashboard", str(out)])
    return out.read_text(encoding="utf-8")


def test_dashboard_theme_switch_and_footer(tmp_path):
    d = _dash(tmp_path)
    for t in ("auto", "light", "dark"):
        assert f"data-theme='{t}'" in d
    assert "role='group' aria-label='Color theme'" in d
    assert d.index("localStorage.getItem('scr-theme')") < d.index("</head>")          # set before the page draws
    assert ":root[data-theme=dark]" in d and ":root:not([data-theme=light])" in d
    assert d.count("Developed by Shaibu Ibrahim, P.E.") == 1                          # once, at the foot of every view
    assert f"<footer class='pfoot'>{suite_footer()}</footer>" in d


def test_reports_carry_the_footer(tmp_path):
    from scr_screen.cli import main
    ex = ROOT / "examples"
    rep = tmp_path / "r.html"
    main(["scan", str(ex / "ieee39_assumed.json"), "--plant-mw", "300", "--report", str(rep)])
    assert suite_footer() in rep.read_text(encoding="utf-8")
    tri = tmp_path / "t.html"
    assert main(["triage", str(ex / "ieee39_assumed.json"), "--buses", "12,16", "--plant-mw", "300",
                 "--report", str(tri)]) == 0
    t = tri.read_text(encoding="utf-8")
    assert suite_footer() in t and t.rstrip().endswith("</body></html>")


def test_check_reports_the_shared_drawing():
    import pandapower as pp
    from scr_screen.check import check_network
    net = pp.from_json(str(ROOT / "examples" / "ieee39_assumed.json"))
    net.bus["geo"] = pn.case39().bus["geo"].values          # pandapower's own coordinates, not a drawing
    text = " ".join(str(getattr(m, "text", m)) for m in check_network(net).messages) if hasattr(check_network(net), "messages") else str(check_network(net))
    assert "shared one-line drawing" in text


def test_phone_summary_cards_are_a_grid_not_a_swipe_row():
    from scr_screen.dashboard import DASH_CSS
    phone = DASH_CSS[DASH_CSS.index("@media (max-width:640px)"):]
    assert ".kpis .cards{display:grid;grid-template-columns:repeat(2,minmax(0,1fr))" in phone
    assert "scroll-snap-type" not in phone.split(".kpis .cards", 1)[1].split("}", 1)[0]
