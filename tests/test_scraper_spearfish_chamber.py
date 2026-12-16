"""
tests/test_scraper_spearfish_chamber.py

The Chamber's events, from its RSS feeds and each event's calendar file.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest
import requests

from scrapers import dates
from scrapers.sources import spearfish_chamber as chamber

FIXTURES = Path(__file__).parent / "fixtures" / "spearfish_chamber"
PAGES = "https://business.spearfishchamber.org/events/details"


def _ics(number: int) -> str:
    return (FIXTURES / f"{number}.ics").read_bytes().decode()


def test_feed_lists_event_pages():
    assert chamber.feed_urls((FIXTURES / "UpcomingEvents.rss").read_bytes()) == [
        f"{PAGES}/christmas-shoppers-village-12-05-2026-30897",
        f"{PAGES}/rotary-northern-black-hills-12-16-2026-30062",
        f"{PAGES}/spell-jar-bar-ornament-edition-30913",
    ]


def test_event_with_times():
    r = chamber.parse_ics(_ics(30847), "u")
    assert (r["title"], r["start_dt"], r["end_dt"], r["location"]) == (
        "Art of Silversmithing",
        "2026-12-05T11:00:00-07:00",
        "2026-12-05T14:00:00-07:00",
        "9t9 Studios; 329 W Grant St, Spearfish, SD 57783",
    )
    assert r["description"].startswith(
        "Learn the basics of this classic art form! Make a Sterling Silver Ring, practice"
    )
    assert r["description"].endswith("with a participating adult are welcome.")  # folded lines joined


@pytest.mark.parametrize(
    "number, start, end",
    [(30684, "2026-12-01", "2026-12-12"), (30897, "2026-12-05", "2026-12-19")],  # all day; open daily for weeks
)
def test_events_over_several_days_run_through_their_last_day(number, start, end):
    r = chamber.parse_ics(_ics(number), "u")
    assert (r["start_dt"], r["end_dt"]) == (start, end)


def test_an_evening_that_ends_after_midnight_keeps_its_times():
    ics = "SUMMARY:Dance\r\nDTSTART:20261218T030000Z\r\nDTEND:20261218T080000Z\r\n"
    r = chamber.parse_ics(ics, "u")
    assert (r["start_dt"], r["end_dt"]) == ("2026-12-17T20:00:00-07:00", "2026-12-18T01:00:00-07:00")


@pytest.fixture
def source(monkeypatch, tmp_path):
    """The scraper over a pretend site: page name → calendar file, with one feed listing `listed`."""
    site = SimpleNamespace(files={}, listed=[])

    def get(url, **kwargs):
        name = url.rsplit("/", 1)[-1]
        resp = requests.Response()
        resp.url, resp.status_code = url, 200
        if url.endswith(".rss"):
            items = "".join(f"<item><link>{PAGES}/{p}</link></item>" for p in site.listed if "Upcoming" in name)
            resp._content = f"<rss><channel>{items}</channel></rss>".encode()
        elif (text := site.files.get(name.removesuffix(".ics"))) is None:
            resp.status_code = 404
        else:
            resp._content = text.encode()
        return resp

    monkeypatch.setattr(chamber.net, "get", get)
    monkeypatch.setattr(dates, "today", lambda: date(2026, 12, 4))
    site.scraper = lambda: chamber.SpearfishChamber()
    original = chamber.SpearfishChamber.__init__

    def init(self):
        original(self)
        self.data_file = tmp_path / "spearfish_chamber.json"

    monkeypatch.setattr(chamber.SpearfishChamber, "__init__", init)
    return site


def test_stored_events_are_read_again(source):
    def stored():
        scraper = source.scraper()
        scraper.run()
        return {r["url"].rsplit("/", 1)[-1]: r["start"] for r in scraper.load_existing()}

    source.files = {"silver-30847": _ics(30847), "market-30897": _ics(30897), "museum-30684": _ics(30684)}
    source.listed = list(source.files)
    assert len(stored()) == 3

    # out of the feed: one at a new time, one taken down; one under a new title's address
    source.files = {
        "silver-30847": _ics(30847).replace("20261205T180000Z", "20261205T190000Z"),
        "holiday-market-30897": _ics(30897),
    }
    source.listed = ["holiday-market-30897"]
    assert stored() == {"silver-30847": "2026-12-05T12:00:00-07:00", "holiday-market-30897": "2026-12-05"}
