"""Scrape BikeReg's 'Who's Registered' page for rider names and teams."""

from __future__ import annotations

import random
import re
from collections import Counter

import requests
from bs4 import BeautifulSoup


def _resolve_event_id(url: str) -> str | None:
    """Resolve a BikeReg URL to a numeric event ID.

    Handles:
      bikereg.com/Confirmed/69101
      bikereg.com/some-race-name
    """
    m = re.search(r"bikereg\.com/Confirmed/(\d+)", url)
    if m:
        return m.group(1)

    m = re.search(r"bikereg\.com/([\w-]+)", url)
    if not m:
        return None

    slug = m.group(1)
    if slug.isdigit():
        return slug

    resp = requests.get(f"https://www.bikereg.com/{slug}", timeout=20)
    resp.raise_for_status()
    m = re.search(r"/Confirmed/(\d+)", resp.text)
    return m.group(1) if m else None


# ---------------------------------------------------------------------------
# Step 1: Fetch categories from the Confirmed page
# ---------------------------------------------------------------------------

def fetch_categories(url: str) -> dict:
    """Scrape the BikeReg Confirmed page and return available categories.

    Returns: { event_id, categories: [{ id, name, entry_count }] }
    """
    event_id = _resolve_event_id(url)
    if not event_id:
        return {"error": "Could not determine event ID from URL."}

    try:
        resp = requests.get(
            f"https://www.bikereg.com/Confirmed/{event_id}", timeout=20
        )
        resp.raise_for_status()
    except Exception as e:
        return {"error": f"Failed to load BikeReg page: {e}"}

    soup = BeautifulSoup(resp.text, "html.parser")
    categories = []

    for table in soup.select("table.categoryName[racerecid]"):
        race_rec_id = table.get("racerecid", "").strip()
        if not race_rec_id:
            continue

        name_el = table.select_one("div.notranslate")
        name = name_el.get_text(strip=True) if name_el else ""
        # Strip the "processing" alt text that comes from the loading img
        name = re.sub(r"\s*processing\s*$", "", name, flags=re.IGNORECASE).strip()

        count_el = table.select_one("span")
        count_text = count_el.get_text(strip=True) if count_el else ""
        count_match = re.search(r"(\d+)", count_text)
        entry_count = int(count_match.group(1)) if count_match else 0

        if name:
            categories.append({
                "id": race_rec_id,
                "name": name,
                "entry_count": entry_count,
            })

    if not categories:
        return {"event_id": event_id, "categories": [], "error": "No categories found on this page."}

    return {"event_id": event_id, "categories": categories}


# ---------------------------------------------------------------------------
# Step 2: Fetch riders for a single category via the AJAX endpoint
# ---------------------------------------------------------------------------

def fetch_category_riders(event_id: str, category_id: str) -> list[dict]:
    """Fetch rider data for a specific category using BikeReg's internal AJAX endpoint.

    BikeReg's frontend calls ConfirmedSingleRace.aspx when expanding a category.
    This returns an HTML table with first name, last name, city, state, team columns.
    """
    url = (
        "https://www.bikereg.com/Registration/ConfirmedSingleRace.aspx"
        f"?eid=&team=&RaceRecID={category_id}"
        f"&EventID={event_id}"
        f"&SearchTerm="
        f"&rand={random.randint(100, 999)}"
    )

    try:
        resp = requests.get(url, timeout=20)
        resp.raise_for_status()
    except Exception:
        return []

    soup = BeautifulSoup(resp.text, "html.parser")
    riders = []

    for row in soup.select("tr.event-participant"):
        cells = row.find_all("td")
        if len(cells) < 5:
            continue

        first = cells[0].get_text(strip=True)
        last = cells[1].get_text(strip=True)
        city = cells[2].get_text(strip=True)
        state = cells[3].get_text(strip=True)

        team_el = cells[4]
        team_link = team_el.find("a")
        team = team_link.get_text(strip=True) if team_link else team_el.get_text(strip=True)
        team = team.strip().replace("\xa0", "")

        name = f"{first} {last}".strip()
        if name:
            riders.append({
                "name": name,
                "team": team,
                "city": city,
                "state": state,
            })

    return riders


# ---------------------------------------------------------------------------
# Team summary builder
# ---------------------------------------------------------------------------

def _build_team_summary(riders: list[dict]) -> dict:
    """Group riders by team and produce a summary."""
    team_counter = Counter()
    team_riders = {}

    for r in riders:
        team = r.get("team", "").strip()
        if not team or team.lower() in ("none", "n/a", "unattached", "-", ""):
            continue
        team_counter[team] += 1
        team_riders.setdefault(team, []).append(r["name"])

    teams = []
    for team_name, count in team_counter.most_common():
        teams.append({
            "name": team_name,
            "rider_count": count,
            "riders": team_riders[team_name],
            "threat_level": "high" if count >= 4 else "medium" if count >= 2 else "low",
        })

    return {
        "total_riders": len(riders),
        "teams": teams,
        "riders": riders,
    }


# ---------------------------------------------------------------------------
# Main entry point (used by /api/analyze)
# ---------------------------------------------------------------------------

def scrape_bikereg(url: str, category_id: str | None = None) -> dict | None:
    """Scrape BikeReg and return team summary.

    If category_id is provided, fetches riders for that specific category.
    Otherwise, falls back to attempting a full page scrape.
    """
    event_id = _resolve_event_id(url)
    if not event_id:
        return None

    try:
        if category_id:
            riders = fetch_category_riders(event_id, category_id)
        else:
            riders = _scrape_all_riders_fallback(event_id)

        if not riders:
            return {
                "total_riders": 0,
                "teams": [],
                "riders": [],
                "note": "Could not extract rider data. Try selecting a specific category.",
            }
        return _build_team_summary(riders)
    except Exception as e:
        return {
            "total_riders": 0,
            "teams": [],
            "riders": [],
            "note": f"Error scraping BikeReg: {e}",
        }


def _scrape_all_riders_fallback(event_id: str) -> list[dict]:
    """Legacy fallback: try to scrape all riders without a specific category."""
    confirmed_url = f"https://www.bikereg.com/Confirmed/{event_id}"
    resp = requests.get(confirmed_url, timeout=20)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")

    riders = []
    for row in soup.select("tr.event-participant"):
        cells = row.find_all("td")
        if len(cells) >= 5:
            first = cells[0].get_text(strip=True)
            last = cells[1].get_text(strip=True)
            team_el = cells[4]
            team_link = team_el.find("a")
            team = team_link.get_text(strip=True) if team_link else team_el.get_text(strip=True)
            team = team.strip().replace("\xa0", "")
            name = f"{first} {last}".strip()
            if name:
                riders.append({"name": name, "team": team})

    return riders
