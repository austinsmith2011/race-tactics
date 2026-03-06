"""Fetch wind and weather data from the Open-Meteo API (free, no key required)."""

from __future__ import annotations

import requests


def get_wind_forecast(lat: float, lon: float, date: str) -> dict | None:
    """Get hourly wind data for a location and date.

    Args:
        lat: Latitude
        lon: Longitude
        date: ISO date string (YYYY-MM-DD)

    Returns dict with hourly arrays for wind speed, direction, gusts, and temperature,
    or None on failure.
    """
    try:
        resp = requests.get(
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": lat,
                "longitude": lon,
                "hourly": "wind_speed_10m,wind_direction_10m,wind_gusts_10m,temperature_2m",
                "wind_speed_unit": "mph",
                "temperature_unit": "fahrenheit",
                "start_date": date,
                "end_date": date,
            },
            timeout=15,
        )
        resp.raise_for_status()
        data = resp.json()

        hourly = data.get("hourly", {})
        times = hourly.get("time", [])
        wind_speed = hourly.get("wind_speed_10m", [])
        wind_dir = hourly.get("wind_direction_10m", [])
        wind_gusts = hourly.get("wind_gusts_10m", [])
        temp = hourly.get("temperature_2m", [])

        hours = []
        for i, t in enumerate(times):
            hour = int(t.split("T")[1].split(":")[0])
            hours.append({
                "hour": hour,
                "wind_speed_mph": wind_speed[i] if i < len(wind_speed) else None,
                "wind_direction_deg": wind_dir[i] if i < len(wind_dir) else None,
                "wind_gusts_mph": wind_gusts[i] if i < len(wind_gusts) else None,
                "temperature_f": temp[i] if i < len(temp) else None,
            })

        return {
            "lat": lat,
            "lon": lon,
            "date": date,
            "hours": hours,
        }

    except Exception as e:
        print(f"Weather fetch failed: {e}")
        return None
