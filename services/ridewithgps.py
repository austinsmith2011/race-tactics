"""Fetch route data from RideWithGPS via their API."""

from __future__ import annotations

import os
import re

import requests

from services.route_parser import rwgps_track_to_gpx, parse_gpx_data

RWGPS_API_BASE = "https://ridewithgps.com"


def _extract_route_id(url: str) -> str | None:
    """Pull the numeric route ID out of a RideWithGPS URL."""
    m = re.search(r"ridewithgps\.com/routes/(\d+)", url)
    return m.group(1) if m else None


def fetch_rwgps_route(url: str) -> dict:
    """Fetch a route from RideWithGPS and return parsed route data."""
    route_id = _extract_route_id(url)
    if not route_id:
        raise ValueError("Could not find a route ID in that URL. Expected something like ridewithgps.com/routes/12345")

    api_key = os.getenv("RWGPS_API_KEY", "")
    auth_token = os.getenv("RWGPS_AUTH_TOKEN", "")

    params = {}
    if api_key:
        params["apikey"] = api_key
    if auth_token:
        params["auth_token"] = auth_token

    resp = requests.get(
        f"{RWGPS_API_BASE}/routes/{route_id}.json",
        params=params,
        timeout=30,
    )

    if resp.status_code == 401:
        raise PermissionError(
            "RideWithGPS requires authentication. Make sure RWGPS_API_KEY and "
            "RWGPS_AUTH_TOKEN are set, or upload a GPX file instead."
        )
    resp.raise_for_status()

    data = resp.json()

    # The response may be wrapped in a "route" key or be top-level
    route_obj = data.get("route", data) if isinstance(data, dict) else data
    track_points = route_obj.get("track_points", [])

    if not track_points:
        raise ValueError("RideWithGPS returned a route with no track points.")

    gpx_str = rwgps_track_to_gpx(track_points)
    return parse_gpx_data(gpx_str)
