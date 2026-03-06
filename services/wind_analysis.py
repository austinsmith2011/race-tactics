"""Overlay wind direction onto route bearings to classify each segment."""

import math


def _angle_diff(a: float, b: float) -> float:
    """Smallest signed angle between two bearings in degrees (-180 to 180)."""
    d = (a - b + 180) % 360 - 180
    return d


def _classify_wind(road_bearing: float, wind_from_deg: float) -> dict:
    """Classify the wind relative to direction of travel.

    wind_from_deg is the meteorological convention: the direction the wind is
    coming FROM (0 = wind from north, 90 = wind from east).

    Returns a dict with the classification and the effective angle.
    """
    # Wind blows FROM wind_from_deg, so the wind vector points toward
    # (wind_from_deg + 180) % 360
    wind_to_deg = (wind_from_deg + 180) % 360

    # Angle between direction of travel and direction wind is going
    relative = abs(_angle_diff(road_bearing, wind_to_deg))

    if relative <= 30:
        return {"type": "tailwind", "angle": round(relative, 1)}
    elif relative >= 150:
        return {"type": "headwind", "angle": round(180 - relative, 1)}
    elif 60 <= relative <= 120:
        return {"type": "crosswind", "angle": round(relative, 1)}
    elif relative < 60:
        return {"type": "quartering_tailwind", "angle": round(relative, 1)}
    else:
        return {"type": "quartering_headwind", "angle": round(relative, 1)}


def analyze_wind_exposure(route_data: dict, wind_data: dict, start_hour: int = 9) -> dict:
    """Analyze each route segment for wind exposure.

    Uses the wind forecast for the start_hour of the race.
    Returns segment classifications and summary statistics.
    """
    # Find the wind data closest to race start
    race_wind = None
    for h in wind_data.get("hours", []):
        if h["hour"] == start_hour:
            race_wind = h
            break

    if not race_wind or race_wind["wind_direction_deg"] is None:
        return {"error": "No wind data available for the race start time."}

    wind_from = race_wind["wind_direction_deg"]
    wind_speed = race_wind["wind_speed_mph"] or 0
    wind_gusts = race_wind["wind_gusts_mph"] or 0

    points = route_data.get("points", [])
    segments = []
    totals = {"headwind": 0, "tailwind": 0, "crosswind": 0, "quartering_headwind": 0, "quartering_tailwind": 0}
    total_distance = 0

    for i in range(1, len(points)):
        bearing = points[i]["bearing"]
        classification = _classify_wind(bearing, wind_from)
        seg_dist = points[i]["distance_from_start"] - points[i - 1]["distance_from_start"]
        total_distance += seg_dist
        totals[classification["type"]] += seg_dist

        segments.append({
            "index": i,
            "lat": points[i]["lat"],
            "lon": points[i]["lon"],
            "distance_km": round(points[i]["distance_from_start"] / 1000, 2),
            "bearing": bearing,
            "wind_type": classification["type"],
            "wind_angle": classification["angle"],
            "gradient": points[i]["gradient"],
        })

    # Convert to percentages
    pct = {}
    for wtype, dist in totals.items():
        pct[wtype] = round((dist / total_distance * 100) if total_distance > 0 else 0, 1)

    # Identify notable crosswind and headwind stretches (sustained >= 500m)
    notable_zones = _find_sustained_zones(segments, points)

    return {
        "wind_from_deg": wind_from,
        "wind_speed_mph": wind_speed,
        "wind_gusts_mph": wind_gusts,
        "segments": segments,
        "exposure_pct": pct,
        "notable_zones": notable_zones,
    }


def _find_sustained_zones(segments: list, points: list, min_length_m: float = 500) -> list:
    """Find sustained stretches of crosswind or headwind."""
    zones = []
    current_type = None
    zone_start_idx = 0

    for seg in segments:
        wtype = seg["wind_type"]
        if wtype in ("crosswind", "headwind"):
            if current_type != wtype:
                if current_type is not None:
                    _maybe_add_zone(zones, segments, points, zone_start_idx, seg["index"] - 1, current_type, min_length_m)
                current_type = wtype
                zone_start_idx = seg["index"]
        else:
            if current_type is not None:
                _maybe_add_zone(zones, segments, points, zone_start_idx, seg["index"] - 1, current_type, min_length_m)
                current_type = None

    if current_type is not None:
        _maybe_add_zone(zones, segments, points, zone_start_idx, segments[-1]["index"], current_type, min_length_m)

    return zones


def _maybe_add_zone(zones, segments, points, start_idx, end_idx, wtype, min_length_m):
    """Add a zone if it meets the minimum length threshold."""
    start_dist = points[start_idx]["distance_from_start"]
    end_dist = points[end_idx]["distance_from_start"]
    length = end_dist - start_dist

    if length >= min_length_m:
        zones.append({
            "type": wtype,
            "start_km": round(start_dist / 1000, 2),
            "end_km": round(end_dist / 1000, 2),
            "length_km": round(length / 1000, 2),
            "start_lat": points[start_idx]["lat"],
            "start_lon": points[start_idx]["lon"],
            "end_lat": points[end_idx]["lat"],
            "end_lon": points[end_idx]["lon"],
        })
