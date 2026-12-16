"""
scrapers/sources/terry_peak.py

Terry Peak Ski Area (near Lead): the snow report, and which lifts and trails are open.

  https://terrypeak.com/snow-report    new snow in 24, 48 and 72 hours, and base depth
  https://terrypeak.com/trails-lifts   lift and trail status, trail difficulty, and whether a
                                       trail is groomed or has snowmaking

Both pages are server-rendered. The snow report gives ranges as well as single figures ('5–6"').
"""

from __future__ import annotations

import re

from bs4 import BeautifulSoup

from scrapers import net
from scrapers.base import BaseScraper

SNOW_URL = "https://terrypeak.com/snow-report"
TRAILS_URL = "https://terrypeak.com/trails-lifts"
WEBCAMS_URL = "https://terrypeak.com/webcams"

SNOW_FIELDS = {"24h": "24h", "48h": "48h", "72h": "72h", "base": "base"}
LIFT_TYPES = {"surface": "surface lift", "triple": "triple chair", "quad": "high-speed quad"}
CONDITIONS = {"groomed": "groomed", "snow making": "snowmaking"}
LEVELS = ("beginner", "intermediate", "advanced")


def _text(node) -> str:
    return " ".join(node.get_text(" ").split()) if node else ""


def _inches(text: str) -> float | list[float] | None:
    """'6"' → 6.0, '5–6"' → [5.0, 6.0]."""
    amounts = [float(n) for n in re.findall(r"\d+(?:\.\d+)?", text)]
    if not amounts:
        return None
    return amounts[:2] if len(amounts) > 1 else amounts[0]


def parse_snow(page: str) -> dict:
    """{'24h': [5.0, 6.0], '48h': 6.0, '72h': 6.0, 'base': [12.0, 24.0]} from the snow report."""
    snow = {}
    for item in BeautifulSoup(page, "html.parser").select(".stats_temp .item"):
        label = _text(item.select_one(".label")).lower()
        key = next((v for k, v in SNOW_FIELDS.items() if k in label), None)
        if key and (amount := _inches(_text(item.select_one(".value")))) is not None:
            snow[key] = amount
    return snow


def _is_open(item) -> bool:
    return item.select_one(".dor-status-display__badge--open") is not None


def parse_status(page: str) -> dict:
    """Lifts and trails, each with whether it's open."""
    soup = BeautifulSoup(page, "html.parser")
    lifts, trails = [], []
    for item in soup.select(".dor-status-display__item"):
        name = _text(item.select_one(".dor-status-display__name"))
        if not name:
            continue
        column = item.find_parent(class_="dor-status-display__column")
        if column is None:  # trails are in a column per difficulty; lifts aren't
            kind = item.select_one(".dor-status-display__lift-type")
            title = (kind.get("title") or "").lower() if kind else ""
            lifts.append(
                {
                    "name": name,
                    "open": _is_open(item),
                    "type": next((v for k, v in LIFT_TYPES.items() if k in title), ""),
                }
            )
        else:
            level = _text(column.select_one(".dor-status-display__column-heading")).lower()
            titles = [i.get("title", "").lower() for i in item.select(".dor-status-display__conditions [title]")]
            trails.append(
                {
                    "name": name,
                    "open": _is_open(item),
                    "difficulty": level if level in LEVELS else "",
                    "conditions": [CONDITIONS[t] for t in titles if t in CONDITIONS],
                }
            )
    return {"lifts": lifts, "trails": trails}


class TerryPeak(BaseScraper):
    name = "Terry Peak Ski Area"
    slug = "terry_peak"
    kind = "stats"
    url = TRAILS_URL
    tier = "frequent"

    def scrape(self) -> dict:
        status = net.get(TRAILS_URL, timeout=30)
        status.raise_for_status()
        snow = net.get(SNOW_URL, timeout=30)
        snow.raise_for_status()
        return {**parse_status(status.text), "snow": parse_snow(snow.text), "webcams": WEBCAMS_URL}

    def is_empty(self, payload: dict) -> bool:
        return not payload.get("lifts") and not payload.get("trails")
