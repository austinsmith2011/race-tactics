"""Parse GPX data into a structured route with gradients, bearings, and climb detection."""

import math
import gpxpy


def _haversine(lat1, lon1, lat2, lon2):
    """Distance in metres between two lat/lon points."""
    R = 6_371_000
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlam = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlam / 2) ** 2
    return R * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def _bearing(lat1, lon1, lat2, lon2):
    """Bearing in degrees (0-360) from point 1 to point 2."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dlam = math.radians(lon2 - lon1)
    x = math.sin(dlam) * math.cos(phi2)
    y = math.cos(phi1) * math.sin(phi2) - math.sin(phi1) * math.cos(phi2) * math.cos(dlam)
    return (math.degrees(math.atan2(x, y)) + 360) % 360


def _detect_climbs(points, min_gradient=3.0, min_length_m=200):
    """Find sustained climbs (gradient >= min_gradient% for >= min_length_m)."""
    climbs = []
    climb_start = None

    for i, pt in enumerate(points):
        if pt["gradient"] >= min_gradient:
            if climb_start is None:
                climb_start = i
        else:
            if climb_start is not None:
                length = points[i]["distance_from_start"] - points[climb_start]["distance_from_start"]
                if length >= min_length_m:
                    avg_grad = sum(p["gradient"] for p in points[climb_start:i]) / (i - climb_start)
                    elev_gain = points[i - 1]["elevation"] - points[climb_start]["elevation"]
                    climbs.append({
                        "start_index": climb_start,
                        "end_index": i - 1,
                        "start_distance_km": round(points[climb_start]["distance_from_start"] / 1000, 2),
                        "end_distance_km": round(points[i - 1]["distance_from_start"] / 1000, 2),
                        "length_km": round(length / 1000, 2),
                        "avg_gradient": round(avg_grad, 1),
                        "elevation_gain_m": round(elev_gain, 1),
                    })
                climb_start = None

    # Close any trailing climb
    if climb_start is not None:
        length = points[-1]["distance_from_start"] - points[climb_start]["distance_from_start"]
        if length >= min_length_m:
            avg_grad = sum(p["gradient"] for p in points[climb_start:]) / (len(points) - climb_start)
            elev_gain = points[-1]["elevation"] - points[climb_start]["elevation"]
            climbs.append({
                "start_index": climb_start,
                "end_index": len(points) - 1,
                "start_distance_km": round(points[climb_start]["distance_from_start"] / 1000, 2),
                "end_distance_km": round(points[-1]["distance_from_start"] / 1000, 2),
                "length_km": round(length / 1000, 2),
                "avg_gradient": round(avg_grad, 1),
                "elevation_gain_m": round(elev_gain, 1),
            })

    return climbs


def parse_gpx_data(gpx_string: str) -> dict:
    """Parse a GPX string into structured route data."""
    gpx = gpxpy.parse(gpx_string)

    raw_points = []
    for track in gpx.tracks:
        for segment in track.segments:
            for pt in segment.points:
                raw_points.append((pt.latitude, pt.longitude, pt.elevation or 0))

    # Also handle routes (not just tracks) for RideWithGPS-style GPX
    if not raw_points:
        for route in gpx.routes:
            for pt in route.points:
                raw_points.append((pt.latitude, pt.longitude, pt.elevation or 0))

    if not raw_points:
        return {"points": [], "climbs": [], "total_distance_km": 0, "total_elevation_gain_m": 0}

    points = []
    cumulative_dist = 0.0
    total_gain = 0.0

    for i, (lat, lon, ele) in enumerate(raw_points):
        if i == 0:
            points.append({
                "lat": lat,
                "lon": lon,
                "elevation": ele,
                "distance_from_start": 0.0,
                "gradient": 0.0,
                "bearing": 0.0,
            })
            continue

        prev_lat, prev_lon, prev_ele = raw_points[i - 1]
        seg_dist = _haversine(prev_lat, prev_lon, lat, lon)
        cumulative_dist += seg_dist

        gradient = 0.0
        if seg_dist > 1:
            gradient = ((ele - prev_ele) / seg_dist) * 100

        # Clamp absurd gradients from GPS noise
        gradient = max(-30, min(30, gradient))

        brg = _bearing(prev_lat, prev_lon, lat, lon)

        if ele > prev_ele:
            total_gain += ele - prev_ele

        points.append({
            "lat": lat,
            "lon": lon,
            "elevation": round(ele, 1),
            "distance_from_start": round(cumulative_dist, 1),
            "gradient": round(gradient, 1),
            "bearing": round(brg, 1),
        })

    climbs = _detect_climbs(points)

    return {
        "points": points,
        "climbs": climbs,
        "total_distance_km": round(cumulative_dist / 1000, 2),
        "total_elevation_gain_m": round(total_gain, 1),
    }


def rwgps_track_to_gpx(track_points: list) -> str:
    """Convert RideWithGPS track_points JSON to a GPX string so we can reuse parse_gpx_data."""
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<gpx version="1.1"><trk><trkseg>',
    ]
    for pt in track_points:
        lat = pt.get("y", pt.get("lat"))
        lon = pt.get("x", pt.get("lng", pt.get("lon")))
        ele = pt.get("e", pt.get("elevation", 0))
        if lat is not None and lon is not None:
            lines.append(f'<trkpt lat="{lat}" lon="{lon}"><ele>{ele}</ele></trkpt>')
    lines.append("</trkseg></trk></gpx>")
    return "\n".join(lines)
