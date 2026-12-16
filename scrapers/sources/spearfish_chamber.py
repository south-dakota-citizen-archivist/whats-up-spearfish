"""
scrapers/sources/spearfish_chamber.py

Spearfish Chamber of Commerce events calendar.
https://business.spearfishchamber.org/events/calendar/

The Chamber's RSS feeds (the next ten events, the newly added ones and the featured ones)
say which events there are, and each event's calendar file (.ics) has its times, place and
description. Upcoming events already stored are read again on every run, so a changed time
comes through and an event the Chamber has taken down is dropped.
"""

from __future__ import annotations

import html
import re
from datetime import date, datetime, timedelta
from xml.etree import ElementTree

from scrapers import dates, net
from scrapers.base import BaseScraper
from scrapers.utils import make_slug

BASE_URL = "https://business.spearfishchamber.org"
FEED_URL = f"{BASE_URL}/Feed/rss/{{name}}.rss"
FEEDS = ("UpcomingEvents", "NewEvents", "FeaturedEvents")
ICS_URL = f"{BASE_URL}/events/ical/{{page}}.ics"

_ESCAPED_RE = re.compile(r"\\(.)")


def event_id(url: str) -> str:
    """The number an event's address ends with. The rest of the address is made from its title."""
    m = re.search(r"-(\d+)$", url)
    return m.group(1) if m else url


def feed_urls(xml: bytes) -> list[str]:
    """The event pages a feed links to."""
    links = [(link.text or "").strip().split("?")[0] for link in ElementTree.fromstring(xml).iterfind(".//item/link")]
    return [url for url in links if "/events/details/" in url]


def _unescape(text: str) -> str:
    text = _ESCAPED_RE.sub(lambda m: " " if m.group(1) in "nN" else m.group(1), text)
    return html.unescape(text).strip()


def _moment(value: str) -> date | datetime | None:
    """'20261205' → a date, '20261205T160000Z' → a Mountain Time datetime."""
    if re.fullmatch(r"\d{8}", value):
        return datetime.strptime(value, "%Y%m%d").date()
    return dates.parse(value)


def parse_ics(text: str, url: str) -> dict | None:
    """One event's calendar file, as a record."""
    fields: dict[str, str] = {}
    for line in re.sub(r"\r?\n[ \t]", "", text).splitlines():  # long lines are folded
        name, _, value = line.partition(":")
        fields.setdefault(name.split(";")[0], value)
    title, start = _unescape(fields.get("SUMMARY", "")), _moment(fields.get("DTSTART", ""))
    if not title or start is None:
        return None
    end = _moment(fields.get("DTEND", ""))
    if isinstance(start, datetime):
        # open for days or weeks: the times are the first day's opening and the last day's close
        if isinstance(end, datetime) and end - start >= timedelta(days=1):
            start, end = start.date(), end.date()
    elif end:
        end = max(start, end - timedelta(days=1))  # an all-day event's end is the day after it
    return {
        "url": url,
        "title": title,
        "slug": make_slug(title),
        "start_dt": dates.iso(start),
        "end_dt": dates.iso(end),
        "location": _unescape(fields.get("LOCATION", "")),
        "description": _unescape(fields.get("DESCRIPTION", "")),
        "record_type": "event",
        "source_label": "Spearfish Chamber",
    }


class SpearfishChamber(BaseScraper):
    name = "Spearfish Chamber"
    slug = "spearfish_chamber"
    kind = "event"
    url = "https://business.spearfishchamber.org/events/calendar/"
    category = "community"
    dedup_key = "url"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        #: Stored events that were taken down, or whose address changed with their title.
        self.gone: set[str] = set()

    def load_existing(self) -> list[dict]:
        return [r for r in super().load_existing() if r.get("url") not in self.gone]

    def scrape(self) -> list[dict]:
        today = dates.today().isoformat()
        stored = [r["url"] for r in self.load_existing() if (r.get("end") or r["date"])[:10] >= today]
        listed = []
        for name in FEEDS:
            resp = net.get(FEED_URL.format(name=name), timeout=20)
            resp.raise_for_status()
            listed += feed_urls(resp.content)
        urls = {event_id(url): url for url in stored + listed}  # a listed address replaces a stored one
        self.gone = set(stored) - set(urls.values())

        records = []
        for url in urls.values():
            resp = net.get(ICS_URL.format(page=url.rsplit("/", 1)[-1]), timeout=20)
            if resp.status_code == 404:
                self.gone.add(url)
                continue
            resp.raise_for_status()
            if record := parse_ics(resp.text, url):
                records.append(record)
        return records
