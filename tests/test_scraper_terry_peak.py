"""
tests/test_scraper_terry_peak.py

Terry Peak's snow report and lift and trail status, read from its pages as they were on
December 16, 2026.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path

from scrapers.sources.terry_peak import parse_snow, parse_status
from sitegen.pages import inches

FIXTURES = Path(__file__).parent / "fixtures"


def test_snow_report_keeps_ranges():
    assert parse_snow((FIXTURES / "terry_peak_snow.html").read_text()) == {
        "24h": [5.0, 6.0],
        "48h": [5.0, 6.0],
        "72h": [5.0, 6.0],
        "base": [12.0, 24.0],
    }


def test_snow_report_with_single_figures():
    item = '<div class="item"><div class="label">{}</div><div class="value">{}</div></div>'
    page = f"""<section class="stats_temp">{item.format("New Snow (24H)", '0"')}{item.format("Last 48hr", '2.5"')}
        {item.format("Last 72hr", "")}{item.format("Stewart Slope Temp", "17°F")}</section>"""
    assert parse_snow(page) == {"24h": 0.0, "48h": 2.5}


def test_lifts_and_trails():
    status = parse_status((FIXTURES / "terry_peak_status.html").read_text())
    assert status["lifts"] == [
        {"name": "Stewart Lift", "open": True, "type": "triple chair"},
        {"name": "Snow Carpet", "open": True, "type": "surface lift"},
        {"name": "Surprise Express", "open": True, "type": "high-speed quad"},
        {"name": "Kussy Express", "open": False, "type": "high-speed quad"},
        {"name": "Coeur Wharf Express", "open": False, "type": "high-speed quad"},
    ]
    trails = {t["name"]: t for t in status["trails"]}
    assert len(status["trails"]) == len(trails) == 29  # the snow report page says 5/29 open
    assert [t["name"] for t in status["trails"] if t["open"]] == [
        "Stewart Slope", "Little Phil", "Snowstorm", "Welcome", "Surprise",
    ]  # fmt: skip
    assert Counter(t["difficulty"] for t in status["trails"]) == {"beginner": 6, "intermediate": 11, "advanced": 12}
    assert trails["Stewart Slope"]["conditions"] == ["groomed"]
    assert trails["Kussy"]["conditions"] == ["snowmaking"]
    assert trails["Ricky's Run"]["conditions"] == []


def test_inches():
    assert [inches(n) for n in (0.0, 2.5, [5.0, 6.0])] == ["0", "2.5", "5–6"]
